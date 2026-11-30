"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ChevronDown, Play } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/empty-state";
import { ProductCard } from "@/components/product-card";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { linkError } from "@/lib/links";
import type { AuditOut, TrackedProductCreate, TrackedProductOut } from "@/lib/types";

const BUYERS = ["", "Students", "Young professionals", "Families", "Homemakers", "Senior citizens", "Small businesses"];

export default function NewProductPage() {
  const router = useRouter();
  const [link, setLink] = useState("");
  const [touched, setTouched] = useState(false);
  const [targetBuyer, setTargetBuyer] = useState("");
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [usp, setUsp] = useState("");
  const [competitors, setCompetitors] = useState(["", "", ""]);
  const [lang, setLang] = useState<"mixed" | "english" | "hinglish">("mixed");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<TrackedProductOut | null>(null);
  const [starting, setStarting] = useState(false);

  const clientError = linkError(link);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (clientError) return;
    setBusy(true);
    setError(null);
    const body: TrackedProductCreate = {
      link: link.trim(),
      target_buyer: targetBuyer || null,
      price_min: priceMin ? Number(priceMin) : null,
      price_max: priceMax ? Number(priceMax) : null,
      usp: usp.trim() || null,
      competitor_links: competitors.map((c) => c.trim()).filter(Boolean) as TrackedProductCreate["competitor_links"],
      query_language: lang,
    };
    try {
      setCreated(await api<TrackedProductOut>("/products", { method: "POST", body: JSON.stringify(body) }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runAudit() {
    if (!created) return;
    setStarting(true);
    try {
      const a = await api<AuditOut>("/audits", { method: "POST", body: JSON.stringify({ tracked_product_id: created.id }) });
      router.push(`/audits/${a.id}`);
    } catch (err) {
      toast.error((err as Error).message);
      setStarting(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Add a product" subtitle="Paste the Amazon.in link. Cherry fetches the live listing." />
      {!created && (
        <form onSubmit={submit} className="space-y-5 rounded-xl border border-border glass-card p-5">
          <div className="space-y-1.5">
            <Label htmlFor="link">Amazon.in product link</Label>
            <Input id="link" placeholder="https://www.amazon.in/…/dp/B0XXXXXXXX or https://amzn.in/d/…" value={link}
                   onChange={(e) => setLink(e.target.value)} onBlur={() => setTouched(true)} className="h-10"
                   aria-invalid={touched && !!clientError} />
            {touched && clientError && <p className="text-sm text-destructive">{clientError}</p>}
          </div>

          <Collapsible>
            <CollapsibleTrigger className="group flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-foreground">
              <ChevronDown className="size-4 transition-transform group-data-[panel-open]:rotate-180" /> Optional details (better personas)
            </CollapsibleTrigger>
            <CollapsibleContent className="mt-4 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="buyer">Target buyer</Label>
                  <select id="buyer" value={targetBuyer} onChange={(e) => setTargetBuyer(e.target.value)}
                          className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm">
                    {BUYERS.map((b) => <option key={b} value={b}>{b || "Any buyer"}</option>)}
                  </select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="lang">Query language</Label>
                  <select id="lang" value={lang} onChange={(e) => setLang(e.target.value as typeof lang)}
                          className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm">
                    <option value="mixed">English + Hinglish</option>
                    <option value="english">English</option>
                    <option value="hinglish">Hinglish</option>
                  </select>
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>Price band (₹)</Label>
                <div className="flex items-center gap-2">
                  <Input inputMode="numeric" placeholder="Min" value={priceMin} className="h-10"
                         onChange={(e) => setPriceMin(e.target.value.replace(/\D/g, ""))} />
                  <span className="text-muted-foreground">–</span>
                  <Input inputMode="numeric" placeholder="Max" value={priceMax} className="h-10"
                         onChange={(e) => setPriceMax(e.target.value.replace(/\D/g, ""))} />
                </div>
                <p className="text-xs text-muted-foreground">Leave empty to use the live price range of the category on Amazon.in.</p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="usp">What makes your product better? (USP)</Label>
                <Textarea id="usp" rows={3} maxLength={2000} value={usp} onChange={(e) => setUsp(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label>Competitor links (up to 3)</Label>
                {competitors.map((c, i) => (
                  <Input key={i} className="h-10" placeholder="https://www.amazon.in/…/dp/…" value={c}
                         onChange={(e) => setCompetitors((xs) => xs.map((x, j) => (j === i ? e.target.value : x)))} />
                ))}
              </div>
            </CollapsibleContent>
          </Collapsible>

          {error && <p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">{error}</p>}
          <Button type="submit" className="h-10 px-4" disabled={busy}>{busy ? "Fetching the live listing…" : "Add product"}</Button>
        </form>
      )}

      {created && (
        <div className="space-y-4">
          <ProductCard snapshot={created.snapshot} checks={created.checks} footer={
            <div className="flex flex-wrap gap-2">
              <Button className="h-10 px-4" onClick={runAudit} disabled={starting}>
                <Play className="size-4" /> {starting ? "Starting…" : "Run audit"}
              </Button>
              <Button variant="outline" className="h-10 px-4" onClick={() => router.push("/products")}>Back to products</Button>
            </div>
          } />
        </div>
      )}
    </div>
  );
}
