"use client";

import { useState } from "react";
import { AlertTriangle, Check, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { FixResult, OpenQuestion } from "@/lib/types";
import { cn } from "@/lib/utils";

export type AnswerBody = { answers?: Record<string, "yes" | "no">; values?: Record<string, string>; skip?: Record<string, boolean> };

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "Provided by you": a fact the seller confirmed or typed. Nothing else is ever labelled this way. */
export function ProvidedChip({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full bg-success-bg px-2 py-0.5 text-[11px] font-medium text-success shadow-[inset_0_0_0_1px_var(--glass-edge)]", className)}>
      <Check className="size-3" /> Provided by you
    </span>
  );
}

function AnswerRow({ q, save }: { q: OpenQuestion; save: (b: AnswerBody) => Promise<boolean> }) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const typed = value.trim();
  async function submit(body: AnswerBody) {
    setBusy(true);
    const ok = await save(body);
    setBusy(false);
    if (ok) setValue("");
  }
  return (
    <li className="rounded-lg bg-card px-3 py-2.5 text-sm">
      <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (typed) submit({ values: { [q.id]: typed } }); }}>
        <label htmlFor={`ans-${q.id}`} className="min-w-48 flex-1 font-medium"
               title={q.asked_as.length > 1 ? `Merged from: ${q.asked_as.join(" · ")}` : undefined}>
          {q.question}
        </label>
        <Input id={`ans-${q.id}`} value={value} onChange={(e) => setValue(e.target.value)} disabled={busy}
               type={q.kind === "number" ? "number" : "text"} inputMode={q.kind === "number" ? "decimal" : undefined}
               min={q.kind === "number" ? 0 : undefined} step={q.kind === "number" ? "any" : undefined}
               maxLength={q.kind === "text" ? 200 : undefined}
               placeholder={q.kind === "number" ? "Number" : "Type your answer"}
               className={cn("h-8", q.kind === "number" ? "w-28" : "w-64 max-w-full")} />
        <Button type="submit" className="h-8 px-3" disabled={!typed || busy}>Save</Button>
        <Button type="button" variant="ghost" className="h-8 px-2 text-ink-2" disabled={busy}
                onClick={() => submit({ skip: { [q.id]: true } })}>Skip / I don&apos;t know</Button>
      </form>
    </li>
  );
}

/** Yes/no on claims we left out + typed answers to merged questions. Answers become seller-provided facts that
 *  "Regenerate with your answers" uses; empty or skipped answers are ignored. */
export function SellerQuestions({ fix, save, regenerate }:
  { fix: FixResult; save: (b: AnswerBody) => Promise<boolean>; regenerate: () => void }) {
  const merged = fix.open_questions ?? [];
  const answers = fix.seller_answers ?? [];
  const open = merged.filter((q) => !q.answer && !q.skipped);
  const skipped = merged.filter((q) => q.skipped);
  const legacy = merged.length === 0 && answers.length === 0 ? fix.fix?.questions_for_seller ?? [] : [];
  const facts = fix.seller_facts.length;
  if (!fix.yes_no.length && !merged.length && !answers.length && !legacy.length) return null;
  const used = [facts && `${plural(facts, "fact")} confirmed`, answers.length && plural(answers.length, "answer")].filter(Boolean);

  return (
    <section className="rounded-xl border border-warning/30 bg-warning-bg p-4">
      <h2 className="flex items-center gap-2 font-heading text-lg font-semibold text-warning"><AlertTriangle className="size-4" /> Needs your confirmation</h2>
      {fix.yes_no.length > 0 && (
        <>
          <p className="mt-2 text-sm font-medium">We left these out because your product data and USP don&apos;t state them. Are they true?</p>
          <ul className="mt-2 space-y-2">
            {fix.yes_no.map((q) => (
              <li key={q.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-card px-3 py-2 text-sm">
                <span className="flex flex-wrap items-center gap-2">“{q.claim}”{q.answer === "yes" && <ProvidedChip />}</span>
                <span className="flex gap-1">
                  {(["yes", "no"] as const).map((v) => (
                    <button key={v} onClick={() => save({ answers: { [q.id]: v } })}
                            className={cn("squish rounded-full px-3 py-0.5 text-xs font-medium capitalize",
                              q.answer === v ? (v === "yes" ? "bg-success text-white" : "bg-ink-2 text-white") : "bg-muted text-ink-2 hover:text-foreground")}>
                      {v}
                    </button>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {open.length > 0 && (
        <>
          <p className="mt-4 text-sm font-medium">Questions for you <span className="font-normal text-ink-2">— only what you type is used; leave it or skip it and nothing is added.</span></p>
          <ul className="mt-2 space-y-2">{open.map((q) => <AnswerRow key={q.id} q={q} save={save} />)}</ul>
        </>
      )}
      {legacy.length > 0 && (
        <>
          <p className="mt-4 text-sm font-medium">Questions for you:</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">{legacy.map((q, i) => <li key={i}>{q}</li>)}</ul>
        </>
      )}

      {answers.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-2" aria-label="Your answers">
          {answers.map((a) => (
            <li key={a.id} className="inline-flex items-center gap-2 rounded-full bg-card py-1 pl-1 pr-2 text-sm shadow-[inset_0_0_0_1px_var(--glass-edge)]">
              <ProvidedChip />
              <span><span className="text-ink-2">{a.topic ?? a.question.replace(/\?$/, "")}:</span> {a.value}</span>
              <button type="button" aria-label={`Remove your answer to ${a.question}`} title="Remove this answer"
                      onClick={() => save({ values: { [a.id]: "" } })} className="squish rounded-full p-0.5 text-ink-2 hover:text-foreground">
                <X className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {skipped.length > 0 && (
        <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-2">
          Skipped (not used):
          {skipped.map((q) => (
            <button key={q.id} type="button" onClick={() => save({ skip: { [q.id]: false } })} title="Answer this after all"
                    className="squish rounded-full bg-muted px-2 py-0.5 hover:text-foreground">{q.question} · answer</button>
          ))}
        </p>
      )}

      {used.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="text-ink-2">{used.join(" + ")} will be used, like your USP.</span>
          <Button className="h-8 px-3" onClick={regenerate}><Sparkles className="size-4" /> Regenerate with your answers</Button>
        </div>
      )}
    </section>
  );
}
