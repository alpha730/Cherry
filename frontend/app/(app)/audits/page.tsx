"use client";

/* eslint-disable @next/next/no-img-element */
import Link from "next/link";
import { useEffect, useState } from "react";
import { ScanSearch } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { AuditOut } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<string, string> = {
  running: "bg-warning-bg text-warning",
  done: "bg-success-bg text-success",
  failed: "bg-accent text-accent-foreground",
};

export default function AuditsPage() {
  const [items, setItems] = useState<AuditOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<AuditOut[]>("/audits").then(setItems).catch((e) => setError(e.message));
  }, []);

  return (
    <>
      <PageHeader title="Audits" subtitle="Every audit you have run, newest first." />
      {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">Could not load audits: {error}</p>}
      {!items && !error && <Skeleton className="h-40 w-full" />}
      {items && items.length === 0 && (
        <EmptyState icon={ScanSearch} title="No audits yet"
                    body="Run an audit on a tracked product to watch 8 buyer agents shop for it live." />
      )}
      {items && items.length > 0 && (
        <div className="divide-y divide-border overflow-hidden rounded-xl border border-border glass-card">
          {items.map((a) => (
            <Link key={a.id} href={`/audits/${a.id}`} className="flex items-center gap-4 px-4 py-3 hover:bg-muted/60">
              <div className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-md border border-border bg-white">
                {a.main_image && <img src={a.main_image} alt="" className="max-h-full max-w-full object-contain" />}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{a.title ?? a.asin ?? "Product"}</p>
                <p className="text-xs text-muted-foreground">
                  {new Date(a.created_at).toLocaleString("en-IN")} · {a.credits_used} credits
                  {a.error ? ` · ${a.error}` : ""}
                </p>
              </div>
              <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-medium capitalize", STATUS[a.status])}>{a.status}</span>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
