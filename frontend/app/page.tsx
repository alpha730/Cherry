import {
  ArrowRight, BadgeCheck, Bot, CheckCircle2, CircleHelp, FileText, Link2, ListChecks, MousePointerClick, PackageCheck,
  Search, ShieldCheck, ShoppingBag, Sparkles, Store, Users,
} from "lucide-react";
import { Logo } from "@/components/logo";
import { TopCards } from "@/components/landing/droplets";
import { AuthCta } from "@/components/landing/auth-cta";
import { CherryStage } from "@/components/landing/cherry-stage";
import { MobilePlant } from "@/components/landing/mobile-plant";
import { StageArt } from "@/components/landing/stage-art";
import { cn } from "@/lib/utils";

// Static page: no API, Supabase or Scrapingdog calls, and no audit results. Each stage shows what the feature does,
// with small mockups that use placeholder text ("Your product") and no real numbers.
export const metadata = {
  title: "Cherry: will AI shopping agents pick your product?",
  description: "Cherry sends AI buyers to shop your Amazon.in category on live web data, shows why they pass you over, and rewrites your listing.",
};

// Fonts (Fraunces, Abril Fatface) and the cherry sky are loaded once in app/layout.tsx for the whole site.

const btn = "inline-flex h-11 items-center gap-2 rounded-full px-5 text-[15px] font-medium transition-[transform,background-color,box-shadow] duration-200 ease-out";
const primaryBtn = cn(btn, "bg-primary text-primary-foreground shadow-[0_8px_24px_-10px_var(--primary)] hover:-translate-y-0.5 hover:bg-primary/90");

/** A grey placeholder line standing in for text (mockups never show real data). */
function Line({ w = "w-full", className }: { w?: string; className?: string }) {
  return <span aria-hidden className={cn("block h-2 rounded-full bg-foreground/12", w, className)} />;
}

function Chip({ children, tone = "muted" }: { children: React.ReactNode; tone?: "muted" | "good" | "warn" | "primary" }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium",
      tone === "good" ? "bg-success-bg text-success" : tone === "warn" ? "bg-warning-bg text-warning"
        : tone === "primary" ? "bg-accent text-accent-foreground" : "bg-muted text-ink-2")}>
      {children}
    </span>
  );
}

function Stage({ i, eyebrow, title, children, art }: { i: number; eyebrow: string; title: string; children: React.ReactNode; art?: boolean }) {
  return (
    // phones: the text sits in a soft glass card that floats up on arrival (the growing cherry is in the window
    // above); reduced motion shows the stage's static picture instead of the growing cherry
    <article data-stage={i + 1} data-card-stage className="relative z-20 flex flex-col justify-center py-14 max-md:motion-safe:min-h-[85svh] md:min-h-screen md:py-24">
      {art !== false && <StageArt stage={i} className="mx-auto mb-6 hidden h-auto w-48 text-foreground max-md:motion-reduce:block" />}
      <div data-card className="max-md:motion-safe:glass max-md:motion-safe:rounded-3xl max-md:motion-safe:border max-md:motion-safe:border-border max-md:motion-safe:p-5">
        <p className="font-heading text-xs font-medium uppercase tracking-[0.18em] text-primary">{String(i + 1).padStart(2, "0")} · {eyebrow}</p>
        <h2 className="mt-3 font-serif text-[38px] font-bold leading-[1.04] tracking-[-0.025em] md:text-[52px]">{title}</h2>
        <div className="mt-5 max-w-xl text-[16px] leading-relaxed text-ink-2">{children}</div>
      </div>
    </article>
  );
}

const SOURCES = [
  { icon: ShoppingBag, name: "Amazon product pages", what: "Your listing and every product a buyer opens" },
  { icon: Search, name: "Amazon search", what: "What each buyer sees when they search" },
  { icon: Store, name: "Google Shopping", what: "Prices across stores" },
  { icon: Sparkles, name: "Google AI Mode", what: "What a real AI assistant recommends" },
];
const STEPS = [
  { icon: Search, label: "Search" },
  { icon: ListChecks, label: "Shortlist" },
  { icon: MousePointerClick, label: "Pick" },
];

