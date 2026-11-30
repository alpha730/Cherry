"use client";

import { useEffect, useState } from "react";
import { Gauge } from "lucide-react";
import { api } from "@/lib/api";
import type { QuotaOut } from "@/lib/types";
import { cn } from "@/lib/utils";

const short = (m: string) => m.replace(/^gemini-/, "").replace(/^openai\//, "").replace(/^qwen\//, "").replace(/^nvidia\//, "").replace(/:free$/, "");
const compact = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}K` : String(n));
const at = (d: string) => new Date(d).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });

/** "Quota today": free-tier requests left per LLM model (RPD minus requests sent since the daily reset;
 *  models out for the day come from llm_quota_state). Refreshes every minute. */
export function LlmQuota() {
  const [q, setQ] = useState<QuotaOut | null>(null);
  useEffect(() => {
    let live = true;
    const load = () => api<QuotaOut>("/llm-quota").then((x) => live && setQ(x)).catch(() => undefined);
    load();
    const t = setInterval(load, 60_000);
    return () => { live = false; clearInterval(t); };
  }, []);
  if (!q) return null;
  return (
    <div className="border-t border-border pt-2 text-xs">
      <p className="mb-1 inline-flex items-center gap-1.5 text-ink-2"><Gauge className="size-3.5" /> LLM quota today (requests left)</p>
      <ul className="space-y-0.5">
        {q.models.map((m) => (
          <li key={`${m.provider}:${m.model}`} className="flex justify-between gap-2"
              title={`${m.provider}:${m.model}: ${m.used_today} sent since the daily reset${m.rpd ? ` of ${m.rpd}` : ""}`}>
            <span className="truncate text-muted-foreground">{short(m.model)}</span>
            <span className={cn("shrink-0 tabular-nums", m.exhausted_until || m.left === 0 ? "text-primary" : "text-foreground")}>
              {m.exhausted_until ? `out until ${at(m.exhausted_until)}` : m.left === null ? "no daily cap" : compact(m.left)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
