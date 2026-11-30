"use client";

/* eslint-disable @next/next/no-img-element */
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleSlash, Info, XCircle } from "lucide-react";
import { AuditTabs } from "@/components/audit-tabs";
import { GlassCard } from "@/components/glass";
import { ProductCard } from "@/components/product-card";
import { RunAgain } from "@/components/run-again";
import { T, TrailProvider } from "@/components/trail";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { inr } from "@/lib/checks";
import type { AuditResults, EvidenceRow, Reason, ScoreRates } from "@/lib/types";
import { cn } from "@/lib/utils";

const TAG: Record<string, { label: string; cls: string }> = {
  listing: { label: "Listing fix", cls: "bg-success-bg text-success" },
  business: { label: "Business", cls: "bg-warning-bg text-warning" },
  ads: { label: "Ads", cls: "bg-muted text-ink-2" },
};

// Presentation label for the score (the number itself is computed by the backend from stored data).
function scoreLabel(s: number): string {
  if (s >= 70) return "AI shopping agents often pick your product";
  if (s >= 40) return "AI shopping agents sometimes pick your product";
  if (s >= 15) return "AI shopping agents usually pick a competitor";
  return "AI shopping agents almost never pick your product";
}

export default function ResultsPage() {
  const { id } = useParams<{ id: string }>();
  const [r, setR] = useState<AuditResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<AuditResults>(`/audits/${id}/results`).then(setR).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <><AuditTabs id={id} /><p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">{error}</p></>;
  if (!r) return <><AuditTabs id={id} /><Skeleton className="h-64 w-full" /></>;
  if (r.audit.status === "running") return <><AuditTabs id={id} /><p className="text-sm text-ink-2">The audit is still running. Results appear when all agents finish.</p></>;
  if (!r.score) {
    return (<><AuditTabs id={id} />
      <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">
        <span className="min-w-0 flex-1">No score for this audit{r.audit.error ? `: ${r.audit.error}` : " (it finished before scoring was added, or every agent failed)."}</span>
        {r.audit.status === "failed" && <RunAgain auditId={id} />}
      </div></>);
  }
  const s = r.score;
  const seller = r.snapshot!;
  const rows = Object.fromEntries((r.verdict?.evidence_table ?? []).map((e) => [e.key, e])) as Record<string, EvidenceRow>;
  const chatgpt = r.engines.find((e) => e.engine === "chatgpt");
  const failedAgents = r.runs.filter((x) => x.status === "failed");
  const partial = r.audit.status === "failed";
  const totalAgents = r.personas.length || r.runs.length;

  return (
    <TrailProvider auditId={id}>
      <AuditTabs id={id} />
      {partial && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning/30 bg-warning-bg p-3 text-sm text-warning">
          <span className="min-w-0 flex-1"><b>Partial: {s.n_agents} of {totalAgents} agents.</b> This audit stopped early; the score and reasons use only the agents that finished.</span>
          <RunAgain auditId={id} />
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <GlassCard liquid className="p-6 text-center">
          <p className="text-sm text-ink-2">Cherry Score</p>
          <p className="font-heading text-7xl font-bold tracking-tight text-primary">{Math.round(s.cherry_score)}</p>
          <p className="text-sm text-muted-foreground">out of 100</p>
          <p className="mt-3 font-medium">{scoreLabel(s.cherry_score)}</p>
          <p className="mt-3 text-xs text-muted-foreground">
            100 × ({s.weights?.discovery}·D + {s.weights?.shortlist}·S + {s.weights?.pick}·P + {s.weights?.real_ai}·R),
            over {s.n_agents} completed buyer agents{failedAgents.length ? ` (${failedAgents.length} failed, excluded)` : ""}.
          </p>
        </GlassCard>
        <section className="rounded-xl border border-border glass-card p-6">
          <h2 className="font-heading text-lg font-semibold">How buyers&apos; AI agents treated you</h2>
          <Funnel s={s} chatgptUnavailable={!!chatgpt && !chatgpt.available} chatgptError={chatgpt?.error} />
        </section>
      </div>

      <section className="mt-6">
        <h2 className="mb-3 font-heading text-lg font-semibold">Top reasons you lost</h2>
        {r.verdict?.error && <p className="mb-3 rounded-lg border border-warning/30 bg-warning-bg p-3 text-sm text-warning">{r.verdict.error}</p>}
        {r.verdict && r.verdict.reasons.length === 0 && !r.verdict.error && (
          <p className="rounded-lg border border-border glass-row p-3 text-sm text-ink-2">
            {r.verdict.summary ?? "No loss reason passed the evidence check for this audit."}
          </p>
        )}
        <div className="grid gap-4 md:grid-cols-3">
          {r.verdict?.reasons.map((x, i) => <ReasonCard key={i} reason={x} rows={rows} n={s.n_agents} auditId={id} />)}
        </div>
        {!!r.verdict?.dropped_reasons.length && (
          <p className="mt-2 text-xs text-muted-foreground">
            {r.verdict.dropped_reasons.length} candidate reason(s) were dropped by the faithfulness filter (they cited numbers not in the evidence).
          </p>
        )}
      </section>

      <section className="mt-8">
        <h2 className="mb-3 font-heading text-lg font-semibold">Your product vs the products that won</h2>
        <div className="overflow-x-auto rounded-xl border border-border glass-data">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-muted text-left text-xs text-ink-2">
              <tr><th className="p-3">Product</th><th className="p-3">Price</th><th className="p-3">Rating</th><th className="p-3">Reviews</th><th className="p-3">Images</th><th className="p-3">A+</th><th className="p-3">Amazon&apos;s Choice</th><th className="p-3">Picked by</th></tr>
            </thead>
            <tbody>
              <Row title={`You: ${seller.title}`} asin={seller.asin} image={seller.main_image} price={seller.price} rating={seller.rating}
                   reviews={seller.review_count} images={seller.images.length} aplus={seller.has_aplus} ac={seller.badges.amazons_choice}
                   picked={r.runs.filter((x) => x.result?.pick_asin === seller.asin).length} highlight />
              {r.picks.map((p) => (
                <Row key={p.asin} title={p.title} asin={p.asin} image={p.image} price={p.price} rating={p.rating} reviews={p.review_count}
                     images={p.image_count} aplus={p.has_aplus} ac={p.amazons_choice} picked={p.picked_by.length} />
              ))}
            </tbody>
          </table>
        </div>
        {rows.spec_coverage && (
          <p className="mt-2 text-sm text-ink-2">Spec coverage: <T field={rows.spec_coverage.trail[0]}>{rows.spec_coverage.seller_value}</T> ({rows.spec_coverage.competitor_value}).</p>
        )}
      </section>

      <section className="mt-8 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="min-w-0">
          <h2 className="mb-3 font-heading text-lg font-semibold">Query by query</h2>
          <ul className="divide-y divide-border rounded-xl border border-border glass-card">
            {r.per_query.map((q) => (
              <li key={q.persona_id} className="flex items-center gap-3 p-3 text-sm">
                {q.outcome === "won" ? <CheckCircle2 className="size-4 text-success" /> : q.outcome === "lost" ? <XCircle className="size-4 text-primary" />
                  : q.outcome === "not_found" ? <CircleSlash className="size-4 text-ink-2" /> : <AlertTriangle className="size-4 text-warning" />}
                <T field={`search:${q.persona_id}`} className="min-w-0 flex-1 truncate text-left">“{q.query}”</T>
                <span className="shrink-0 text-xs text-ink-2">
                  {q.outcome === "won" ? "picked you" : q.outcome === "lost" ? `found you${q.organic_position ? ` at #${q.organic_position}` : ""}, picked a competitor`
                    : q.outcome === "not_found" ? "didn't find you" : "agent failed (excluded)"}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <div className="min-w-0">
          <h2 className="mb-3 font-heading text-lg font-semibold">Evidence</h2>
          <ul className="space-y-2">
            {(r.verdict?.evidence_table ?? []).map((e) => (
              <li key={e.key} className="rounded-lg border border-border glass-row p-3 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{e.signal}{e.seller_behind && <span className="ml-2 rounded bg-accent px-1.5 py-0.5 text-[11px] text-accent-foreground">you&apos;re behind</span>}</span>
                  <span className={cn("rounded-full px-2 py-0.5 text-xs", TAG[e.fixable_by].cls)}>{TAG[e.fixable_by].label}</span>
                </div>
                <p className="mt-1 text-ink-2">
                  You: <T field={e.trail[0]}>{e.seller_value}</T> · Others: <T field={e.trail[1] ?? e.trail[0]}>{e.competitor_value}</T>
                </p>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <ProductCardFooter seller={seller} />
    </TrailProvider>
  );
}

function Funnel({ s, chatgptUnavailable, chatgptError }: { s: ScoreRates; chatgptUnavailable: boolean; chatgptError?: string | null }) {
  const bars = [
    { label: "Discovered", n: s.discovered_n, of: s.n_agents, hint: "found you in their own Amazon search" },
    { label: "Shortlisted", n: s.shortlisted_n, of: s.n_agents, hint: "put you in their top 3" },
    { label: "Picked", n: s.picked_n, of: s.n_agents, hint: "chose to buy yours" },
    { label: "Real-AI mentions", n: s.real_ai_mentions, of: s.real_ai_answers, hint: "real AI answers that name you" },
  ];
  return (
    <div className="mt-4 space-y-4">
      {bars.map((b) => (
        <div key={b.label}>
          <div className="flex justify-between text-sm">
            <span className="font-medium">{b.label}</span>
            <span className="tabular-nums text-ink-2">{b.n} of {b.of}</span>
          </div>
          <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary" style={{ width: `${b.of ? (b.n / b.of) * 100 : 0}%` }} />
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">{b.hint}</p>
        </div>
      ))}
      {chatgptUnavailable && (
        <p className="flex gap-2 rounded-lg bg-muted p-2.5 text-xs text-ink-2">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          ChatGPT check unavailable{chatgptError ? ` (${chatgptError})` : ""}. Real-AI rate uses the {s.real_ai_answers} Google AI Mode answers received.
        </p>
      )}
      {s.real_ai_brand_only > 0 && (
        <p className="text-xs text-ink-2">
          Your brand (but not this product) appeared in {s.real_ai_brand_only} more answer{s.real_ai_brand_only > 1 ? "s" : ""}; brand-only mentions don&apos;t count toward the score.
        </p>
      )}
    </div>
  );
}

function ReasonCard({ reason, rows, n, auditId }: { reason: Reason; rows: Record<string, EvidenceRow>; n: number; auditId: string }) {
  const tag = TAG[reason.fixable_by];
  return (
    <div className="flex flex-col rounded-xl border border-border glass-card p-4">
      <span className={cn("self-start rounded-full px-2 py-0.5 text-xs font-medium", tag.cls)}>{tag.label}</span>
      <p className="mt-2 font-medium leading-snug">{reason.reason}</p>
      <p className="mt-1 text-xs text-ink-2">Affects {reason.agents_affected.length} of {n} buyers</p>
      <ul className="mt-3 space-y-1.5 text-xs">
        {reason.evidence.map((e, i) => (
          <li key={i} className="rounded-md bg-muted px-2 py-1.5">
            <span className="font-medium">{e.label}:</span> <T field={rows[e.source]?.trail[0]}>{e.value}</T>
          </li>
        ))}
      </ul>
      {reason.fixable_by === "listing" && (
        <a href={`/audits/${auditId}/fix`} className="mt-3 text-xs font-medium text-primary hover:underline">See the fix for this →</a>
      )}
    </div>
  );
}

function Row(p: { title: string; asin: string; image?: string | null; price?: number | null; rating?: number | null; reviews?: number | null;
                  images: number; aplus: boolean; ac: boolean; picked: number; highlight?: boolean }) {
  return (
    <tr className={cn("border-t border-border", p.highlight && "bg-accent/40")}>
      <td className="p-3">
        <div className="flex items-center gap-2">
          <span className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded bg-white">
            {p.image && <img src={p.image} alt="" className="max-h-full max-w-full object-contain" />}
          </span>
          <T field={`product:${p.asin}`} className="line-clamp-2 text-left">{p.title}</T>
        </div>
      </td>
      <td className="p-3 tabular-nums"><T field={`product:${p.asin}`}>{inr(p.price)}</T></td>
      <td className="p-3 tabular-nums">{p.rating ?? "—"}</td>
      <td className="p-3 tabular-nums">{p.reviews?.toLocaleString("en-IN") ?? "—"}</td>
      <td className="p-3 tabular-nums">{p.images}</td>
      <td className="p-3">{p.aplus ? "Yes" : "No"}</td>
      <td className="p-3">{p.ac ? "Yes" : "No"}</td>
      <td className="p-3 tabular-nums">{p.picked}</td>
    </tr>
  );
}

function ProductCardFooter({ seller }: { seller: NonNullable<AuditResults["snapshot"]> }) {
  return <div className="mt-8"><p className="mb-2 text-sm text-ink-2">Audited listing</p><ProductCard snapshot={seller} compact /></div>;
}
