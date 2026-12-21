"use client";

import { Download, FileText, MessageCircleQuestion, Pencil } from "lucide-react";
import { useState } from "react";
import { askFollowUp, generatePdf } from "@/lib/api";
import type { AuditReport } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function str(v: unknown) {
  return v == null || v === "" ? "—" : String(v);
}

function referenceLabels(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => {
      if (!item || typeof item !== "object") return "";
      const ref = item as { label?: string; document?: string; page?: number; quote?: string };
      if (ref.label) return ref.label;
      const document = String(ref.document || "").trim();
      if (!document) return "";
      const page = ref.page ? `, page ${ref.page}` : "";
      const quote = ref.quote ? ` — "${ref.quote}"` : "";
      return `${document}${page}${quote}`;
    })
    .filter(Boolean);
}

function References({ value }: { value: unknown }) {
  const labels = referenceLabels(value);
  if (!labels.length) return null;
  return (
    <p className="mt-2 text-xs leading-relaxed text-slate-500">
      Reference: {labels.join("; ")}
    </p>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold uppercase tracking-wider text-cyan-700">{title}</h2>
      {children}
    </section>
  );
}

function KV({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-4">
      <dt className="w-44 shrink-0 text-sm text-slate-500">{label}</dt>
      <dd className="text-sm text-slate-800">{str(value)}</dd>
    </div>
  );
}

function EditableKV({
  label,
  value,
  onChange,
  editable,
}: {
  label: string;
  value: unknown;
  onChange: (next: string) => void;
  editable: boolean;
}) {
  if (!editable) {
    return <KV label={label} value={value} />;
  }
  return (
    <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-4">
      <label className="w-44 shrink-0 text-sm text-slate-500">{label}</label>
      <Input
        className="h-8 text-sm"
        value={value == null ? "" : String(value)}
        onChange={(e) => onChange(e.target.value)}
        placeholder="—"
      />
    </div>
  );
}

type QaItem = { question?: string; answer?: string; justification?: string; references?: unknown };

