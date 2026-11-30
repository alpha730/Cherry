"use client";

/* eslint-disable @next/next/no-img-element */
import Link from "next/link";
import { useEffect, useState } from "react";
import { History } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { scoreTone } from "@/lib/score";
import type { ProductSummary, TrackedProductOut } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function HistoryIndex() {
  const [items, setItems] = useState<TrackedProductOut[] | null>(null);
  const [sum, setSum] = useState<Record<string, ProductSummary>>({});
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<TrackedProductOut[]>("/products").then(setItems).catch((e) => setError(e.message));
    api<ProductSummary[]>("/products-summary").then((xs) => setSum(Object.fromEntries(xs.map((x) => [x.tracked_product_id, x])))).catch(() => undefined);
  }, []);
  return (
    <>
      <PageHeader title="History" subtitle="How each product's Cherry Score changes over time." />
      {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">Could not load products: {error}</p>}
      {!items && !error && <Skeleton className="h-40 w-full" />}
      {items && items.length === 0 && (
        <EmptyState icon={History} title="No history yet" body="Add a product and run an audit; every audit and watchdog check adds a point here."
                    action={<Link href="/products/new" className="text-sm font-medium text-primary hover:underline">Add a product</Link>} />
      )}
      {items && items.length > 0 && (
        <div className="divide-y divide-border overflow-hidden rounded-xl border border-border glass-card">
          {items.map((p) => {
            const s = sum[p.id];
            const tone = scoreTone(s?.latest_score);
            return (
              <Link key={p.id} href={`/products/${p.id}/history`} className="flex items-center gap-3 p-3 hover:bg-muted/60">
                <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded bg-white">
                  {p.snapshot.main_image && <img src={p.snapshot.main_image} alt="" className="max-h-full max-w-full object-contain" />}
                </span>
                <span className="min-w-0 flex-1 truncate text-sm" title={p.snapshot.title}>{p.snapshot.title}</span>
                <span className={cn("shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium", tone.bg, tone.text)}>
                  {s?.latest_score !== null && s?.latest_score !== undefined ? Math.round(s.latest_score) : "—"}
                </span>
              </Link>
            );
          })}
        </div>
      )}
    </>
  );
}
