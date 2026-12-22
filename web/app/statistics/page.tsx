"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppShell, PageHeader } from "@/components/app-shell";
import { useAuth } from "@/components/auth-provider";
import { deleteAudit, getCaseStatistics, stopAudit } from "@/lib/api";
import type { CaseStatistics } from "@/lib/types";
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

function isRunning(status?: string) {
  const value = (status || "").toLowerCase();
  return value === "running" || value === "queued";
}

export default function StatisticsPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [stats, setStats] = useState<CaseStatistics | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState("");

  async function refresh() {
    const next = await getCaseStatistics();
    setStats(next);
  }

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [user, loading, router]);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    const load = () => {
      getCaseStatistics()
        .then((next) => {
          if (!cancelled) setStats(next);
        })
        .catch(() => {
          if (!cancelled) setStats(null);
        });
    };
    load();
    const timer = window.setInterval(load, 5000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [user]);

  async function onStop(auditId: number) {
    setActionError("");
    setBusyId(auditId);
    try {
      await stopAudit(auditId);
      await refresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not stop this audit");
    } finally {
      setBusyId(null);
    }
  }

  async function onDelete(auditId: number) {
    const confirmed = window.confirm("Delete this audit record?");
    if (!confirmed) return;
    setActionError("");
    setBusyId(auditId);
    try {
      await deleteAudit(auditId);
      await refresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not delete this record");
    } finally {
      setBusyId(null);
    }
  }

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f7f9fc]">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-cyan-500 border-t-transparent" />
      </div>
    );
  }

  return (
    <AppShell>
      <PageHeader
        title="Statistics"
        description={
          stats?.scope === "all"
            ? "Sheets and time taken for every case"
            : "Sheets and time taken for your cases"
        }
      />
      <div className="mb-8 grid gap-4 sm:grid-cols-4">
        {[
          { label: "Cases", value: stats?.case_count ?? "—" },
          { label: "Completed", value: stats?.completed_count ?? "—" },
          { label: "Sheets", value: stats?.total_sheets ?? "—" },
          { label: "Average time", value: formatDuration(stats?.average_duration_seconds) },
        ].map((item) => (
          <Card key={item.label}>
            <CardContent className="pt-6">
              <p className="text-sm text-slate-500">{item.label}</p>
              <p className="text-2xl font-bold text-slate-900">{item.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>
      <Card>
        <CardContent className="overflow-x-auto pt-6">
          {actionError && <p className="mb-3 text-sm text-rose-600">{actionError}</p>}
          <table className="w-full min-w-[960px] table-fixed text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Case</th>
                <th className="py-2 pr-3 font-medium">Patient</th>
                <th className="py-2 pr-3 font-medium">Files</th>
                <th className="py-2 pr-3 font-medium">Sheets</th>
                <th className="py-2 pr-3 font-medium">Time taken</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 font-medium">Started</th>
                <th className="w-36 py-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {(stats?.cases || []).map((item) => (
                <tr key={item.id} className="border-t border-slate-100">
                  <td className="py-2 pr-3">
                    <Link href={`/audit/report?id=${item.id}`} className="text-cyan-700 hover:underline">
                      {item.audit_ref || `Audit #${item.id}`}
                    </Link>
                  </td>
                  <td className="py-2 pr-3">{item.patient_name || "—"}</td>
                  <td className="py-2 pr-3">{item.file_count ?? "—"}</td>
                  <td className="py-2 pr-3">{item.sheet_count ?? "—"}</td>
                  <td className="py-2 pr-3">{formatDuration(item.duration_seconds)}</td>
                  <td className="py-2 pr-3">{item.status || "—"}</td>
                  <td className="py-2 pr-3">{item.created_at || "—"}</td>
                  <td className="py-2">
                    {isRunning(item.status) ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        className="whitespace-nowrap"
                        disabled={busyId === item.id}
                        onClick={() => onStop(item.id)}
                      >
                        Stop running
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        className="whitespace-nowrap"
                        disabled={busyId === item.id}
                        onClick={() => onDelete(item.id)}
                      >
                        Delete
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {stats && stats.cases.length === 0 && (
            <p className="py-6 text-sm text-slate-500">No cases yet.</p>
          )}
        </CardContent>
      </Card>
    </AppShell>
  );
}