export function ReportView({
  data,
  sessionId,
  onReportChange,
}: {
  data: AuditReport;
  sessionId?: string | null;
  onReportChange?: (next: AuditReport) => void;
}) {
  const [downloading, setDownloading] = useState<null | "medical" | "inspection">(null);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");
  const [editingIdentity, setEditingIdentity] = useState(false);
  const [localQa, setLocalQa] = useState<QaItem[]>(
    () => (data.qa_section as QaItem[]) || [],
  );
  const patient = (data.patient_details as Record<string, unknown>) || {};
  const insurance = (data.insurance_details as Record<string, unknown>) || {};
  const claim = (data.claim_details as Record<string, unknown>) || {};
  const fraud = (data.fraud_abuse as Record<string, unknown>) || {};
  const verification = (data.verification as Record<string, unknown>) || {};
  const docAnalysis = (data.document_analysis as Array<Record<string, unknown>>) || [];
  const codes = (data.document_codes as Record<string, unknown>) || {};
  const timeline = (data.timeline as Array<Record<string, unknown>>) || [];
  const observations = (data.observations as Array<Record<string, unknown>>) || [];
  const deviations = (data.guideline_deviations as Array<Record<string, unknown>>) || [];
  const summary = (data.report_summary as string[]) || [];
  const references = (data.references as Array<Record<string, unknown>>) || [];

  function patchReport(
    section: "patient_details" | "insurance_details" | "claim_details",
    key: string,
    value: string,
  ) {
    if (!onReportChange) return;
    const prev = (data[section] as Record<string, unknown>) || {};
    onReportChange({
      ...data,
      [section]: { ...prev, [key]: value },
      qa_section: localQa,
    });
  }

  async function downloadPdf(kind: "medical" | "inspection") {
    setDownloading(kind);
    try {
      const blob = await generatePdf({ ...data, qa_section: localQa }, kind);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const name = str(patient.name).replace(/\s+/g, "_");
      if (kind === "inspection") {
        a.download = name !== "—" ? `${name}_Inspection_Report.pdf` : "Glowix_Inspection_Report.pdf";
      } else {
        a.download = name !== "—" ? `${name}_Medical_Audit_Report.pdf` : "Glowix_Medical_Audit_Report.pdf";
      }
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloading(null);
    }
  }

  const verdict = str(data.compliance_verdict);
  const verdictVariant =
    verdict.toLowerCase().includes("non") || verdict.toLowerCase().includes("not")
      ? "danger"
      : verdict.toLowerCase().includes("partial")
        ? "warning"
        : "success";

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-sm text-slate-500">
            Ref: {str(data.audit_ref || data.report_ref)} ·{" "}
            {str(data.report_date || data.audit_date)}
          </p>
          <h2 className="mt-1 text-2xl font-bold text-slate-900">{str(patient.name)}</h2>
          <div className="mt-2 flex flex-wrap gap-2">
            <Badge variant={verdictVariant as "success"}>{verdict}</Badge>
            {str(fraud.risk_level) !== "—" && (
              <Badge variant={str(fraud.risk_level) === "High" ? "danger" : "warning"}>
                Fraud risk: {str(fraud.risk_level)}
              </Badge>
            )}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {onReportChange && (
            <Button
              variant="secondary"
              onClick={() => setEditingIdentity((v) => !v)}
            >
              <Pencil className="h-4 w-4" />
              {editingIdentity ? "Done editing" : "Edit identity"}
            </Button>
          )}
          <Button onClick={() => downloadPdf("medical")} disabled={downloading !== null}>
            <Download className="h-4 w-4" />
            {downloading === "medical" ? "Generating…" : "Download Medical Audit Report"}
          </Button>
          <Button
            variant="secondary"
            onClick={() => downloadPdf("inspection")}
            disabled={downloading !== null}
          >
            <Download className="h-4 w-4" />
            {downloading === "inspection" ? "Generating…" : "Download Inspection Report"}
          </Button>
        </div>
      </div>
      <p className="text-sm text-slate-500">
        Inspection Report is the QCI document-verification proforma (GMS/FOR/DV/01).
        Open any saved case, including older audits, and use either download.
      </p>

      {editingIdentity && (
        <p className="text-sm text-slate-500">
          Correct patient / hospital / insurance fields below. Changes apply to this
          report view and the next Medical Audit Report or Inspection Report download.
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Patient</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <EditableKV
              label="Name"
              value={patient.name}
              editable={editingIdentity}
              onChange={(v) => patchReport("patient_details", "name", v)}
            />
            <EditableKV
              label="Age"
              value={patient.age}
              editable={editingIdentity}
              onChange={(v) => patchReport("patient_details", "age", v)}
            />
            <EditableKV
              label="Sex"
              value={patient.sex}
              editable={editingIdentity}
              onChange={(v) => patchReport("patient_details", "sex", v)}
            />
          </CardContent>
        </Card>
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Claim</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <EditableKV
              label="Hospital"
              value={claim.hospital}
              editable={editingIdentity}
              onChange={(v) => patchReport("claim_details", "hospital", v)}
            />
            <EditableKV
              label="Diagnosis"
              value={claim.diagnosis}
              editable={editingIdentity}
              onChange={(v) => patchReport("claim_details", "diagnosis", v)}
            />
            <EditableKV
              label="Admission"
              value={claim.date_of_admission}
              editable={editingIdentity}
              onChange={(v) => patchReport("claim_details", "date_of_admission", v)}
            />
            <EditableKV
              label="Discharge"
              value={claim.date_of_discharge}
              editable={editingIdentity}
              onChange={(v) => patchReport("claim_details", "date_of_discharge", v)}
            />
          </CardContent>
        </Card>
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Insurance</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <EditableKV
              label="Company"
              value={insurance.insurance_company}
              editable={editingIdentity}
              onChange={(v) => patchReport("insurance_details", "insurance_company", v)}
            />
            <EditableKV
              label="Policy"
              value={insurance.policy_number}
              editable={editingIdentity}
              onChange={(v) => patchReport("insurance_details", "policy_number", v)}
            />
            <EditableKV
              label="Claim #"
              value={insurance.claim_incident_number}
              editable={editingIdentity}
              onChange={(v) =>
                patchReport("insurance_details", "claim_incident_number", v)
              }
            />
          </CardContent>
        </Card>
      </div>

      {summary.length > 0 && (
        <Section title="Executive summary">
          <Card>
            <CardContent className="pt-6">
              <ul className="space-y-2 text-sm text-slate-700">
                {summary.map((b, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="text-cyan-600">•</span>
                    {b}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </Section>
      )}

      {codes && codes.scanned ? (
        <Section title="QR / barcode authenticity">
          <Card>
            <CardContent className="pt-6 space-y-3">
              <p className="text-sm text-slate-800">
                <span className="text-slate-500">Related to this patient? </span>
                {str(codes.related_to_patient)}
              </p>
              <p className="text-sm text-slate-700">{str(codes.summary)}</p>
              {Array.isArray(codes.unique_codes) && codes.unique_codes.length > 0 && (
                <ul className="space-y-2 text-sm text-slate-700">
                  {(codes.unique_codes as Array<Record<string, unknown>>).slice(0, 8).map((g, i) => (
                    <li key={i} className="rounded-md border border-slate-100 p-2">
                      <p className="font-medium text-slate-900">
                        {str(g.format)} — related: {str(g.related)}
                      </p>
                      <p className="break-all text-xs text-slate-600">{str(g.payload)}</p>
                      <p className="text-xs text-slate-500">
                        {Array.isArray(g.pages) ? (g.pages as string[]).join(", ") : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </Section>
      ) : null}

      {docAnalysis.length > 0 && (
        <Section title="Document analysis">
          <div className="grid gap-4 md:grid-cols-2">
            {docAnalysis.map((row, i) => (
              <Card key={i}>
                <CardContent className="pt-5">
                  <div className="mb-2 flex items-start gap-2">
                    <FileText className="mt-0.5 h-4 w-4 shrink-0 text-cyan-600" />
                    <div>
                      <p className="font-medium text-slate-900">{str(row.document)}</p>
                      <p className="text-xs text-slate-500">{str(row.document_type)}</p>
                    </div>
                  </div>
                  <p className="text-sm text-slate-600">{str(row.key_content)}</p>
                  <References value={row.references} />
                </CardContent>
              </Card>
            ))}
          </div>
        </Section>
      )}

      {timeline.length > 0 && (
        <Section title="Clinical timeline">
          <Card>
            <CardContent className="pt-6">
              <ol className="relative space-y-4 border-l border-slate-200 pl-6">
                {timeline.map((ev, i) => (
                  <li key={i} className="relative">
                    <span className="absolute -left-[1.62rem] top-1.5 h-2.5 w-2.5 rounded-full bg-cyan-600 ring-4 ring-white" />
                    <p className="text-xs text-cyan-700">{str(ev.date)}</p>
                    <p className="text-sm text-slate-800">{str(ev.event)}</p>
                    <References value={ev.references} />
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        </Section>
      )}

      {deviations.length > 0 && (
        <Section title="Guideline deviations">
          <div className="space-y-3">
            {deviations.map((dev, i) => (
              <Card key={i} className="border-l-4 border-l-rose-500/60">
                <CardContent className="pt-5">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <p className="font-medium text-slate-900">{str(dev.issue)}</p>
                    <Badge variant="danger">{str(dev.severity)}</Badge>
                  </div>
                  <p className="text-sm text-slate-600">
                    <span className="text-slate-500">Guideline: </span>
                    {str(dev.guideline_expectation)}
                  </p>
                  <p className="mt-2 text-sm text-slate-700">
                    <span className="text-slate-500">Evidence: </span>
                    {str(dev.case_evidence)}
                  </p>
                  <References value={dev.references} />
                </CardContent>
              </Card>
            ))}
          </div>
        </Section>
      )}

      {observations.length > 0 && (
        <Section title="Observations">
          <div className="space-y-3">
            {observations.map((obs, i) => {
              const answer = str(obs.answer);
              const supported = obs.evidence_supported !== false;
              return (
                <Card key={i}>
                  <CardContent className="pt-5">
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <p className="font-medium text-slate-900">Q{i + 1}: {str(obs.question)}</p>
                      <Badge
                        variant={
                          answer.toLowerCase().includes("not supported")
                            ? "danger"
                            : answer.toLowerCase().includes("partial")
                              ? "warning"
                              : "success"
                        }
                      >
                        {answer}
                      </Badge>
                      {!supported && <Badge variant="warning">Weak citation</Badge>}
                    </div>
                    <p className="text-sm text-slate-700">{str(obs.analysis)}</p>
                    <References value={obs.references} />
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </Section>
      )}

      {(verification.notes as string[])?.length > 0 && (
        <Section title="Verification notes">
          <Card>
            <CardContent className="pt-6">
              <ul className="space-y-1 text-sm text-amber-800">
                {(verification.notes as string[]).map((n, i) => (
                  <li key={i}>• {n}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </Section>
      )}

      <Section title="Auditor conclusion">
        <Card>
          <CardContent className="pt-6">
            <p className="whitespace-pre-line text-sm leading-relaxed text-slate-700">
              {str(data.inference || data.auditor_conclusion)}
            </p>
            <References value={data.inference_references || data.auditor_conclusion_references} />
          </CardContent>
        </Card>
      </Section>

      {localQa.length > 0 && (
        <Section title="Follow-up Q&A">
          <div className="space-y-3">
            {localQa.map((qa, i) => (
              <Card key={i}>
                <CardContent className="pt-5">
                  <p className="font-medium text-slate-900">Q: {str(qa.question)}</p>
                  <p className="mt-2 text-sm text-slate-700">
                    <span className="text-slate-500">A: </span>
                    {str(qa.answer)}
                  </p>
                  {qa.justification && (
                    <p className="mt-2 text-sm text-slate-600">{qa.justification}</p>
                  )}
                  <References value={qa.references} />
                </CardContent>
              </Card>
            ))}
          </div>
        </Section>
      )}

      {references.length > 0 && (
        <Section title="References">
          <Card>
            <CardContent className="pt-6">
              <p className="mb-3 text-sm text-slate-600">
                Quoted findings are tied to these source documents.
              </p>
              <ul className="space-y-1 text-sm text-slate-800">
                {references.map((item, i) => (
                  <li key={i}>• {str(item.document)}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </Section>
      )}

      <Section title="Ask a follow-up question">
        <Card className="border-cyan-200">
          <CardContent className="pt-6">
            <div className="mb-4 flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cyan-50 text-cyan-700">
                <MessageCircleQuestion className="h-5 w-5" />
              </div>
              <div>
                <p className="font-medium text-slate-900">Ask about this case</p>
                <p className="text-sm text-slate-600">
                  Answers use the uploaded documents and selected guidelines (same session as this audit).
                </p>
              </div>
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const q = question.trim();
                if (!q) return;
                if (!sessionId) {
                  setAskError(
                    "Follow-up questions work right after a fresh audit. Re-run the audit to enable Ask.",
                  );
                  return;
                }
                setAsking(true);
                setAskError("");
                try {
                  const qa = await askFollowUp(q, sessionId);
                  const nextItems: QaItem[] = qa.qa_section?.length
                    ? qa.qa_section
                    : [
                        {
                          question: qa.question || q,
                          answer: qa.answer || "",
                          justification: qa.justification || "",
                        },
                      ];
                  const merged = [...localQa, ...nextItems];
                  setLocalQa(merged);
                  setQuestion("");
                  const nextReport = { ...data, qa_section: merged };
                  onReportChange?.(nextReport);
                  sessionStorage.setItem("last_audit_report", JSON.stringify(nextReport));
                } catch (err) {
                  const msg =
                    err instanceof Error ? err.message : "Failed to ask question";
                  setAskError(
                    /session|no longer available|re-run/i.test(msg)
                      ? msg
                      : msg || "Failed to ask question",
                  );
                } finally {
                  setAsking(false);
                }
              }}
              className="flex flex-col gap-3 sm:flex-row"
            >
              <Input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="e.g. Was endoscopy indicated for this diagnosis?"
                className="flex-1"
                disabled={asking}
              />
              <Button type="submit" disabled={asking || !question.trim()}>
                {asking ? "Asking…" : "Ask"}
              </Button>
            </form>
            {askError && (
              <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">
                {askError}
              </p>
            )}
            {!sessionId && !askError && (
              <p className="mt-3 text-xs text-slate-500">
                Tip: Ask works best on the report right after you finish a new audit.
              </p>
            )}
          </CardContent>
        </Card>
      </Section>

    </div>
  );
}
