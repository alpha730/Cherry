/* eslint-disable @next/next/no-img-element */
import { AlertTriangle, ArrowRightLeft, CheckCircle2, Loader2, Search } from "lucide-react";
import { inr } from "@/lib/checks";
import type { AgentStep } from "@/lib/types";
import type { AgentView } from "@/lib/use-audit-stream";
import { cn } from "@/lib/utils";

interface Pick {
  asin: string;
  title: string;
  price?: number | null;
  image?: string | null;
  reason?: string | null;
}

function lastOf(steps: AgentStep[], type: string): AgentStep | undefined {
  return [...steps].reverse().find((s) => s.step_type === type);
}

export function AgentCard({ view, sellerAsin }: { view: AgentView; sellerAsin?: string }) {
  const { persona: p, steps, result, error } = view;
  const decide = lastOf(steps, "decide");
  const h2h = lastOf(steps, "head_to_head");
  const decideData = decide?.data as { pick?: Pick; dropped_reasons?: unknown[]; reasked?: boolean } | undefined;
  const pick = decideData?.pick;
  const dropped = decideData?.dropped_reasons?.length ?? 0;
  const h2hPick = (h2h?.data as { pick?: Pick; is_seller?: boolean } | undefined);

  let badge: { text: string; cls: string } | null = null;
  if (result) {
    if (result.pick_asin === sellerAsin) badge = { text: "Picked you", cls: "bg-success-bg text-success" };
    else if (!result.discovered) badge = { text: "Didn't find you", cls: "bg-muted text-ink-2" };
    else badge = { text: "Picked competitor", cls: "bg-accent text-accent-foreground" };
  }

  return (
    <div className={cn("flex flex-col rounded-xl border bg-card p-4", error ? "border-primary/40" : "border-border")}>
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
        {steps.map((s, i) => (
          <li key={i} className={cn("flex gap-2", s.step_type === "model_switch" ? "text-warning" : "text-ink-2")}>
            {s.step_type === "model_switch" ? <ArrowRightLeft className="mt-0.5 size-3.5 shrink-0" />
              : <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />}
            <span>{s.message}</span>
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
              <p className="line-clamp-1 font-medium">{pick.title}</p>
              <p className="text-ink-2">{inr(pick.price)}</p>
              {pick.reason && <p className="mt-0.5 line-clamp-2 text-muted-foreground">{pick.reason}</p>}
            </div>
          </div>
          {dropped > 0 && (
            <p className="mt-2 text-xs text-warning">
              {dropped} reason{dropped > 1 ? "s" : ""} dropped: quoted values were not found in the product data.
            </p>
          )}
          {h2hPick?.pick && (
            <p className="mt-2 text-xs text-ink-2">
              Shown your product head-to-head: {h2hPick.is_seller ? "would pick yours" : `still prefers ${h2hPick.pick.title.slice(0, 40)}…`}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
