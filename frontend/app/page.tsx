import Link from "next/link";
import { Fraunces } from "next/font/google";
import { ArrowRight, Link2 } from "lucide-react";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme";
import { AuthCta } from "@/components/landing/auth-cta";
import { CherryStage } from "@/components/landing/cherry-stage";
import { StageArt } from "@/components/landing/stage-art";
import example from "@/content/example-audit.json";
import { cn } from "@/lib/utils";

// Static page: no API, Supabase or Scrapingdog calls. Every number below is copied from ONE real
// finished audit (content/example-audit.json, audit f435531d) and labelled as such.
export const metadata = {
  title: "Cherry: will AI shopping agents pick your product?",
  description: "Cherry sends AI buyers to shop your Amazon.in category on live web data, shows why they pass you over, and rewrites your listing.",
};

// Display serif: Fraunces (variable weight + optical size), bold for headlines.
const serif = Fraunces({ subsets: ["latin"], style: ["normal", "italic"], axes: ["opsz"], variable: "--font-display", display: "swap" });

const ex = example;
const s = ex.score;
const n = s.n_agents;
const inr = (v: number | null | undefined) => (v == null ? "—" : `₹${v.toLocaleString("en-IN")}`);
const API_NAMES: Record<string, string> = {
  amazon_product: "Amazon product pages",
  amazon_search: "Amazon search results",
  google_shopping: "Google Shopping",
  google_ai_mode: "Google AI Mode",
  chatgpt: "ChatGPT (via Scrapingdog)",
};
const byApi = Object.entries(ex.scrapingdog.by_api).sort((a, b) => b[1].calls - a[1].calls);
const firstCall = Math.min(...ex.scrapingdog.call_ids);
const lastCall = Math.max(...ex.scrapingdog.call_ids);
const chatgpt = ex.real_ai.engines.find((e) => e.engine === "chatgpt");
const aiMode = ex.real_ai.engines.find((e) => e.engine === "ai_mode");
const listingFixable = ex.reasons.filter((r) => r.fixable_by === "listing");
const businessFixes = ex.reasons.filter((r) => r.fixable_by !== "listing");
const shortTitle = ex.product.title.split("(")[0].trim();

const btn = "inline-flex h-11 items-center gap-2 rounded-full px-5 text-[15px] font-medium transition-[transform,background-color,box-shadow] duration-200 ease-out";
const primaryBtn = cn(btn, "bg-primary text-primary-foreground shadow-[0_8px_24px_-10px_var(--primary)] hover:-translate-y-0.5 hover:bg-primary/90");

function Label() {
  return <p className="mt-4 text-xs text-muted-foreground">{ex.label}</p>;
}

function Stage({ i, eyebrow, title, children, art }: { i: number; eyebrow: string; title: string; children: React.ReactNode; art?: boolean }) {
  return (
    <article data-stage={i} className="flex flex-col justify-center py-14 md:min-h-screen md:py-24">
      {art !== false && (
        <StageArt stage={i} found={s.discovered_n} score={s.cherry_score} className="mx-auto mb-6 h-auto w-48 text-foreground md:hidden" />
      )}
      <p className="font-heading text-xs font-medium uppercase tracking-[0.18em] text-primary">{String(i + 1).padStart(2, "0")} · {eyebrow}</p>
      <h2 className="mt-3 font-serif text-[38px] font-bold leading-[1.04] tracking-[-0.025em] md:text-[52px]">{title}</h2>
      <div className="mt-5 max-w-xl text-[16px] leading-relaxed text-ink-2">{children}</div>
    </article>
  );
}

