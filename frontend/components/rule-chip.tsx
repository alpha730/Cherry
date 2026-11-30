"use client";

import { useState } from "react";
import { BookCheck, ExternalLink } from "lucide-react";
import type { FixChange, GuidelineRule } from "@/lib/types";
import { cn } from "@/lib/utils";

const day = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
};

/** "Amazon rule" chip on a proposed change. Click to read the rule text, its official source and when it was fetched. */
export function RuleChip({ change, rules }: { change: FixChange; rules: GuidelineRule[] }) {
  const [open, setOpen] = useState(false);
  const cited = (change.rule_ids ?? []).map((id) => rules.find((r) => r.id === id)).filter((r): r is GuidelineRule => !!r);
  if (!cited.length) {
    if (!change.rule_note) return null;
    return <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground" title="No Amazon guideline page we hold mentions this field">{change.rule_note === "guidelines not loaded" ? "Guidelines not loaded" : "No specific rule found"}</span>;
  }
  const panel = `rules-${change.id}`;
  return (
    <span className="relative inline-flex">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls={panel}
              className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition-colors",
                open ? "bg-primary text-primary-foreground" : "bg-accent text-accent-foreground hover:bg-primary/15")}>
        <BookCheck className="size-3" /> Amazon rule{cited.length > 1 ? ` ×${cited.length}` : ""}
      </button>
      {open && (
        <span id={panel} role="dialog" aria-label="Amazon rules this change follows"
              className="glass absolute left-0 top-full z-40 mt-1.5 block w-[min(26rem,80vw)] space-y-3 rounded-xl border border-border p-3 text-left text-xs">
          {change.rule_quote && (
            <span className="block rounded-lg border-l-2 border-primary bg-accent/40 px-2.5 py-1.5">
              <span className="block text-[10px] font-medium uppercase tracking-wide text-primary">The rule for this field</span>
              <span className="mt-0.5 block whitespace-pre-line text-foreground">{change.rule_quote}</span>
            </span>
          )}
          {cited.map((r) => (
            <span key={r.id} className="block">
              <span className="flex items-center justify-between gap-2">
                <span className="font-medium text-foreground">{r.heading}</span>
                <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-ink-2">{r.id}</span>
              </span>
              <span className="mt-1 block max-h-28 overflow-y-auto whitespace-pre-line text-ink-2">{r.body.replace(/^### /gm, "")}</span>
              {r.us_note && <span className="mt-1 block text-warning">{r.us_note}</span>}
              <span className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
                <a href={r.source_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                  {r.region === "IN" ? "Amazon India" : "Amazon US"} source <ExternalLink className="size-3" />
                </a>
                <span>Fetched {day(r.fetched_at)}</span>
              </span>
            </span>
          ))}
        </span>
      )}
    </span>
  );
}
