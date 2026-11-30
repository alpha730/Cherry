"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { History } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EmptyState, PageHeader } from "@/components/empty-state";
import { WatchPanel } from "@/components/watch-panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { HistoryOut, TrackedProductOut } from "@/lib/types";

const KIND: Record<string, string> = { manual: "Audit", watchdog_daily: "Daily check", watchdog_weekly: "Weekly audit" };
const fmt = (d: string) => new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function HistoryPage() {
  const { id } = useParams<{ id: string }>();
  const [h, setH] = useState<HistoryOut | null>(null);
  const [p, setP] = useState<TrackedProductOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(() => {
    api<HistoryOut>(`/products/${id}/history`).then(setH).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    let live = true;
    api<HistoryOut>(`/products/${id}/history`).then((x) => live && setH(x)).catch((e) => live && setError(e.message));
    api<TrackedProductOut>(`/products/${id}`).then((x) => live && setP(x)).catch(() => undefined);
    return () => { live = false; };
  }, [id]);

  const data = (h?.points ?? []).map((x) => ({
    t: fmt(x.created_at), kind: KIND[x.kind] ?? x.kind, score: x.cherry_score,
    D: Math.round(x.discovery * 100), S: Math.round(x.shortlist * 100), P: Math.round(x.pick * 100), R: Math.round(x.real_ai * 100),
  }));

  return (
    <>
      <PageHeader title="Score history" subtitle={p?.snapshot.title ?? "Cherry Score and the four rates over time"} />
      <div className="mb-6"><WatchPanel productId={id} onRan={reload} /></div>
      {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">Could not load history: {error}</p>}
      {!h && !error && <Skeleton className="h-80 w-full" />}
      {h && h.points.length === 0 && (
        <EmptyState icon={History} title="No scored audits yet" body="Run an audit (or the watchdog) on this product to start its history."
                    action={<Link href="/products" className="text-sm font-medium text-primary hover:underline">Back to products</Link>} />
      )}
      {h && h.points.length > 0 && (
        <div className="space-y-6">
          <section className="rounded-xl border border-border glass-card p-4">
            <h2 className="mb-2 font-heading font-semibold">Cherry Score</h2>
            <div className="h-64 w-full">
              <ResponsiveContainer>
                <LineChart data={data} margin={{ left: -20, right: 8, top: 8 }}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                  <XAxis dataKey="t" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip formatter={(v) => [v, "Cherry Score"]} labelFormatter={(l, items) => `${l} · ${items?.[0]?.payload?.kind ?? ""}`} />
                  {(h.fixes ?? []).map((f) => (
                    <ReferenceLine key={f.audit_id + f.created_at} x={fmt(f.created_at)} stroke="var(--success)" strokeDasharray="4 4"
                                   label={{ value: `fix accepted (${f.accepted})`, fontSize: 10, fill: "var(--success)" }} />
                  ))}
                  <Line type="monotone" dataKey="score" stroke="var(--primary)" strokeWidth={2.5} dot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>
          <section className="rounded-xl border border-border glass-card p-4">
            <h2 className="mb-2 font-heading font-semibold">The four rates (%)</h2>
            <div className="h-64 w-full">
              <ResponsiveContainer>
                <LineChart data={data} margin={{ left: -20, right: 8, top: 8 }}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                  <XAxis dataKey="t" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Line dataKey="D" name="Discovered" stroke="var(--chart-2)" dot />
                  <Line dataKey="S" name="Shortlisted" stroke="var(--chart-3)" dot />
                  <Line dataKey="P" name="Picked" stroke="var(--chart-1)" dot />
                  <Line dataKey="R" name="Real-AI mentions" stroke="var(--chart-4)" dot />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>
          <section className="overflow-x-auto rounded-xl border border-border glass-data">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="bg-muted text-left text-xs text-ink-2"><tr><th className="p-2">When</th><th>Run</th><th>Score</th><th>D</th><th>S</th><th>P</th><th>R</th><th>Credits</th></tr></thead>
              <tbody>
                {[...(h.points ?? [])].reverse().map((x) => (
                  <tr key={x.audit_id} className="border-t border-border">
                    <td className="p-2">{fmt(x.created_at)}</td><td>{KIND[x.kind] ?? x.kind}</td>
                    <td className="font-semibold"><Link href={x.kind === "watchdog_daily" ? `/audits/${x.audit_id}/real-ai` : `/audits/${x.audit_id}/results`} className="hover:underline">{x.cherry_score}</Link></td>
                    <td>{Math.round(x.discovery * 100)}%</td><td>{Math.round(x.shortlist * 100)}%</td><td>{Math.round(x.pick * 100)}%</td>
                    <td>{Math.round(x.real_ai * 100)}%</td><td>{x.credits_used}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="p-2 text-xs text-muted-foreground">Daily checks refresh the product and real-AI mentions; discovery, shortlist and pick come from the last full audit.</p>
          </section>
        </div>
      )}
    </>
  );
}
