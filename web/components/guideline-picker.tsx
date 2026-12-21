"use client";

import { useMemo, useState } from "react";
import { Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";

function guidelineMatches(name: string, query: string) {
  const tokens = query
    .trim()
    .toLowerCase()
    .replace(/[_-]+/g, " ")
    .split(/\s+/)
    .filter(Boolean);
  if (!tokens.length) return true;
  const haystack = name.toLowerCase().replace(/[_-]+/g, " ");
  return tokens.every((token) => haystack.includes(token));
}

export function GuidelinePicker({
  available,
  selected,
  onChange,
}: {
  available: string[];
  selected: string[];
  onChange: (next: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(
    () => available.filter((name) => guidelineMatches(name, query)),
    [available, query],
  );

  function toggle(name: string) {
    onChange(
      selected.includes(name)
        ? selected.filter((item) => item !== name)
        : [...selected, name],
    );
  }

  return (
    <>
      <div className="mb-4 flex items-start justify-between gap-3">
        <h3 className="font-semibold text-slate-900">Guidelines</h3>
        <p className="text-xs text-slate-500">
          {selected.length} selected
          {available.length ? ` · ${available.length} available` : ""}
        </p>
      </div>
      <div className="relative mb-3">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search guidelines by name"
          aria-label="Search guidelines by name"
          className="pl-9"
          disabled={available.length === 0}
        />
      </div>
      {selected.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-2">
          {selected.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => onChange(selected.filter((item) => item !== name))}
              className="inline-flex max-w-full items-center gap-1 rounded-full border border-cyan-200 bg-cyan-50 px-2.5 py-1 text-xs text-cyan-800"
              title={`Remove ${name}`}
            >
              <span className="truncate">{name}</span>
              <X className="h-3 w-3 shrink-0" />
            </button>
          ))}
        </div>
      )}
      <div className="max-h-[280px] space-y-2 overflow-y-auto pr-1">
        {available.length === 0 ? (
          <p className="text-sm text-slate-500">Loading guidelines…</p>
        ) : filtered.length === 0 ? (
          <p className="text-sm text-slate-500">No guidelines match “{query.trim()}”.</p>
        ) : (
          filtered.map((name) => {
            const on = selected.includes(name);
            return (
              <label
                key={name}
                className={`flex cursor-pointer items-start gap-3 rounded-xl border px-3 py-2.5 text-sm transition ${
                  on
                    ? "border-cyan-300 bg-cyan-50 text-cyan-800"
                    : "border-slate-200 text-slate-600 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={on}
                  onChange={() => toggle(name)}
                />
                <span className="break-all">{name}</span>
              </label>
            );
          })
        )}
      </div>
    </>
  );
}
