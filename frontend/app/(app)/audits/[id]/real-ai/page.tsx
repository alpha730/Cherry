"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Info, XCircle } from "lucide-react";
import { AuditTabs } from "@/components/audit-tabs";
import { T, TrailProvider } from "@/components/trail";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { RealAICheck, RealAIOut } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Strip AI Mode markdown scaffolding for plain reading (content is shown as received otherwise). */
function clean(text: string): string {
  return text
    .replace(/\[Highlight (start|end)\]/g, "")
    .replace(/^#+\s*/gm, "")
    .replace(/\*\*/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function Highlighted({ text, needle }: { text: string; needle?: string | null }) {
  if (!needle) return <>{text}</>;
  const i = text.toLowerCase().indexOf(needle.toLowerCase());
  if (i < 0) return <>{text}</>;
  return <>{text.slice(0, i)}<mark className="rounded bg-success-bg px-0.5 text-success">{text.slice(i, i + needle.length)}</mark>{text.slice(i + needle.length)}</>;
}

export default function RealAIPage() {
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<RealAIOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<RealAIOut>(`/audits/${id}/real-ai`).then(setD).catch((e) => setError(e.message));
  }, [id]);

  if (error) return <><AuditTabs id={id} /><p role="alert" className="rounded-lg border border-primary/20 bg-accent p-3 text-sm text-accent-foreground">{error}</p></>;
  if (!d) return <><AuditTabs id={id} /><Skeleton className="h-64 w-full" /></>;
  const gpt = d.engines.find((e) => e.engine === "chatgpt");
  const ai = d.engines.find((e) => e.engine === "ai_mode");
  const total = d.checks.length;
  const mentions = d.checks.filter((c) => c.mentioned).length;

  return (
    <TrailProvider auditId={id}>
      <AuditTabs id={id} />
      <div className="mb-6">
        <h1 className="font-heading text-2xl font-semibold">What real AI says</h1>
        <p className="mt-1 text-sm text-ink-2">
          The same buyer queries, asked to Google AI Mode{gpt?.available ? " and ChatGPT" : ""} through Scrapingdog.
          {total > 0 && <> Your product is named in <b>{mentions} of {total}</b> answers.</>}
        </p>
        {gpt && !gpt.available && (
          <p className="mt-3 flex gap-2 rounded-lg bg-muted p-3 text-sm text-ink-2">
            <Info className="mt-0.5 size-4 shrink-0" /> ChatGPT check unavailable{gpt.error ? `: ${gpt.error}` : ""}. It is retried on every audit.
          </p>
        )}
        {ai && ai.error && <p className="mt-2 text-xs text-warning">Some AI Mode calls failed: {ai.error}</p>}
      </div>
      {d.checks.length === 0 && <p className="text-sm text-ink-2">No real AI answers were received for this audit.</p>}
      <div className="space-y-4">
        {d.personas.filter((p) => d.checks.some((c) => c.persona_id === p.persona_id)).map((p) => (
          <QueryCard key={p.persona_id} query={p.query} personaId={p.persona_id}
                     chatgpt={d.checks.find((c) => c.persona_id === p.persona_id && c.engine === "chatgpt")}
                     aiMode={d.checks.find((c) => c.persona_id === p.persona_id && c.engine === "ai_mode")}
                     chatgptError={gpt && !gpt.available ? gpt.error : null} />
        ))}
      </div>
    </TrailProvider>
  );
}

function QueryCard({ query, personaId, chatgpt, aiMode, chatgptError }: {
  query: string; personaId: string; chatgpt?: RealAICheck; aiMode?: RealAICheck; chatgptError?: string | null;
}) {
  const [tab, setTab] = useState<"ai_mode" | "chatgpt">("ai_mode");
  const c = tab === "ai_mode" ? aiMode : chatgpt;
  return (
    <div className="rounded-xl border border-border glass-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-4">
        <p className="font-medium">“{query}”</p>
        <div className="flex gap-1 rounded-lg bg-muted p-1 text-sm">
          {(["ai_mode", "chatgpt"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)}
                    className={cn("rounded-md px-3 py-1", tab === t ? "bg-card font-medium shadow-sm" : "text-ink-2")}>
              {t === "ai_mode" ? "Google AI Mode" : "ChatGPT"}
            </button>
          ))}
        </div>
      </div>
      <div className="p-4">
        {!c ? (
          <p className="text-sm text-ink-2">{tab === "chatgpt" ? `ChatGPT check unavailable${chatgptError ? `: ${chatgptError}` : ""}.` : "No AI Mode answer for this query."}</p>
        ) : (
          <>
            {c.mentioned ? (
              <p className="mb-3 flex items-center gap-2 rounded-lg bg-success-bg px-3 py-2 text-sm text-success">
                <CheckCircle2 className="size-4" /> Your product is mentioned ({c.match_method === "exact" ? "ASIN/link" : c.match_method === "brand_model" ? "brand + model name" : "confirmed"})
              </p>
            ) : c.brand_mentioned ? (
              <p className="mb-3 flex items-center gap-2 rounded-lg bg-warning-bg px-3 py-2 text-sm text-warning">
                <Info className="size-4" /> Your brand appears, but not this product
              </p>
            ) : (
              <p className="mb-3 flex items-center gap-2 rounded-lg bg-accent px-3 py-2 text-sm text-accent-foreground">
                <XCircle className="size-4" /> You&apos;re not mentioned
              </p>
            )}
            <div className="max-h-96 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed text-ink-2">
              <Highlighted text={clean(c.answer)} needle={c.mentioned || c.brand_mentioned ? c.matched_text?.split(/[.!?]/)[0]?.trim().slice(0, 80) : null} />
            </div>
            {c.references.length > 0 && (
              <ul className="mt-3 space-y-1 border-t border-border pt-3 text-xs">
                {c.references.map((r, i) => (
                  <li key={i}>
                    {r.link ? (
                      <a href={r.link} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-primary hover:underline">
                        <ExternalLink className="size-3" /> {r.title ?? r.link}
                      </a>
                    ) : r.title}
                    {r.source && <span className="text-muted-foreground"> · {r.source}</span>}
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-3 text-xs text-muted-foreground"><T field={`${c.engine}:${personaId}`}>Show the Scrapingdog call</T></p>
          </>
        )}
      </div>
    </div>
  );
}
