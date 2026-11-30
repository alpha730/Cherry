"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

export function AuditTabs({ id, ready = true }: { id: string; ready?: boolean }) {
  const path = usePathname();
  const tabs = [
    { href: `/audits/${id}`, label: "Live audit" },
    { href: `/audits/${id}/results`, label: "Results" },
    { href: `/audits/${id}/real-ai`, label: "Real AI says" },
    { href: `/audits/${id}/fix`, label: "Fix" },
  ];
  return (
    <nav className="mb-6 flex gap-1 border-b border-border">
      {tabs.map((t, i) => {
        const active = path === t.href;
        const disabled = !ready && i > 0;
        return disabled ? (
          <span key={t.href} className="px-3 py-2 text-sm text-muted-foreground">{t.label}</span>
        ) : (
          <Link key={t.href} href={t.href}
                className={cn("-mb-px border-b-2 px-3 py-2 text-sm", active ? "border-primary font-medium text-foreground" : "border-transparent text-ink-2 hover:text-foreground")}>
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
