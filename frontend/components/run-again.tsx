"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { AuditOut } from "@/lib/types";

/** Re-runs a failed audit for the same product. The backend reuses the failed audit's personas, so searches
 *  already made come from the 24 h Scrapingdog cache and cost no new credits. */
export function RunAgain({ auditId, className = "" }: { auditId: string; className?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  async function go() {
    setBusy(true);
    try {
      const a = await api<AuditOut>(`/audits/${auditId}/rerun`, { method: "POST" });
      router.push(`/audits/${a.id}`);
    } catch (e) {
      toast.error((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Button onClick={go} disabled={busy} className={`h-8 px-3 ${className}`}
            title="Same product and buyers; calls already made come from the cache (no new credits)">
      <RotateCcw className="size-4" /> {busy ? "Starting…" : "Run again"}
    </Button>
  );
}
