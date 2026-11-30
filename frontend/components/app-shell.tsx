"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { Boxes, History, LogOut, ScanSearch } from "lucide-react";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme";
import {
  DropdownMenu,
  DropdownMenuContent,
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
      <aside className="glass sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar px-4 py-5 md:flex">
        <Link href="/products" className="px-2"><Logo /></Link>
        <nav className="mt-8 flex flex-col gap-1">
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <Link key={href} href={href}
                    className={cn("flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition-colors duration-200",
                      active ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground"
                             : "text-ink-2 hover:bg-muted hover:text-foreground")}>
                <Icon className="size-4" /> {label}
              </Link>
            );
          })}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="glass sticky top-0 z-30 flex h-14 items-center justify-between gap-4 border-b border-border px-4 md:px-8">
          <div className="md:hidden"><Logo /></div>
          <nav className="flex gap-3 text-sm md:hidden">
            {NAV.map(({ href, label }) => (
              <Link key={href} href={href} className={pathname.startsWith(href) ? "font-medium text-primary" : "text-ink-2"}>{label}</Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <span className="hidden sm:contents"><ThemeToggle /></span>
            {usage && (
              <span title={`Resets on ${usage.resets_on}`} className={cn("hidden rounded-full border px-2.5 py-1 text-xs sm:inline",
                usage.audits_limit !== null && usage.audits_used >= usage.audits_limit ? "border-primary/30 bg-accent text-accent-foreground" : "border-border text-ink-2")}>
                {usage.audits_limit === null ? `${usage.audits_used} audits this month` : `${usage.audits_used} / ${usage.audits_limit} audits this month`}
              </span>
            )}
            <DropdownMenu>
              <DropdownMenuTrigger className="flex items-center gap-2 rounded-full border border-border bg-background/60 py-1 pl-1 pr-3 text-sm transition-colors duration-200 hover:bg-muted">
                <span className="flex size-7 items-center justify-center rounded-full bg-accent font-medium text-accent-foreground">
                  {email.slice(0, 1).toUpperCase()}
                </span>
                <span className="hidden max-w-48 truncate sm:inline">{email}</span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="truncate">{email}</DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={async () => { await supabase().auth.signOut(); router.replace("/login"); }}>
                  <LogOut className="size-4" /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <main className="flex-1 px-4 py-8 md:px-8">{children}</main>
      </div>
    </div>
  );
}
