"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTheme } from "next-themes";
import { Moon, Sun } from "lucide-react";
import { Logo } from "@/components/logo";
import { cn } from "@/lib/utils";
import { useAuthHref } from "./auth-cta";

type Ripple = { id: number; x: number; y: number; size: number };

/** Water-droplet ripple: a bead of light spreads from the press point (purely visual). */
function useRipples() {
  const [ripples, setRipples] = useState<Ripple[]>([]);
  const timers = useRef<number[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const add = useCallback((e: React.PointerEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const id = Date.now() + Math.random();
    const size = Math.max(r.width, r.height) * 2.4;
    setRipples((rs) => [...rs, { id, x: e.clientX - r.left, y: e.clientY - r.top, size }]);
    timers.current.push(window.setTimeout(() => setRipples((rs) => rs.filter((q) => q.id !== id)), 700));
  }, []);
  const layer = ripples.map((q) => (
    <span key={q.id} aria-hidden className="droplet-ripple" style={{ left: q.x, top: q.y, width: q.size, height: q.size }} />
  ));
  return { add, layer };
}

/** One small glass card that behaves like a water droplet: wobbles on hover, squishes and ripples on press. */
export function Droplet({ href, onClick, primary, active, inBar, className, children, label }: {
  href?: string; onClick?: () => void; primary?: boolean; active?: boolean; inBar?: boolean; className?: string;
  children: React.ReactNode; label?: string;
}) {
  const { add, layer } = useRipples();
  // inBar: an item inside a liquid bar (sidebar, top bar), exactly like a tab: plain until hovered, the glowing
  // tab pill when active. Otherwise a free-standing droplet pill.
  const cls = cn(inBar ? "liquid-item relative isolate inline-flex items-center overflow-hidden rounded-xl text-ink-2 hover:text-foreground"
                       : "droplet", "h-10 shrink-0 gap-2 whitespace-nowrap px-4 text-sm font-medium",
                 primary && "droplet-primary", active && (inBar ? "liquid-active" : "droplet-active"), className);
  if (href) {
    const internal = href.startsWith("/");
    return internal
      ? <Link href={href} className={cls} onPointerDown={add} aria-label={label} aria-current={active ? "page" : undefined}>{layer}{children}</Link>
      : <a href={href} className={cls} onPointerDown={add} aria-label={label} aria-current={active ? "page" : undefined}>{layer}{children}</a>;
  }
  return <button type="button" className={cls} onPointerDown={add} onClick={onClick} aria-label={label}>{layer}{children}</button>;
}

/** Light / dark switch as a round droplet. */
export function ThemeDroplet({ className, inBar }: { className?: string; inBar?: boolean }) {
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- the theme is only known after hydration
  useEffect(() => setMounted(true), []);
  const dark = mounted && resolvedTheme === "dark";
  return (
    <Droplet onClick={() => setTheme(dark ? "light" : "dark")} label={dark ? "Switch to light mode" : "Switch to dark mode"} inBar={inBar} className={cn("w-10 justify-center px-0", className)}>
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </Droplet>
  );
}

/** Floating glass cards instead of a header bar. */
export function TopCards() {
  const auth = useAuthHref();
  return (
    <nav aria-label="Main" className="pointer-events-none fixed inset-x-0 top-0 z-40 flex items-start justify-between gap-2 p-3 md:p-5">
      <Droplet href="/" label="Cherry home" className="pointer-events-auto h-11 px-4"><Logo className="text-lg" /></Droplet>
      <div className="pointer-events-auto flex items-center gap-2">
        <Droplet href="#seed" className="hidden md:inline-flex">How it works</Droplet>
        <ThemeDroplet />
        <Droplet href="/login">Sign in</Droplet>
        <Droplet href={auth} primary className="hidden sm:inline-flex">Audit your product</Droplet>
      </div>
    </nav>
  );
}
