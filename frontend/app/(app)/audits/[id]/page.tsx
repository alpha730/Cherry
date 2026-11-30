"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import { AuditTabs } from "@/components/audit-tabs";
import { Button } from "@/components/ui/button";
import { Coins, Loader2, WifiOff } from "lucide-react";
import { AgentCard } from "@/components/agent-card";
import { ProductCard } from "@/components/product-card";
import { RunAgain } from "@/components/run-again";
import { LlmQuota } from "@/components/llm-quota";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuditStream } from "@/lib/use-audit-stream";

export default function LiveAuditPage() {
  const { id } = useParams<{ id: string }>();
  const s = useAuditStream(id);
  const router = useRouter();
  const sawLive = useRef(false);
  useEffect(() => {
    if (s.status === "running") sawLive.current = true;
    // results open automatically when an audit watched live finishes
    if (s.status === "done" && sawLive.current) {
      const t = setTimeout(() => router.push(`/audits/${id}/results`), 2500);
      return () => clearTimeout(t);
    }
  }, [s.status, id, router]);
  const total = s.order.length;
  const finished = s.order.filter((k) => s.agents[k].result || s.agents[k].error).length;
  const failed = s.order.filter((k) => s.agents[k].error).length;
  const agentsDone = s.order.filter((k) => s.agents[k].result).length;

  return (
    <div className="space-y-6">
      <AuditTabs id={id} ready={s.status === "done" || (s.status === "failed" && agentsDone > 0)} />
      {s.status === "done" && (
        <div className="flex items-center justify-between rounded-xl border border-success/30 bg-success-bg px-4 py-3 text-sm text-success">
          <span>Audit complete. Opening your results…</span>
          <Button render={<Link href={`/audits/${id}/results`} />} className="h-8 px-3">See results</Button>
        </div>
      )}
      <div className="flex flex-wrap items-start gap-4">
        <div className="min-w-0 flex-1">
          {s.snapshot ? <ProductCard snapshot={s.snapshot} compact /> : <Skeleton className="h-24 w-full" />}
        </div>
        <div className="flex w-full flex-col gap-3 rounded-xl border border-border glass-card p-4 sm:w-72">
          <div className="flex items-center justify-between text-sm">
            <span className="font-medium">
              {s.status === "done" ? "Audit complete" : s.status === "failed" ? "Audit failed" : "Agents shopping…"}
            </span>
            <span className="text-ink-2">{finished} / {total || 8}</span>
          </div>
          <Progress value={total ? (finished / total) * 100 : 0} />
          <div className="flex items-center justify-between text-sm">
            <span className="inline-flex items-center gap-1.5 text-ink-2"><Coins className="size-4" /> Scrapingdog credits</span>
            <span className="font-heading font-semibold tabular-nums">{s.credits}</span>
          </div>
          {s.durationS !== null && <p className="text-xs text-muted-foreground">Finished in {s.durationS}s{failed ? ` · ${failed} agent(s) failed` : ""}</p>}
          <LlmQuota />
          {s.connection === "reconnecting" && (
            <p className="inline-flex items-center gap-1.5 text-xs text-warning"><WifiOff className="size-3.5" /> Connection lost — reconnecting…</p>
          )}
        </div>
      </div>

      {s.connection === "reconnecting" && !s.snapshot && (
        <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">
          Can&apos;t reach the Cherry server. Retrying automatically…
        </p>
      )}

      {s.status === "failed" && s.error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">
          <span className="min-w-0 flex-1">{s.error}{agentsDone > 0 ? ` Partial results from ${agentsDone} of ${total} agents are on the Results tab.` : ""}</span>
          <RunAgain auditId={id} />
        </div>
      )}

      {s.auditSteps.length > 0 && (
        <ul className="space-y-1 text-sm text-ink-2">
          {s.auditSteps.map((m, i) => <li key={i}>• {m}</li>)}
        </ul>
      )}

      {total === 0 && s.status !== "failed" && (
        <div className="flex items-center gap-2 text-sm text-ink-2">
          <Loader2 className="size-4 animate-spin" /> Fetching the live listing and creating 8 buyer personas…
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {s.order.map((k) => <AgentCard key={k} view={s.agents[k]} sellerAsin={s.snapshot?.asin} />)}
      </div>
    </div>
  );
}
