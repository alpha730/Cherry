"use client";

import { createContext, use, useEffect, useState } from "react";
import { Database, X } from "lucide-react";
import { api } from "@/lib/api";
import type { TrailOut } from "@/lib/types";
import { cn } from "@/lib/utils";

/** API trail: click any number to see the Scrapingdog call(s) behind it (from api_calls + api_cache). */
const TrailCtx = createContext<((field: string) => void) | null>(null);

export function TrailProvider({ auditId, children }: { auditId: string; children: React.ReactNode }) {
  const [field, setField] = useState<string | null>(null);
  const [result, setResult] = useState<{ field: string; data?: TrailOut; error?: string } | null>(null);

  useEffect(() => {
    if (!field) return;
    let live = true;
    api<TrailOut>(`/audits/${auditId}/trail?field=${encodeURIComponent(field)}`)
      .then((d) => live && setResult({ field, data: d }))
      .catch((e) => live && setResult({ field, error: e.message }));
    return () => { live = false; };
  }, [auditId, field]);
  // only show the result that belongs to the currently open field
  const current = result && result.field === field ? result : null;
  const data = current?.data ?? null;
  const error = current?.error ?? null;

  return (
    <TrailCtx value={setField}>
      {children}
      {field && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/25 backdrop-blur-[2px]" onClick={() => setField(null)}>
          <aside className="h-full w-full max-w-md overflow-y-auto border-l border-border glass-data p-5"
                 onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="flex items-center gap-2 font-heading text-lg font-semibold"><Database className="size-4" /> API trail</p>
                <p className="text-sm text-ink-2">{data?.description ?? field}</p>
              </div>
              <button aria-label="Close" className="rounded-md p-1 hover:bg-muted" onClick={() => setField(null)}><X className="size-4" /></button>
            </div>
            {error && <p className="mt-4 text-sm text-destructive">{error}</p>}
            {!data && !error && <p className="mt-4 text-sm text-muted-foreground">Loading…</p>}
            {data && data.calls.length === 0 && <p className="mt-4 text-sm text-ink-2">No Scrapingdog call is logged for this value in this audit.</p>}
            <ul className="mt-4 space-y-3">
              {data?.calls.map((c) => (
                <li key={c.id} className="rounded-lg border border-border p-3 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{c.api}</span>
                    <span className={cn("rounded-full px-2 py-0.5 text-xs", c.cached ? "bg-muted text-ink-2" : "bg-success-bg text-success")}>
                      {c.cached ? "cached" : "live"}
                    </span>
                  </div>
                  <p className="mt-1 break-all font-mono text-xs text-ink-2">{c.endpoint}</p>
                  <pre className="mt-2 overflow-x-auto rounded bg-muted p-2 text-xs">{JSON.stringify(c.params, null, 2)}</pre>
                  <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs text-ink-2">
                    <dt>Credits</dt><dd className="text-foreground">{c.credits}</dd>
                    <dt>Called</dt><dd className="text-foreground">{new Date(c.called_at).toLocaleString("en-IN")}</dd>
                    {c.data_fetched_at && <><dt>Data fetched</dt><dd className="text-foreground">{new Date(c.data_fetched_at).toLocaleString("en-IN")}</dd></>}
                    {c.latency_ms !== null && c.latency_ms !== undefined && <><dt>Latency</dt><dd className="text-foreground">{c.latency_ms} ms</dd></>}
                    <dt>Call id</dt><dd className="text-foreground">#{c.id}</dd>
                  </dl>
                </li>
              ))}
            </ul>
          </aside>
        </div>
      )}
    </TrailCtx>
  );
}

/** A number that opens its API trail. */
export function T({ field, children, className }: { field?: string; children: React.ReactNode; className?: string }) {
  const open = use(TrailCtx);
  if (!field || !open) return <span className={className}>{children}</span>;
  return (
    <button type="button" onClick={() => open(field)} title="Show the Scrapingdog call behind this number"
            className={cn("underline decoration-dotted decoration-primary/50 underline-offset-2 hover:text-primary", className)}>
      {children}
    </button>
  );
}
