"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, ClipboardCopy, Loader2, Sparkles, X } from "lucide-react";
import { toast } from "sonner";
import { AuditTabs } from "@/components/audit-tabs";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, accessToken, api, backendUrl } from "@/lib/api";
import type { FixChange, FixResult, ScoreRates, SplitRates } from "@/lib/types";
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
      {state === "none" && <p className="rounded-xl border border-dashed border-input bg-card p-8 text-center text-sm text-ink-2">No fix yet. Generate one to see the rewrite and its measured effect.</p>}
      {state === "running" && (
        <div className="rounded-xl border border-border bg-card p-5 text-sm">
          <p className="flex items-center gap-2 font-medium"><Loader2 className="size-4 animate-spin" /> Writing → verifying → re-running buyers…</p>
          <ul className="mt-3 space-y-1 text-ink-2">{progress.map((m, i) => <li key={i}>• {m}</li>)}</ul>
          {progress.length === 0 && <button className="mt-2 text-xs text-primary underline" onClick={() => { listen(); }}>Show live progress</button>}
        </div>
      )}
      {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">{error}</p>}

      {fix && fix.fix && state === "ready" && (
        <div className="space-y-8">
          <Rates fix={fix} />

          <section>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-heading text-lg font-semibold">Proposed changes</h2>
              <Button variant="outline" className="h-9 px-3" onClick={copy}><ClipboardCopy className="size-4" /> Copy listing ({fix.accepted_changes.length} accepted)</Button>
            </div>
            <div className="space-y-3">
              {fix.changes.map((c) => {
                const on = fix.accepted_changes.includes(c.id);
                return (
                  <div key={c.id} id={`change-${c.id}`} className={cn("rounded-xl border bg-card p-4", on ? "border-success/40" : "border-border")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">{c.label}</span>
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

          {(fix.fix.removed_claims.length > 0 || fix.fix.questions_for_seller.length > 0) && (
            <section className="rounded-xl border border-warning/30 bg-warning-bg p-4">
              <h2 className="flex items-center gap-2 font-heading text-lg font-semibold text-warning"><AlertTriangle className="size-4" /> Needs your confirmation</h2>
              {fix.fix.removed_claims.length > 0 && (
                <>
                  <p className="mt-2 text-sm font-medium">Removed because we couldn&apos;t find them in your product data or USP:</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">{fix.fix.removed_claims.map((r, i) => <li key={i}>“{r.text}” <span className="text-ink-2">({r.location}: {r.why})</span></li>)}</ul>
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
                  <div key={a.key} className="rounded-xl border border-border bg-card p-4 text-sm">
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

function Rates({ fix }: { fix: FixResult }) {
  const b = fix.before as ScoreRates;
  const a = fix.after as ScoreRates | null;
  const c = fix.control as ScoreRates | null;
  const hb = fix.held_out_before as SplitRates | null;
  const ha = fix.held_out_after as SplitRates | null;
  const hc = fix.held_out_control as SplitRates | null;
  if (!a) return null;
  return (
    <section className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
      <div className="rounded-xl border border-primary/30 bg-card p-5">
        <p className="text-xs font-medium uppercase tracking-wide text-primary">Projected · held-out buyers (the headline)</p>
        {hb && ha && ha.n > 0 ? (
          <>
            <p className="mt-2 font-heading text-3xl font-bold">{ha.picked_n} of {ha.n} pick you <span className="text-base font-normal text-ink-2">(now {hb.picked_n} of {hb.n})</span></p>
            <p className="mt-1 text-sm text-ink-2">Shortlisted: {ha.shortlisted_n} of {ha.n} (now {hb.shortlisted_n} of {hb.n}).
              {hc && <> Same test with your current listing: {hc.picked_n} of {hc.n} pick you.</>}</p>
            <p className="mt-2 text-xs text-muted-foreground">Held-out buyers were not used to write the fix.</p>
          </>
        ) : <p className="mt-2 text-sm text-ink-2">No held-out buyer finished in this audit.</p>}
      </div>
      <div className="rounded-xl border border-border bg-card p-5">
        <p className="text-xs font-medium uppercase tracking-wide text-ink-2">All buyers</p>
        <table className="mt-2 w-full text-sm">
          <thead className="text-left text-xs text-muted-foreground"><tr><th className="py-1">Rate</th><th>Live now</th><th>Projected</th><th>Control*</th></tr></thead>
          <tbody>
            <tr><td className="py-1">Cherry Score</td><td>{Math.round(b.cherry_score)}</td><td className="font-semibold text-primary">{Math.round(a.cherry_score)}</td><td>{c ? Math.round(c.cherry_score) : "—"}</td></tr>
            <tr><td className="py-1">Shortlisted</td><td>{pct(b.shortlist)}</td><td className="font-semibold">{pct(a.shortlist)}</td><td>{c ? pct(c.shortlist) : "—"}</td></tr>
            <tr><td className="py-1">Picked</td><td>{pct(b.pick)}</td><td className="font-semibold">{pct(a.pick)}</td><td>{c ? pct(c.pick) : "—"}</td></tr>
            <tr className="text-ink-2"><td className="py-1">Discovered</td><td>{pct(b.discovery)}</td><td colSpan={2}>unchanged — updates after you publish</td></tr>
            <tr className="text-ink-2"><td className="py-1">Real-AI mentions</td><td>{pct(b.real_ai)}</td><td colSpan={2}>unchanged — updates after you publish</td></tr>
          </tbody>
        </table>
        <p className="mt-2 text-xs text-muted-foreground">Projected = real decisions by the same buyers between their own top 3 (exactly as fetched) and your fixed listing. *Control = the same test with your current listing, so the difference comes from the rewrite.</p>
      </div>
    </section>
  );
}