export default function Landing() {
  return (
    <div className="relative min-h-screen">
      <TopCards />

      <main id="story" data-story className="relative">
        {/* full-bleed 3D layer: pinned while the story scrolls over it (desktop only) */}
        <div className="pointer-events-none sticky top-0 z-10 -mb-[100svh] hidden h-[100svh] md:block">
          <CherryStage />
        </div>
        {/* phones: the light, scroll-linked cherry in a sticky glass window (no WebGL); hidden for reduced motion */}
        <MobilePlant className="glass pointer-events-none sticky top-0 z-30 -mb-[calc(38svh+76px)] h-[calc(38svh+76px)] overflow-hidden rounded-b-[28px] border-b border-border text-foreground md:hidden motion-reduce:hidden" />

        {/* HERO: the wordmark, with the seed resting in front of it */}
        <section data-stage={0} className="relative flex min-h-[100svh] flex-col items-center justify-center px-4 pb-10 pt-24 text-center max-md:motion-safe:justify-end max-md:motion-safe:pb-6 md:pt-16">
          <StageArt stage={0} className="relative z-20 mx-auto mb-2 hidden h-auto w-32 text-foreground max-md:motion-reduce:block" />
          <p className="relative z-20 rounded-full bg-white/35 px-3 py-1 text-xs font-medium text-accent-foreground backdrop-blur-sm dark:bg-white/10">For Amazon.in sellers</p>
          <h1 className="relative z-0 mt-2 select-none font-wordmark text-[24vw] uppercase leading-[0.86] tracking-[-0.01em] text-[var(--wordmark)] md:text-[clamp(96px,17vw,300px)]">
            Cherry
          </h1>
          <div className="relative z-20 mt-6 flex max-w-2xl flex-col items-center md:mt-10">
            <p className="font-serif text-[26px] font-bold leading-[1.1] tracking-[-0.02em] md:text-[34px]">
              Will AI shopping agents <em className="font-black text-primary">pick</em> your product?
            </p>
            <p className="mt-3 max-w-lg text-[16px] leading-relaxed text-ink-2">
              Cherry sends AI buyers to shop your category on live web data, shows why they pass you over, and rewrites your listing.
            </p>
            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              <AuthCta className={primaryBtn}>Audit your product <ArrowRight className="size-4" /></AuthCta>
              <a href="#seed" className={cn(btn, "droplet text-foreground")}>See how it works</a>
            </div>
          </div>
        </section>

        <div className="mx-auto max-w-6xl px-4 md:px-8">
         <div className="min-w-0 md:w-1/2 md:pr-6">
          {/* 1. SEED */}
          <Stage i={0} eyebrow="Seed" title="Ask why AI doesn't pick you.">
            <span id="seed" className="block scroll-mt-24" />
            <p>Paste one Amazon.in link to your product and ask the question every small brand has.</p>
            <div className="glass mt-5 rounded-2xl border border-border p-4">
              <div className="flex items-center gap-2 rounded-lg border border-input bg-background/60 px-3 py-2 text-[13px] text-muted-foreground">
                <Link2 className="size-4 shrink-0" />
                <span className="truncate font-mono">amazon.in/dp/your-product</span>
              </div>
              <p className="mt-3 font-serif text-2xl font-semibold italic leading-snug text-foreground">&ldquo;Why don&apos;t AI shopping agents pick my product?&rdquo;</p>
              <div className="mt-3 flex flex-wrap gap-1.5"><Chip tone="primary">Your product</Chip><Chip>Your category</Chip><Chip>Your USP (optional)</Chip></div>
            </div>
          </Stage>

          {/* 2. ROOTS */}
          <Stage i={1} eyebrow="Roots" title="Real web data, not guesses.">
            <p>Every fact comes from live pages fetched through Scrapingdog. No sample data.</p>
            <ul className="glass-card mt-5 grid gap-2 rounded-2xl border border-border p-3 sm:grid-cols-2">
              {SOURCES.map(({ icon: Icon, name, what }) => (
                <li key={name} className="flex gap-3 rounded-xl bg-background/40 p-3">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground"><Icon className="size-4" /></span>
                  <span className="min-w-0 text-sm"><span className="block font-medium text-foreground">{name}</span><span className="block text-ink-2">{what}</span></span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-muted-foreground">Fetched through Scrapingdog.</p>
          </Stage>

          {/* 3. BLOSSOM */}
          <Stage i={2} eyebrow="Blossom" title="8 AI buyers go shopping.">
            <p>Each buyer has a budget, priorities and deal-breakers. They search Amazon.in in their own words, shortlist a few products and pick one, the way AI shopping agents do.</p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4">
              <div className="flex flex-wrap gap-2" role="img" aria-label="Eight AI buyers">
                {Array.from({ length: 8 }, (_, i) => (
                  <span key={i} className="flex size-9 items-center justify-center rounded-full bg-accent text-accent-foreground"><Bot className="size-4" /></span>
                ))}
              </div>
              <ol className="mt-4 grid grid-cols-3 gap-2 text-center text-sm">
                {STEPS.map(({ icon: Icon, label }) => (
                  <li key={label} className="rounded-xl bg-background/40 p-3">
                    <Icon className="mx-auto size-5 text-primary" />
                    <span className="mt-1 block font-medium text-foreground">{label}</span>
                  </li>
                ))}
              </ol>
            </div>
          </Stage>

          {/* 4. FRUIT */}
          <Stage i={3} eyebrow="Fruit" title="Found, shortlisted, picked?">
            <p>See whether the buyers found your product, put it on their shortlist and picked it, and what real Google AI says when asked the same questions.</p>
            <div className="glass-card mt-5 space-y-2 rounded-2xl border border-border p-4 text-sm">
              {["Found in their own search", "On their shortlist", "Picked"].map((label) => (
                <div key={label} className="flex items-center justify-between gap-3 rounded-xl bg-background/40 px-3 py-2">
                  <span className="text-foreground">{label}</span>
                  <Chip><CircleHelp className="size-3" /> Your result</Chip>
                </div>
              ))}
              <div className="rounded-xl bg-background/40 p-3">
                <p className="flex items-center gap-2 font-medium text-foreground"><Sparkles className="size-4 text-primary" /> Google AI Mode</p>
                <p className="mt-1 text-ink-2">Does the answer name <span className="font-medium text-foreground">Your product</span>?</p>
                <div className="mt-2 space-y-1.5"><Line /><Line w="w-4/5" /></div>
              </div>
            </div>
          </Stage>

          {/* 5. HARVEST */}
          <Stage i={4} eyebrow="Harvest" title="Your Cherry Score, and why you lost.">
            <p>One score out of 100 and the reasons buyers passed you over. Every number links to the exact data it came from.</p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4">
              <div className="flex items-center gap-4">
                <span className="flex size-16 shrink-0 items-center justify-center rounded-full border-4 border-primary/40 font-heading text-lg font-bold text-primary">?</span>
                <span className="text-sm"><span className="block font-medium text-foreground">Cherry Score</span><span className="block text-ink-2">Your score, out of 100</span></span>
              </div>
              <p className="mt-4 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why you lost</p>
              <ul className="mt-2 space-y-2 text-sm">
                {([["Listing fix", "good"], ["Business", "warn"]] as const).map(([tag, tone]) => (
                  <li key={tag} className="rounded-xl bg-background/40 px-3 py-2.5">
                    <div className="flex items-center justify-between gap-2"><Line w="w-2/3" /><Chip tone={tone}>{tag}</Chip></div>
                    <p className="mt-2 flex items-center gap-1 text-xs text-ink-2"><FileText className="size-3.5" /> Source: the data behind this reason</p>
                  </li>
                ))}
              </ul>
            </div>
          </Stage>

          {/* 6. SHIPPED */}
          <Stage i={5} eyebrow="Shipped" title="A rewritten listing, ready to ship.">
            <p>Cherry rewrites your title and bullets using only facts from your listing and what you tell it, following Amazon India&apos;s listing rules. Then the same buyers shop with the rewrite and with your original, side by side.</p>
            <div className="glass-card mt-5 rounded-2xl border border-border p-4 text-sm">
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded-xl bg-background/40 p-3">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Your title now</p>
                  <div className="mt-2 space-y-1.5"><Line /><Line w="w-3/4" /></div>
                </div>
                <div className="rounded-xl border border-border bg-background/40 p-3">
                  <p className="text-xs uppercase tracking-wide text-muted-foreground">Rewritten</p>
                  <div className="mt-2 space-y-1.5"><Line className="bg-success/30" /><Line w="w-2/3" className="bg-success/30" /></div>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <Chip tone="good"><BadgeCheck className="size-3" /> Only your facts</Chip>
                <Chip tone="primary"><ShieldCheck className="size-3" /> Amazon India rules</Chip>
                <Chip><Users className="size-3" /> Tested vs your original</Chip>
                <Chip><PackageCheck className="size-3" /> Copy and ship</Chip>
              </div>
              <p className="mt-3 flex items-center gap-1.5 text-xs text-ink-2"><CheckCircle2 className="size-3.5 text-success" /> Claims your data can&apos;t back up are left out and turned into questions for you.</p>
            </div>
          </Stage>
          {/* desktop: room for the crate to ship out while the canvas is still pinned */}
          <div aria-hidden className="hidden h-[50vh] md:block" />
         </div>
        </div>
      </main>

      <section className="relative z-20 mx-auto max-w-6xl px-4 pb-24 pt-10 md:px-8">
        <div className="glass rounded-3xl border border-border px-6 py-12 text-center md:py-16">
          <h2 className="mx-auto max-w-2xl font-serif text-[38px] font-bold leading-[1.04] tracking-[-0.025em] md:text-[56px]">See what AI buyers see.</h2>
          <p className="mx-auto mt-4 max-w-md text-ink-2">Paste one Amazon.in link. No Amazon login, no card.</p>
          <div className="mt-8 flex justify-center"><AuthCta className={primaryBtn}>Audit your product <ArrowRight className="size-4" /></AuthCta></div>
        </div>
      </section>

      <footer className="relative z-20 border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-ink-2 md:px-8">
          <Logo className="text-lg" />
          <span>Built on <a href="https://www.scrapingdog.com" className="font-medium text-foreground hover:text-primary">Scrapingdog</a></span>
        </div>
      </footer>
    </div>
  );
}
