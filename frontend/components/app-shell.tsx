"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { Boxes, History, LogOut, ScanSearch } from "lucide-react";
import { Logo } from "@/components/logo";
import { Droplet, ThemeDroplet } from "@/components/landing/droplets";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import type { UsageOut } from "@/lib/types";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/products", label: "Products", icon: Boxes },
  { href: "/audits", label: "Audits", icon: ScanSearch },
  { href: "/history", label: "History", icon: History },
];

/** Client-side auth guard + app chrome. Unauthenticated visitors are redirected to /login. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [usage, setUsage] = useState<UsageOut | null>(null);

  useEffect(() => {
    const auth = supabase().auth;
    auth.getSession().then(({ data }) => setSession(data.session));
    const { data: sub } = auth.onAuthStateChange((_e, s) => setSession(s));
    return () => sub.subscription.unsubscribe();
  }, []);

  useEffect(() => {
    if (session === null) router.replace("/login");
  }, [session, router]);

  useEffect(() => {
    if (!session) return;
    let live = true;
    api<UsageOut>("/usage").then((u) => live && setUsage(u)).catch(() => undefined);
    return () => { live = false; };
  }, [session, pathname]);

  if (!session) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Skeleton className="h-6 w-40" />
      </div>
    );
  }

  const email = session.user.email ?? "";

  return (
    <div className="flex min-h-screen">
      {/* desktop: a column of floating droplet cards instead of a sidebar panel */}
      {/* desktop sidebar: one liquid-glass container (the tab bar's recipe), the selected link is the glowing pill */}
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 p-4 md:block">
        <div className="glass-liquid flex h-full flex-col gap-1 rounded-2xl border border-border p-2">
          <Droplet href="/products" label="Cherry home" inBar className="h-12 self-start px-3"><Logo className="text-lg" /></Droplet>
          <nav className="mt-4 flex flex-col gap-1">
            {NAV.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(`${href}/`);
              return (
                <Droplet key={href} href={href} active={active} inBar className="h-11 justify-start gap-3 px-3 text-[15px]">
                  <Icon className="size-4" /> {label}
                </Droplet>
              );
            })}
          </nav>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="relative z-30 px-3 pb-1 pt-3 md:px-8 md:pt-4">
          {/* top bar: the same liquid container; counter, theme toggle and account are items in it */}
          <div className="glass-liquid flex flex-wrap items-center gap-1 rounded-2xl border border-border p-1.5">
          <Droplet href="/products" label="Cherry home" inBar className="h-10 px-3 md:hidden"><Logo className="text-lg" /></Droplet>
          <div className="ml-auto flex items-center gap-1">
            {usage && (
              <span title={`Resets on ${usage.resets_on}`} className={cn("liquid-item hidden h-9 items-center rounded-xl px-3 text-xs sm:inline-flex",
                usage.audits_limit !== null && usage.audits_used >= usage.audits_limit ? "text-accent-foreground" : "text-ink-2")}>
                {usage.audits_limit === null ? `${usage.audits_used} audits this month` : `${usage.audits_used} / ${usage.audits_limit} audits this month`}
              </span>
            )}
            <ThemeDroplet inBar className="hidden sm:inline-flex" />
            <DropdownMenu>
              <DropdownMenuTrigger className="liquid-item inline-flex h-10 items-center gap-2 rounded-xl pl-1.5 pr-3 text-sm">
                <span className="flex size-7 items-center justify-center rounded-full bg-primary font-medium text-primary-foreground">
                  {email.slice(0, 1).toUpperCase()}
                </span>
                <span className="hidden max-w-48 truncate sm:inline">{email}</span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                {/* a group label must sit inside a group (Base UI error #31 otherwise: opening the menu crashed the page) */}
                <DropdownMenuGroup>
                  <DropdownMenuLabel className="truncate">{email}</DropdownMenuLabel>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={async () => { await supabase().auth.signOut(); router.replace("/login"); }}>
                  <LogOut className="size-4" /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          {/* phone: the section links as a scrollable row inside the bar */}
          <nav className="flex w-full gap-1 overflow-x-auto md:hidden">
            {NAV.map(({ href, label }) => (
              <Droplet key={href} href={href} inBar active={pathname === href || pathname.startsWith(`${href}/`)} className="h-9 px-3.5">{label}</Droplet>
            ))}
          </nav>
          </div>
        </header>
        <main className="flex-1 px-4 py-8 md:px-8">{children}</main>
      </div>
    </div>
  );
}
