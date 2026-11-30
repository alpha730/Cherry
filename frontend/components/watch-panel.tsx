"use client";

import { useEffect, useState } from "react";
import { BellRing, Loader2, Play } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { WatchOut } from "@/lib/types";

/** Watchdog settings for one tracked product: on/off, cadence, alert email, credit cap, "Run now". */
export function WatchPanel({ productId, onRan }: { productId: string; onRan?: () => void }) {
  const [w, setW] = useState<WatchOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    let live = true;
    api<WatchOut>(`/products/${productId}/watch`).then((x) => live && setW(x)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [productId]);

  async function save(patch: Partial<WatchOut>) {
    if (!w) return;
    const next = { ...w, ...patch };
    setSaving(true);
    try {
      setW(await api<WatchOut>(`/products/${productId}/watch`, { method: "POST", body: JSON.stringify({
        enabled: next.enabled, cadence: next.cadence, alert_email: next.alert_email || null, daily_credit_cap: next.daily_credit_cap,
      }) }));
    } catch (e) { toast.error((e as Error).message); } finally { setSaving(false); }
  }

  async function runNow() {
    setRunning(true);
    try {
      const r = await api<{ status: string; cherry_score?: number; credits?: number; reason?: string; error?: string }>(
        `/products/${productId}/watch/run-now`, { method: "POST" });
      if (r.status === "done") toast.success(`Watchdog check done: Cherry Score ${r.cherry_score}, ${r.credits} credits`);
      else toast.error(r.reason ?? r.error ?? `Watchdog ${r.status}`);
      onRan?.();
      setW(await api<WatchOut>(`/products/${productId}/watch`));
    } catch (e) { toast.error((e as Error).message); } finally { setRunning(false); }
  }

  if (error) return <p className="text-sm text-destructive">Watchdog settings unavailable: {error}</p>;
  if (!w) return <p className="text-sm text-muted-foreground">Loading watchdog…</p>;

  return (
    <div className="space-y-3 rounded-lg border border-border bg-background p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" checked={w.enabled} disabled={saving} onChange={(e) => save({ enabled: e.target.checked })} className="size-4 accent-[var(--primary)]" />
          <BellRing className="size-4" /> Watchdog {w.enabled ? "on" : "off"}
        </label>
        <Button variant="outline" className="h-8 px-3" disabled={running} onClick={runNow}>
          {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />} Run now
        </Button>
      </div>
      <div className="grid gap-2 sm:grid-cols-3">
        <label className="space-y-1">
          <span className="text-xs text-ink-2">Cadence</span>
          <select value={w.cadence} disabled={saving} onChange={(e) => save({ cadence: e.target.value as WatchOut["cadence"] })}
                  className="h-9 w-full rounded-lg border border-input bg-background px-2">
            <option value="daily">Daily check</option>
            <option value="weekly">Weekly full audit</option>
            <option value="both">Both</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="text-xs text-ink-2">Alert email</span>
          <Input type="email" defaultValue={w.alert_email ?? ""} className="h-9" placeholder="you@shop.in"
                 onBlur={(e) => e.target.value !== (w.alert_email ?? "") && save({ alert_email: e.target.value })} />
        </label>
        <label className="space-y-1">
          <span className="text-xs text-ink-2">Daily credit cap</span>
          <Input type="number" min={1} defaultValue={w.daily_credit_cap} className="h-9"
                 onBlur={(e) => Number(e.target.value) !== w.daily_credit_cap && save({ daily_credit_cap: Number(e.target.value) })} />
        </label>
      </div>
      {w.last_status && <p className="text-xs text-ink-2">Last run: {w.last_status}{w.last_run_at ? ` (${new Date(w.last_run_at).toLocaleString("en-IN")})` : ""}</p>}
    </div>
  );
}
