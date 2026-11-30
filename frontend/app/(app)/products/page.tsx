"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowDownRight, ArrowUpRight, BellRing, Boxes, History, Minus, Play, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, PageHeader } from "@/components/empty-state";
import { ProductCard } from "@/components/product-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { scoreTone } from "@/lib/score";
import type { AuditOut, ProductSummary, TrackedProductOut } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function ProductsPage() {
  const router = useRouter();
  const [items, setItems] = useState<TrackedProductOut[] | null>(null);
  const [summary, setSummary] = useState<Record<string, ProductSummary>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    api<TrackedProductOut[]>("/products").then(setItems).catch((e) => setError(e.message));
    api<ProductSummary[]>("/products-summary")
      .then((xs) => setSummary(Object.fromEntries(xs.map((x) => [x.tracked_product_id, x]))))
      .catch(() => undefined); // the cards still render without scores
  }, []);
  useEffect(load, [load]);

  async function runAudit(id: string) {
    setBusy(id);
    try {
      const a = await api<AuditOut>("/audits", { method: "POST", body: JSON.stringify({ tracked_product_id: id }) });
      router.push(`/audits/${a.id}`);
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(null);
    }
  }

  async function remove(id: string) {
    try {
      await api(`/products/${id}`, { method: "DELETE" });
      setItems((xs) => xs?.filter((x) => x.id !== id) ?? null);
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const addButton = (
    <Button render={<Link href="/products/new" />} className="h-9 px-3"><Plus className="size-4" /> Add product</Button>
  );

  return (
    <>
      <PageHeader title="Products" subtitle="Amazon.in products you track with Cherry." action={items?.length ? addButton : undefined} />
      {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">Could not load products: {error}</p>}
      {!items && !error && <div className="space-y-3"><Skeleton className="h-36 w-full" /><Skeleton className="h-36 w-full" /></div>}
      {items && items.length === 0 && (
        <EmptyState icon={Boxes} title="No products yet"
                    body="Paste an Amazon.in product link to see whether AI shopping agents would pick it."
                    action={addButton} />
      )}
      {items && items.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          {items.map((p) => (
            <ProductCard key={p.id} snapshot={p.snapshot} checks={p.checks} footer={
              <div className="space-y-3">
              <ScoreLine s={summary[p.id]} />
              <div className="flex flex-wrap gap-2">
                <Button className="h-9 px-3" disabled={busy === p.id} onClick={() => runAudit(p.id)}>
                  <Play className="size-4" /> {busy === p.id ? "Starting…" : "Run audit"}
                </Button>
                <Button variant="ghost" className="h-9 px-3 text-ink-2" onClick={() => remove(p.id)}>
                  <Trash2 className="size-4" /> Remove
                </Button>
                <Button variant="ghost" className="h-9 px-3 text-ink-2" render={<Link href={`/products/${p.id}/history`} />}>
                  <History className="size-4" /> History &amp; watchdog
                </Button>
              </div>
              </div>
            } />
          ))}
        </div>
      )}
    </>
  );
}

function ScoreLine({ s }: { s?: ProductSummary }) {
  if (!s) return null;
  const tone = scoreTone(s.latest_score);
  const delta = s.latest_score !== null && s.previous_score !== null ? s.latest_score - s.previous_score : null;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
      <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium", tone.bg, tone.text)}>
        Cherry Score {s.latest_score !== null ? Math.round(s.latest_score) : "—"}
        {delta !== null && (delta > 0 ? <ArrowUpRight className="size-3.5" /> : delta < 0 ? <ArrowDownRight className="size-3.5" /> : <Minus className="size-3.5" />)}
        {delta !== null && delta !== 0 && <span className="text-xs">{delta > 0 ? "+" : ""}{Math.round(delta)}</span>}
      </span>
      <span className="text-xs text-ink-2">{s.last_checked ? `Last checked ${new Date(s.last_checked).toLocaleString("en-IN")}` : "Never audited"}
        {s.last_audit_status === "running" ? " · audit running" : s.last_audit_status === "failed" ? " · last run failed" : ""}</span>
      <span className={cn("inline-flex items-center gap-1 text-xs", s.watch_enabled ? "text-success" : "text-muted-foreground")}>
        <BellRing className="size-3.5" /> Watchdog {s.watch_enabled ? "on" : "off"}
      </span>
    </div>
  );
}
