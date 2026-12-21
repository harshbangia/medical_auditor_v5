"use client";

import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import {
  caseDocumentDownloadUrl,
  caseDocumentsZipUrl,
  downloadCaseFile,
  getCaseDocuments,
} from "@/lib/api";
import type { CaseDocumentPackage } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export function DocumentPackage({ auditId }: { auditId: number }) {
  const [pack, setPack] = useState<CaseDocumentPackage | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    getCaseDocuments(auditId)
      .then(setPack)
      .catch(() => setPack(null));
  }, [auditId]);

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
    <Card className="mb-6">
      <CardContent className="pt-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold text-slate-900">Case documents</h3>
            <p className="text-sm text-slate-500">
              {pack.documents.length} file(s) · {pack.sheet_count ?? 0} sheet(s)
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
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">Original file</th>
                  <th className="py-2 pr-3 font-medium">Category</th>
                  <th className="py-2 pr-3 font-medium">Sheets</th>
                  <th className="py-2 pr-3 font-medium">Download name</th>
                  <th className="py-2 font-medium" />
                </tr>
              </thead>
              <tbody>
                {pack.documents.map((doc) => (
                  <tr key={doc.id} className="border-t border-slate-100">
                    <td className="py-2 pr-3 text-slate-800">{doc.original_filename}</td>
                    <td className="py-2 pr-3 text-slate-700">{doc.category}</td>
                    <td className="py-2 pr-3 text-slate-700">{doc.sheet_count}</td>
                    <td className="py-2 pr-3 text-slate-600">{doc.download_filename}</td>
                    <td className="py-2 text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy !== "" || !doc.id}
                        onClick={() => doc.id && downloadOne(doc.id, doc.download_filename || doc.original_filename)}
                      >
                        {busy === String(doc.id) ? "…" : "Download"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
      </CardContent>
    </Card>
  );
}
