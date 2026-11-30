"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, ClipboardCopy, Loader2, Sparkles, X } from "lucide-react";
import { toast } from "sonner";
import { AuditTabs } from "@/components/audit-tabs";
import { RuleChip } from "@/components/rule-chip";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, accessToken, api, backendUrl } from "@/lib/api";
import type { FixChange, FixResult, ScoreRates } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Words in `after` that are not in `before` get highlighted (simple, readable diff). */
function Diff({ before, after }: { before?: string | null; after: string }) {
  const old = new Set((before ?? "").toLowerCase().split(/\s+/));
  return (
    <>
      {after.split(/(\s+)/).map((w, i) =>
        /\s+/.test(w) || old.has(w.toLowerCase()) ? <span key={i}>{w}</span>
          : <mark key={i} className="rounded bg-success-bg px-0.5 text-success">{w}</mark>)}
    </>
  );
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

export default function FixPage() {
  const { id } = useParams<{ id: string }>();
  const [fix, setFix] = useState<FixResult | null>(null);
  const [state, setState] = useState<"loading" | "none" | "running" | "ready" | "failed">("loading");
  const [progress, setProgress] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const esRef = useRef<EventSource | null>(null);

  const load = useCallback(async () => {
    try {
      const f = await api<FixResult>(`/audits/${id}/fix`);
      setFix(f);
      setState(f.status === "done" ? "ready" : f.status === "failed" ? "failed" : "running");
      if (f.status === "failed") setError(f.error ?? "Fix failed");
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setState("none");
      else { setError((e as Error).message); setState("failed"); }
    }
  }, [id]);

  useEffect(() => {
    let live = true;
    api<FixResult>(`/audits/${id}/fix`)
      .then((f) => {
        if (!live) return;
        setFix(f);
        setState(f.status === "done" ? "ready" : f.status === "failed" ? "failed" : "running");
        if (f.status === "failed") setError(f.error ?? "Fix failed");
      })
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 404) setState("none");
        else { setError((e as Error).message); setState("failed"); }
      });
    return () => { live = false; esRef.current?.close(); };
  }, [id]);

  async function listen() {
    const url = new URL(backendUrl(`/audits/${id}/fix/stream`));
    url.searchParams.set("access_token", await accessToken());
    const es = new EventSource(url.toString());
    esRef.current = es;
    for (const name of ["fix_step", "fix_ready", "rerun_step", "rerun_done", "fix_failed"]) {
      es.addEventListener(name, (ev) => {
        const d = JSON.parse((ev as MessageEvent).data);
        setProgress((p) => [...p, String(d.message ?? name)]);
        if (name === "rerun_done" || name === "fix_failed") { es.close(); load(); }
      });
    }
  }

  async function generate() {
    setProgress([]);
    setError(null);
    try {
      await api(`/audits/${id}/fix`, { method: "POST" });
      setState("running");
      listen();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  async function toggle(c: FixChange) {
    if (!fix) return;
    const set = new Set(fix.accepted_changes);
    if (set.has(c.id)) set.delete(c.id); else set.add(c.id);
    try {
      setFix(await api<FixResult>(`/audits/${id}/fix/accept`, { method: "POST", body: JSON.stringify({ accepted: [...set] }) }));
    } catch (e) { toast.error((e as Error).message); }
  }

  async function answer(qid: string, value: "yes" | "no") {
    try {
      setFix(await api<FixResult>(`/audits/${id}/fix/answers`, { method: "POST", body: JSON.stringify({ answers: { [qid]: value } }) }));
    } catch (e) { toast.error((e as Error).message); }
  }

  async function copy() {
    if (!fix) return;
    await navigator.clipboard.writeText(fix.accepted_text);
    toast.success("Accepted listing copied. Paste it into Seller Central.");
  }

  return (
    <>
      <AuditTabs id={id} />
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-heading text-2xl font-semibold">Fix your listing</h1>
          <p className="mt-1 text-sm text-ink-2">A rewrite built only from your product data and USP, checked claim by claim, then tested on the same buyers.</p>
        </div>
        {(state === "none" || state === "ready" || state === "failed") && (
          <Button className="h-9 px-3" onClick={generate}><Sparkles className="size-4" /> {state === "none" ? "Generate fix" : "Generate again"}</Button>
        )}
      </div>

      {state === "loading" && <Skeleton className="h-64 w-full" />}
      {state === "none" && <p className="rounded-xl border border-dashed border-input glass-card p-8 text-center text-sm text-ink-2">No fix yet. Generate one to see the rewrite and its measured effect.</p>}
      {state === "running" && (
        <div className="rounded-xl border border-border glass-card p-5 text-sm">
          <p className="flex items-center gap-2 font-medium"><Loader2 className="size-4 animate-spin" /> Writing → verifying → re-running buyers…</p>
          <ul className="mt-3 space-y-1 text-ink-2">{progress.map((m, i) => <li key={i}>• {m}</li>)}</ul>
          {progress.length === 0 && <button className="mt-2 text-xs text-primary underline" onClick={() => { listen(); }}>Show live progress</button>}
        </div>
      )}
      {error && <FixError message={error} details={state === "failed" ? fix?.error_details ?? [] : []} />}

      {fix && fix.fix && state === "ready" && (
        <div className="space-y-8">
          <Headline fix={fix} />
          <MissedSearches fix={fix} />

          <section>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-heading text-lg font-semibold">Proposed changes</h2>
                <GuidelineNote fix={fix} />
                {fix.fix.bullets.length === 0 && (
                  <p className="text-sm text-ink-2">No new bullet could be verified against your product data, so your current bullets stay as they are. Answer the questions below to unlock more.</p>
                )}
              </div>
              <Button variant="outline" className="h-9 px-3" onClick={copy}><ClipboardCopy className="size-4" /> Copy listing ({fix.accepted_changes.length} accepted)</Button>
            </div>
            <div className="space-y-3">
              {fix.changes.map((c) => {
                const on = fix.accepted_changes.includes(c.id);
                return (
                  <div key={c.id} id={`change-${c.id}`} className={cn("rounded-xl border glass-card p-4", on ? "border-success/40" : "border-border")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex flex-wrap items-center gap-2 text-sm font-medium">{c.label}<RuleChip change={c} rules={fix.guidelines?.rules ?? []} /></span>
                      <button onClick={() => toggle(c)}
                              className={cn("inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-medium",
                                on ? "bg-success-bg text-success" : "bg-muted text-ink-2 hover:text-foreground")}>
                        {on ? <><Check className="size-3.5" /> Accepted</> : <><X className="size-3.5" /> Not accepted</>}
                      </button>
                    </div>
                    <div className="mt-3 grid gap-3 md:grid-cols-2">
                      <div className="rounded-lg bg-muted p-3 text-sm text-ink-2"><p className="mb-1 text-xs uppercase tracking-wide text-muted-foreground">Now</p>{c.before ?? <i>not on your listing</i>}</div>
                      <div className="rounded-lg border border-border p-3 text-sm"><p className="mb-1 text-xs uppercase tracking-wide text-muted-foreground">Proposed</p><Diff before={c.before} after={c.after} /></div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {(fix.yes_no.length > 0 || fix.fix.questions_for_seller.length > 0) && (
            <section className="rounded-xl border border-warning/30 bg-warning-bg p-4">
              <h2 className="flex items-center gap-2 font-heading text-lg font-semibold text-warning"><AlertTriangle className="size-4" /> Needs your confirmation</h2>
              {fix.yes_no.length > 0 && (
                <>
                  <p className="mt-2 text-sm font-medium">We left these out because your product data and USP don&apos;t state them. Are they true?</p>
                  <ul className="mt-2 space-y-2">
                    {fix.yes_no.map((q) => (
                      <li key={q.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-card px-3 py-2 text-sm">
                        <span>“{q.claim}”</span>
                        <span className="flex gap-1">
                          {(["yes", "no"] as const).map((v) => (
                            <button key={v} onClick={() => answer(q.id, v)}
                                    className={cn("rounded-full px-3 py-0.5 text-xs font-medium capitalize",
                                      q.answer === v ? (v === "yes" ? "bg-success text-white" : "bg-ink-2 text-white") : "bg-muted text-ink-2 hover:text-foreground")}>
                              {v}
                            </button>
                          ))}
                        </span>
                      </li>
                    ))}
                  </ul>
                  {fix.seller_facts.length > 0 && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
                      <span className="text-ink-2">{fix.seller_facts.length} fact{fix.seller_facts.length > 1 ? "s" : ""} confirmed by you will be used like your USP.</span>
                      <Button className="h-8 px-3" onClick={generate}><Sparkles className="size-4" /> Regenerate with your answers</Button>
                    </div>
                  )}
                </>
              )}
              {fix.fix.questions_for_seller.length > 0 && (
                <>
                  <p className="mt-3 text-sm font-medium">Questions for you:</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">{fix.fix.questions_for_seller.map((q, i) => <li key={i}>{q}</li>)}</ul>
                </>
              )}
            </section>
          )}

          {fix.fix.advice.length > 0 && (
            <section>
              <h2 className="mb-3 font-heading text-lg font-semibold">Beyond the listing</h2>
              <div className="grid gap-3 md:grid-cols-2">
                {fix.fix.advice.map((a) => (
                  <div key={a.key} className="rounded-xl border border-border glass-card p-4 text-sm">
                    <span className={cn("rounded-full px-2 py-0.5 text-xs", a.fixable_by === "ads" ? "bg-muted text-ink-2" : "bg-warning-bg text-warning")}>
                      {a.fixable_by === "ads" ? "Ads" : "Business"}
                    </span>
                    <p className="mt-2 font-medium">{a.title}</p>
                    <p className="mt-1 text-ink-2">{a.body}</p>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </>
  );
}

function Votes({ fix, mode, held }: { fix: FixResult; mode: "fixed" | "control"; held?: boolean }) {
  const ds = fix.decisions.filter((d) => d.mode === mode && (held === undefined || (d.split === "held_out") === held));
  return (
    <span className="ml-1 inline-flex gap-1 align-middle">
      {ds.map((d) => {
        const agreed = d.stopped_early ? `${d.votes.length} of ${d.votes.length} agreed, so vote ${d.votes.length + 1} was not needed. ` : "";
        const tip = `${d.persona_id}: ${d.picked_seller ? "picks you" : "picks a competitor"} — ${agreed}votes: ${d.votes.map((v) => v ?? "error").join(", ")}; shortlisted you in ${d.shortlist_votes} of ${d.votes.length}`;
        return <span key={d.persona_id} title={tip} className={cn("size-2.5 rounded-full", d.error ? "bg-warning" : d.picked_seller ? "bg-success" : "bg-input")} />;
      })}
    </span>
  );
}

function Headline({ fix }: { fix: FixResult }) {
  const h = fix.headline;
  const b = fix.before as ScoreRates;
  const a = fix.after as ScoreRates | null;
  const c = fix.control as ScoreRates | null;
  if (!h || !a || !c) return null;
  const tone = h.verdict === "fix_better" ? "text-success" : h.verdict === "fix_worse" ? "text-primary" : "text-ink-2";
  return (
    <section className="space-y-4">
      <div className="rounded-xl border border-primary/30 glass-card p-5">
        <p className="text-xs font-medium uppercase tracking-wide text-primary">Same buyers, same test · fixed listing vs your current listing</p>
        {h.held_out_n > 0 && (
          <p className="mt-2 font-heading text-2xl font-bold">
            Held-out buyers: {h.held_out_fixed_picks} of {h.held_out_n} pick the fix <span className="text-base font-normal text-ink-2">vs {h.held_out_control_picks} of {h.held_out_n} with your current listing</span>
          </p>
        )}
        <p className="mt-1 text-sm">
          All buyers: <b>{h.all_fixed_picks} of {h.all_n}</b> pick the fix<Votes fix={fix} mode="fixed" /> vs <b>{h.all_control_picks} of {h.all_n}</b> now<Votes fix={fix} mode="control" />;
          shortlisted {h.all_fixed_shortlists} vs {h.all_control_shortlists}.
          <span className={cn("ml-2 font-medium", tone)}>
            {h.verdict === "fix_better" ? "The rewrite helps." : h.verdict === "fix_worse" ? "The rewrite does worse than your current listing — don't publish it as is." : "No measurable difference from the rewrite."}
          </span>
        </p>
        <p className="mt-2 text-xs text-muted-foreground">Each buyer decided {h.votes_per_buyer} times between its own top 3 (exactly as fetched) and the listing; ≥2 of {h.votes_per_buyer} votes count. When the first 2 votes agree on the pick and the shortlist, the third is not asked (shown as &ldquo;2 of 2 agreed&rdquo;). Hover the dots for each buyer&apos;s votes. Held-out buyers were not used to write the fix.</p>
      </div>
      <div className="rounded-xl border border-border glass-card p-4 text-sm">
        <p className="text-xs font-medium uppercase tracking-wide text-ink-2">Live → projected (mostly from being seen)</p>
        <p className="mt-1 text-ink-2">
          Cherry Score {Math.round(b.cherry_score)} → {Math.round(a.cherry_score)} with the fix ({Math.round(c.cherry_score)} for your current listing in the same test).
          Most of this jump comes from buyers seeing your product at all; the rewrite&apos;s own effect is the comparison above.
          Discovery ({pct(b.discovery)}) and Real-AI mentions ({pct(b.real_ai)}) are unchanged — they update after you publish.
        </p>
      </div>
    </section>
  );
}

function MissedSearches({ fix }: { fix: FixResult }) {
  if (!fix.missed_searches) return null;
  return (
    <section className="rounded-xl border border-border glass-card p-4">
      <h2 className="font-heading text-lg font-semibold">Searches that missed you</h2>
      <p className="text-sm text-ink-2">
        Now matches <b>{fix.missed_matched_after} of {fix.missed_searches}</b> missed searches (before: {fix.missed_matched_before}).
        <span className="ml-1 text-xs text-muted-foreground">Word match in the title and search terms — not a ranking guarantee.</span>
      </p>
      <ul className="mt-3 space-y-2 text-sm">
        {fix.search_match.map((m) => (
          <li key={m.persona_id} className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className={cn("rounded-full px-2 py-0.5 text-xs", m.matches_after ? "bg-success-bg text-success" : "bg-muted text-ink-2")}>
              {m.matches_after ? "matches" : "partial"}
            </span>
            <span className="text-ink-2">“{m.query}”</span>
            <span className="flex flex-wrap gap-1">
              {m.key_terms.map((t) => (
                <span key={t} className={cn("rounded px-1.5 py-0.5 text-xs",
                  m.matched_after.includes(t) ? "bg-success-bg text-success" : "bg-accent text-accent-foreground line-through")}>{t}</span>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A failure in plain words; model names + status behind a "Details" toggle. Raw errors stay in the server logs. */
function FixError({ message, details }: { message: string; details: { model: string; status: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>{message}</span>
        {details.length > 0 && (
          <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
                  className="text-xs font-medium underline underline-offset-2">{open ? "Hide details" : "Details"}</button>
        )}
      </div>
      {open && (
        <ul className="mt-2 space-y-0.5 text-xs text-ink-2">
          {details.map((d) => <li key={d.model}><span className="font-mono">{d.model}</span>: {d.status}</li>)}
        </ul>
      )}
    </div>
  );
}

/** Which Amazon rules the rewrite used, what code changed to obey them, or that none were loaded. */
function GuidelineNote({ fix }: { fix: FixResult }) {
  const g = fix.guidelines;
  if (!g) return null;
  if (g.status === "not_loaded") {
    return <p className="mt-1 text-xs text-muted-foreground">{g.note ?? "Amazon guidelines not loaded."}</p>;
  }
  return (
    <div className="mt-1 text-xs text-ink-2">
      Checked against {g.rules.length} official Amazon rule section{g.rules.length === 1 ? "" : "s"}
      {g.parsed_rules.length > 0 && <> ({g.parsed_rules.map((r) => r.key.replaceAll("_", " ")).join(", ")})</>}.
      {g.rule_fixes.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {g.rule_fixes.map((f, i) => <li key={i}>{f.field.replace("bullet:", "Bullet ")}: {f.action} <span className="font-mono text-[10px] text-muted-foreground">({f.rule_id})</span></li>)}
        </ul>
      )}
    </div>
  );
}
