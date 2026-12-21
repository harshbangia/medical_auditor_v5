"use client";

import { useEffect, useMemo, useState } from "react";
import { Download } from "lucide-react";
import {
  caseDocumentDownloadUrl,
  caseDocumentsZipUrl,
  downloadCaseFile,
  getCaseDocuments,
} from "@/lib/api";
import type { CaseDocumentItem, CaseDocumentPackage } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

function formatDuration(seconds: number | null | undefined) {
  if (seconds == null) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  if (hours) return `${hours}h ${minutes}m`;
  if (minutes) return `${minutes}m ${rest}s`;
  return `${rest}s`;
}

export function DocumentPackage({ auditId }: { auditId: number }) {
  const [pack, setPack] = useState<CaseDocumentPackage | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    getCaseDocuments(auditId)
      .then(setPack)
      .catch(() => setPack(null));
  }, [auditId]);

  const groups = useMemo(() => {
    const map = new Map<string, CaseDocumentItem[]>();
    for (const doc of pack?.documents || []) {
      const key = doc.category || "Other Supporting Record";
      const list = map.get(key) || [];
      list.push(doc);
      map.set(key, list);
    }
    return Array.from(map.entries());
  }, [pack]);

  async function downloadOne(documentId: number, filename: string) {
    setBusy(String(documentId));
    setError("");
    try {
      await downloadCaseFile(caseDocumentDownloadUrl(auditId, documentId), filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setBusy("");
    }
  }

  async function downloadAll() {
    setBusy("zip");
    setError("");
    try {
      await downloadCaseFile(caseDocumentsZipUrl(auditId), `Case_${auditId}_Documents.zip`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setBusy("");
    }
  }

  if (!pack) return null;

  return (
    <Card className="mb-6 overflow-hidden">
      <CardContent className="pt-6">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-semibold text-slate-900">Case documents</h3>
            <p className="text-sm text-slate-500">
              {pack.documents.length} file(s) · {pack.sheet_count ?? 0} sheet(s) · Time taken{" "}
              {formatDuration(pack.duration_seconds)}
            </p>
          </div>
          {pack.available && (
            <Button variant="secondary" onClick={downloadAll} disabled={busy !== ""}>
              <Download className="h-4 w-4" />
              {busy === "zip" ? "Preparing…" : "Download all"}
            </Button>
          )}
        </div>
        {!pack.available ? (
          <p className="text-sm text-slate-500">
            Original files were not stored for this earlier case, so individual downloads are unavailable.
          </p>
        ) : (
          <div className="space-y-4">
            {groups.map(([category, docs]) => (
              <section key={category} className="overflow-hidden rounded-xl border border-slate-200">
                <div className="flex items-center justify-between bg-slate-50 px-4 py-2">
                  <h4 className="text-sm font-semibold text-slate-800">{category}</h4>
                  <span className="text-xs text-slate-500">
                    {docs.length} file(s) · {docs.reduce((sum, doc) => sum + (doc.sheet_count || 0), 0)} sheet(s)
                  </span>
                </div>
                <ul>
                  {docs.map((doc) => (
                    <li
                      key={doc.id}
                      className="flex items-center gap-3 border-t border-slate-100 px-4 py-3"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-slate-800" title={doc.original_filename}>
                          {doc.original_filename}
                        </p>
                        <p className="truncate text-xs text-slate-500" title={doc.download_filename}>
                          {doc.sheet_count} sheet(s)
                          {doc.download_filename ? ` · ${doc.download_filename}` : ""}
                        </p>
                      </div>
                      <Button
                        size="sm"
                        variant="secondary"
                        className="shrink-0"
                        disabled={busy !== "" || !doc.id}
                        onClick={() =>
                          doc.id && downloadOne(doc.id, doc.download_filename || doc.original_filename)
                        }
                      >
                        {busy === String(doc.id) ? "…" : "Download"}
                      </Button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
        {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
      </CardContent>
    </Card>
  );
}