export default function Landing() {
  return (
    <div className={cn(serif.variable, "min-h-screen")}>
      <header className="glass fixed inset-x-0 top-0 z-40 border-b border-border">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 md:px-8">
          <Link href="/" aria-label="Cherry home"><Logo className="text-xl" /></Link>
          <nav className="flex items-center gap-2 text-sm sm:gap-4">
            <a href="#story" className="hidden text-ink-2 transition-colors hover:text-foreground sm:inline">How it works</a>
            <ThemeToggle />
            <Link href="/login" className="text-ink-2 transition-colors hover:text-foreground">Sign in</Link>
            <AuthCta className="hidden rounded-full bg-primary px-3.5 py-1.5 font-medium text-primary-foreground transition-colors hover:bg-primary/90 sm:inline">Audit your product</AuthCta>
          </nav>
        </div>
      </header>

      <main id="story" data-story className="relative mx-auto max-w-6xl px-4 pt-14 md:grid md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:gap-10 md:px-8">
        <div className="min-w-0">
          {/* 1. SEED (also the hero) */}
          <article data-stage={0} className="flex flex-col justify-center pb-14 pt-10 md:min-h-screen md:py-24">
            <StageArt stage={0} found={s.discovered_n} score={s.cherry_score} className="mx-auto mb-4 h-auto w-40 text-foreground md:hidden" />
            <p className="inline-flex self-start rounded-full bg-accent px-3 py-1 text-xs font-medium text-accent-foreground">For Amazon.in sellers</p>
            <h1 className="mt-5 font-serif text-[46px] font-extrabold leading-[1] tracking-[-0.035em] md:text-[72px]">
              Will AI shopping agents <em className="font-black text-primary">pick</em> your product?
            </h1>
            <p className="mt-5 max-w-lg text-[17px] leading-relaxed text-ink-2">
              Cherry sends AI buyers to shop your category on live web data, shows why they pass you over, and rewrites your listing.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <AuthCta className={primaryBtn}>Audit your product <ArrowRight className="size-4" /></AuthCta>
              <a href="#seed" className={cn(btn, "glass border border-border text-foreground hover:-translate-y-0.5")}>See a real audit</a>
            </div>

            <div id="seed" className="mt-14 scroll-mt-24">
              <p className="font-heading text-xs font-medium uppercase tracking-[0.18em] text-primary">01 · Seed</p>
              <h2 className="mt-3 font-serif text-[38px] font-bold leading-[1.04] tracking-[-0.025em] md:text-[52px]">A seller plants a question.</h2>
              <p className="mt-4 max-w-xl leading-relaxed text-ink-2">The seller pastes one Amazon.in link and asks what every small brand wonders.</p>
              <div className="glass mt-5 max-w-xl rounded-2xl border border-border p-4">
                <div className="flex items-center gap-2 rounded-lg border border-input bg-background/60 px-3 py-2 font-mono text-[13px] text-ink-2">
                  <Link2 className="size-4 shrink-0 text-muted-foreground" />
                  <span className="truncate">amazon.in/dp/{ex.product.asin}</span>
                </div>
                <p className="mt-3 font-serif text-2xl font-semibold italic leading-snug">&ldquo;Why don&apos;t AI shopping agents pick my product?&rdquo;</p>
                <p className="mt-3 text-sm text-ink-2">
                  <span className="font-medium text-foreground">{shortTitle}</span> · {inr(ex.product.price)} · {ex.product.rating}★ · {ex.product.image_count} image{ex.product.image_count === 1 ? "" : "s"}
                </p>
              </div>
              <Label />
            </div>
          </article>

          {/* 2. ROOTS */}
          <Stage i={1} eyebrow="Roots" title="We dig into real web data.">
            <p>Every fact comes from live pages fetched through Scrapingdog: Amazon product pages and search results, Google Shopping and Google AI Mode. No guesses, no sample data.</p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4">
              <ul className="divide-y divide-border text-sm">
                {byApi.map(([api, v]) => (
                  <li key={api} className="flex items-center justify-between gap-3 py-2">
                    <span className="min-w-0 truncate text-foreground">{API_NAMES[api] ?? api}</span>
                    <span className="shrink-0 tabular-nums text-ink-2">{v.calls} call{v.calls === 1 ? "" : "s"}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 border-t border-border pt-3 text-sm text-ink-2">
                <b className="font-heading tabular-nums text-foreground">{ex.scrapingdog.calls}</b> calls,{" "}
                <b className="font-heading tabular-nums text-foreground">{ex.scrapingdog.cached}</b> served from cache,{" "}
                <b className="font-heading tabular-nums text-foreground">{ex.scrapingdog.credits}</b> Scrapingdog credits for this audit.
              </p>
            </div>
            <Label />
          </Stage>

          {/* 3. BLOSSOM */}
          <Stage i={2} eyebrow="Blossom" title={`${n} AI buyers go shopping.`}>
            <p>Each buyer persona has a budget, priorities and deal-breakers. They search Amazon.in in their own words, shortlist three and pick one, the way AI shopping agents do.</p>
            <ul className="glass-card mt-5 divide-y divide-border rounded-2xl border border-border px-4 text-sm">
              {ex.buyers.map((b) => (
                <li key={b.persona_id} className="flex items-baseline justify-between gap-3 py-2">
                  <span className="min-w-0">
                    <span className="font-medium text-foreground">{b.name}</span>{" "}
                    <span className="block truncate text-ink-2 sm:inline">&ldquo;{b.query}&rdquo;</span>
                  </span>
                  <span className="shrink-0 tabular-nums text-muted-foreground">{b.budget_inr ? `≤ ${inr(b.budget_inr)}` : ""}</span>
                </li>
              ))}
            </ul>
            <Label />
          </Stage>

          {/* 4. FRUIT */}
          <Stage i={3} eyebrow="Fruit" title="Picked, or passed over.">
            <p>Cherry counts how many buyers found the product, shortlisted it and picked it. Then it asks real Google AI Mode the same questions.</p>
            <div className="glass-card mt-5 space-y-3 rounded-2xl border border-border p-4 text-sm">
              {[
                ["Found it in their own search", s.discovered_n],
                ["Put it in their top 3", s.shortlisted_n],
                ["Picked it", s.picked_n],
              ].map(([label, v]) => (
                <div key={label as string}>
                  <div className="flex justify-between"><span className="text-foreground">{label}</span><span className="tabular-nums text-ink-2">{v} of {n}</span></div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary" style={{ width: `${((v as number) / n) * 100}%` }} /></div>
                </div>
              ))}
              <p className="border-t border-border pt-3 text-ink-2">
                Google AI Mode named the product in <b className="text-foreground">{s.real_ai_mentions} of {aiMode?.answered ?? s.real_ai_answers}</b> answers.
                {chatgpt && !chatgpt.available && " ChatGPT returned no answer for this audit, so it was left out rather than guessed."}
              </p>
            </div>
            <Label />
          </Stage>

          {/* 5. HARVEST */}
          <Stage i={4} eyebrow="Harvest" title="The Cherry Score.">
            <p>One score out of 100, and the reasons you lost. Every number traces back to the Scrapingdog call it came from.</p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4">
              <div className="flex items-end gap-3">
                <span className="font-heading text-6xl font-bold leading-none tracking-tight text-primary tabular-nums">{Math.round(s.cherry_score)}</span>
                <span className="pb-1 text-sm text-muted-foreground">out of 100</span>
              </div>
              <p className="mt-4 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why you lost</p>
              <ul className="mt-2 space-y-2 text-sm">
                {ex.reasons.map((r) => (
                  <li key={r.reason} className="rounded-lg bg-muted px-3 py-2">
                    <span className="text-foreground">{r.reason}</span>
                    <span className={cn("ml-2 rounded-full px-2 py-0.5 text-[11px] font-medium",
                      r.fixable_by === "listing" ? "bg-success-bg text-success" : "bg-warning-bg text-warning")}>
                      {r.fixable_by === "listing" ? "Listing fix" : "Business"}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-ink-2">Traced to {ex.scrapingdog.calls} logged Scrapingdog calls (#{firstCall}–#{lastCall}).</p>
            </div>
            <Label />
          </Stage>

          {/* 6. PACKED & SHIPPED */}
          <Stage i={5} eyebrow="Packed & shipped" title="Your listing, ready to ship.">
            <p>
              Cherry rewrites your title and bullets using only facts from your own listing. Then new buyers shop with the rewrite and with the
              original side by side, so you see the difference before you ship it.
            </p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4 text-sm text-ink-2">
              In this audit, {listingFixable.length} of {ex.reasons.length} reasons can be fixed in the listing
              {listingFixable.length ? <> ({listingFixable.map((r) => r.evidence[0]?.label.toLowerCase()).join(", ")})</> : null}.
              {businessFixes.length > 0 && <> The other {businessFixes.length} ({businessFixes.map((r) => r.evidence[0]?.label).join("; ")}) are business fixes, and Cherry says so instead of writing around them.</>}
            </div>
            <Label />
          </Stage>
          {/* desktop: room for the crate to ship out while the canvas is still pinned */}
          <div aria-hidden className="hidden h-[50vh] md:block" />
        </div>

        <div className="hidden md:block">
          <div className="sticky top-0 h-screen pt-14">
            <CherryStage found={s.discovered_n} score={s.cherry_score} />
          </div>
        </div>
      </main>

      <section className="mx-auto max-w-6xl px-4 pb-24 pt-10 md:px-8">
        <div className="glass rounded-3xl border border-border px-6 py-12 text-center md:py-16">
          <h2 className="mx-auto max-w-2xl font-serif text-[38px] font-bold leading-[1.04] tracking-[-0.025em] md:text-[56px]">See what AI buyers see.</h2>
          <p className="mx-auto mt-4 max-w-md text-ink-2">Paste one Amazon.in link. No Amazon login, no card.</p>
          <div className="mt-8 flex justify-center"><AuthCta className={primaryBtn}>Audit your product <ArrowRight className="size-4" /></AuthCta></div>
        </div>
      </section>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-ink-2 md:px-8">
          <Logo className="text-lg" />
          <span>Built on <a href="https://www.scrapingdog.com" className="font-medium text-foreground hover:text-primary">Scrapingdog</a></span>
        </div>
      </footer>
    </div>
  );
}
