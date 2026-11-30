"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useLayoutEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

// Each tab is its own route, so this nav remounts on every tab change. The last underline position is
// kept here so the new mount can slide from where the old one was (purely visual).
let lastBar: { left: number; width: number } | null = null;

export function AuditTabs({ id, ready = true }: { id: string; ready?: boolean }) {
  const path = usePathname();
  const tabs = [
    { href: `/audits/${id}`, label: "Live audit" },
    { href: `/audits/${id}/results`, label: "Results" },
    { href: `/audits/${id}/real-ai`, label: "Real AI says" },
    { href: `/audits/${id}/fix`, label: "Fix" },
  ];
  const nav = useRef<HTMLElement>(null);
  const [bar, setBar] = useState<{ left: number; width: number; animate: boolean } | null>(null);

  useLayoutEffect(() => {
    const place = (animate: boolean) => {
      const el = nav.current?.querySelector<HTMLElement>("[data-active=true]");
      if (!el) return setBar(null);
      const next = { left: el.offsetLeft, width: el.offsetWidth };
      lastBar = next;
      setBar({ ...next, animate });
    };
    if (lastBar) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- start from the previous tab, then slide
      setBar({ ...lastBar, animate: false });
      const raf = requestAnimationFrame(() => place(true));
      return () => cancelAnimationFrame(raf);
    }
    place(false);
  }, [path]);

  return (
    <nav ref={nav} className="glass-liquid relative isolate mb-6 flex gap-1 overflow-x-auto rounded-xl border border-border p-1">
      {tabs.map((t, i) => {
        const active = path === t.href;
        const disabled = !ready && i > 0;
        return disabled ? (
          <span key={t.href} className="shrink-0 px-3 py-2 text-sm text-muted-foreground">{t.label}</span>
        ) : (
          <Link key={t.href} href={t.href} data-active={active}
                className={cn("squish relative z-10 shrink-0 rounded-lg px-3 py-2 text-sm",
                  active ? "font-medium text-foreground" : "text-ink-2 hover:text-foreground")}>
            {t.label}
          </Link>
        );
      })}
      {bar && (
        /* the indicator is a small drop of glass: it stretches while it slides and settles with a spring */
        <span aria-hidden
              className={cn("tab-drop pointer-events-none absolute inset-y-1 z-0 rounded-lg",
                            bar.animate && "tab-drop-move")}
              style={{ left: bar.left, width: bar.width }} />
      )}
    </nav>
  );
}
