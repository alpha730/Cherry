import Image from "next/image";
import Link from "next/link";
import { ArrowRight, ClipboardPaste, ScanSearch, Wrench } from "lucide-react";
import { Logo } from "@/components/logo";

export const metadata = {
  title: "Cherry: will AI shopping agents pick your product?",
  description: "Cherry sends AI buyers to shop your Amazon.in category on live data, shows why they skip you, and fixes your listing.",
};

const STEPS = [
  { icon: ClipboardPaste, title: "Paste one link", body: "Add your Amazon.in product. Optionally tell us who you sell to and what makes you different." },
  { icon: ScanSearch, title: "AI buyers shop live", body: "Each buyer has a budget and priorities. Watch them search, compare and pick, step by step, on live marketplace data." },
  { icon: Wrench, title: "Get your score and fix", body: "See why you lost, what Google AI Mode says about you, and a rewritten listing with every claim checked against your own data." },
];

const cta = "inline-flex h-11 items-center gap-2 rounded-lg bg-primary px-5 text-[15px] font-medium text-primary-foreground transition-colors hover:bg-primary/90";

export default function Landing() {
  return (
    <div className="min-h-screen bg-background">
      <header className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 md:px-8">
        <Logo />
        <nav className="flex items-center gap-4 text-sm">
          <a href="#how" className="hidden text-ink-2 hover:text-foreground sm:inline">How it works</a>
          <Link href="/login" className="text-ink-2 hover:text-foreground">Sign in</Link>
          <Link href="/products/new" className="hidden rounded-lg border border-border bg-card px-3 py-1.5 font-medium hover:bg-muted sm:inline">Audit my product</Link>
        </nav>
      </header>

      <main>
        <section className="mx-auto max-w-6xl px-4 pb-16 pt-12 md:px-8 md:pt-20">
          <p className="mb-4 inline-flex rounded-full bg-accent px-3 py-1 text-xs font-medium text-accent-foreground">For Indian online sellers</p>
          <h1 className="max-w-3xl font-heading text-[40px] font-semibold leading-[1.05] tracking-tight md:text-[60px]">
            AI shopping agents are choosing what India buys. Are they choosing you?
          </h1>
          <p className="mt-5 max-w-2xl text-lg text-ink-2">
            Cherry sends AI buyers to shop your category on live Amazon.in data, shows exactly why they skip your product,
            and rewrites your listing so they pick it.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link href="/products/new" className={cta}>Audit my product <ArrowRight className="size-4" /></Link>
            <span className="text-sm text-muted-foreground">Live marketplace data. No Amazon login needed.</span>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-4 md:px-8">
          <figure className="overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
            <Image src="/landing/live-audit.png" alt="Cherry's live audit screen: AI buyers searching, shortlisting and picking"
                   width={1280} height={900} className="h-auto w-full" priority />
            <figcaption className="border-t border-border px-4 py-2 text-xs text-muted-foreground">
              A real audit in Cherry: each card is one AI buyer working through live search results.
            </figcaption>
          </figure>
        </section>

        <section id="how" className="mx-auto max-w-6xl scroll-mt-8 px-4 py-20 md:px-8">
          <h2 className="font-heading text-3xl font-semibold tracking-tight">How it works</h2>
          <ol className="mt-8 grid gap-4 md:grid-cols-3">
            {STEPS.map(({ icon: Icon, title, body }, i) => (
              <li key={title} className="rounded-xl border border-border bg-card p-5">
                <div className="flex items-center gap-3">
                  <span className="flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground"><Icon className="size-4" /></span>
                  <span className="font-heading text-sm text-muted-foreground">0{i + 1}</span>
                </div>
                <h3 className="mt-4 font-heading text-lg font-semibold">{title}</h3>
                <p className="mt-1.5 text-[15px] text-ink-2">{body}</p>
              </li>
            ))}
          </ol>
          <div className="mt-10">
            <Link href="/products/new" className={cta}>Run my first audit <ArrowRight className="size-4" /></Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-ink-2 md:px-8">
          <Logo className="text-lg" />
          <span>Built with <a href="https://www.scrapingdog.com" className="font-medium text-foreground hover:text-primary">Scrapingdog</a> live web data</span>
        </div>
      </footer>
    </div>
  );
}
