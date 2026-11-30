/* eslint-disable @next/next/no-img-element */
import { AlertTriangle, ArrowRightLeft, CheckCircle2, Loader2, Search } from "lucide-react";
import { inr } from "@/lib/checks";
import type { AgentStep } from "@/lib/types";
import type { AgentView } from "@/lib/use-audit-stream";
import { cn } from "@/lib/utils";

/** Cut at a word boundary with an ellipsis; callers put the full text in a title attribute. */
export function shortName(t: string, n = 60): string {
  const s = t.replace(/\s+/g, " ").trim();
  if (s.length <= n) return s;
  const cut = s.slice(0, n).replace(/\s+\S*$/, "").replace(/[\s,|\-–(]+$/, "");
  return (cut || s.slice(0, n)) + "…";
}

// steps shown elsewhere: market range is in the audit header, head-to-head is in the card footer
const HIDDEN_STEPS = new Set(["widen", "head_to_head"]);

function lastOf(steps: AgentStep[], type: string): AgentStep | undefined {
  return [...steps].reverse().find((s) => s.step_type === type);
}

export function AgentCard({ view, sellerAsin }: { view: AgentView; sellerAsin?: string }) {
  const { persona: p, steps, result, error } = view;
  const decide = lastOf(steps, "decide");
  const h2h = lastOf(steps, "head_to_head");
  const decideData = decide?.data as { dropped_reasons?: unknown[]; reasked?: boolean } | undefined;
  const pick = view.pick;
  const dropped = decideData?.dropped_reasons?.length ?? 0;
  const h2hData = h2h?.data as { is_seller?: boolean; reason?: string | null } | undefined;

  let badge: { text: string; cls: string } | null = null;
  if (result) {
    if (result.pick_asin === sellerAsin) badge = { text: "Picked you", cls: "bg-success-bg text-success" };
    else if (!result.discovered) badge = { text: "Didn't find you", cls: "bg-muted text-ink-2" };
    else badge = { text: "Picked competitor", cls: "bg-accent text-accent-foreground" };
  }

  return (
    <div className={cn("flex flex-col rounded-xl border glass-card p-4", error ? "border-primary/40" : "border-border")}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-heading font-semibold">{p.name}</p>
          <p className="text-xs text-muted-foreground">
            {p.age_band} · {p.city_tier} · budget {inr(p.budget_inr)}{p.split === "held_out" ? " · held-out" : ""}
          </p>
        </div>
        {badge && <span className={cn("shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium", badge.cls)}>{badge.text}</span>}
        {!badge && !error && <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" />}
        {error && <AlertTriangle className="size-4 shrink-0 text-primary" />}
      </div>
      <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-muted px-2.5 py-1.5 text-sm">
        <Search className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" /> <span>“{p.query}”</span>
      </p>

      <ol className="mt-3 space-y-1.5 text-[13px]">
        {steps.filter((s) => !HIDDEN_STEPS.has(s.step_type)).map((s, i) => (
          <li key={i} className={cn("flex gap-2", s.step_type === "model_switch" ? "text-warning" : "text-ink-2")}>
            {s.step_type === "model_switch" ? <ArrowRightLeft className="mt-0.5 size-3.5 shrink-0" />
              : <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />}
            <span title={s.message}>{s.message}</span>
          </li>
        ))}
        {!result && !error && (
          <li className="flex gap-2 text-muted-foreground"><Loader2 className="mt-0.5 size-3.5 animate-spin" /> working…</li>
        )}
      </ol>

      {error && (
        <p className="mt-3 rounded-lg border border-primary/20 bg-accent p-2.5 text-[13px] text-accent-foreground">
          Agent failed: {error}. Excluded from the score.
        </p>
      )}

      {pick && (
        <div className="mt-auto pt-3">
          <div className="flex gap-3 rounded-lg border border-border p-2.5">
            <div className="flex size-12 shrink-0 items-center justify-center overflow-hidden rounded-md bg-white">
              {pick.image && <img src={pick.image} alt="" className="max-h-full max-w-full object-contain" />}
            </div>
            <div className="min-w-0 text-[13px]">
              <p className="font-medium" title={pick.title}>{shortName(pick.title)}</p>
              <p className="text-ink-2">{inr(pick.price)}</p>
              {pick.reason && <p className="mt-0.5 line-clamp-2 text-muted-foreground">{pick.reason}</p>}
            </div>
          </div>
          {dropped > 0 && (
            <p className="mt-2 text-xs text-warning">
              {dropped} reason{dropped > 1 ? "s" : ""} dropped: quoted values were not found in the product data.
            </p>
          )}
          {h2hData && (
            <p className="mt-2 rounded-md bg-muted px-2.5 py-1.5 text-xs text-ink-2" title={h2hData.reason ?? undefined}>
              Head-to-head vs your product:{" "}
              {h2hData.is_seller
                ? <b className="text-success">switched to yours</b>
                : <>kept <span title={pick.title}>{shortName(pick.title, 40)}</span></>}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
