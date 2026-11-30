"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

/**
 * "Audit your product": /login, or /products when this browser already holds a Supabase session.
 * Reads the stored session key only (no network, no Supabase client), so the landing page makes zero calls.
 */
export function AuthCta({ className, children }: { className?: string; children: React.ReactNode }) {
  const [href, setHref] = useState("/login");
  useEffect(() => {
    try {
      for (let i = 0; i < localStorage.length; i++) {
        // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is only readable after mount
        if (/^sb-.+-auth-token$/.test(localStorage.key(i) ?? "")) { setHref("/products"); return; }
      }
    } catch { /* storage blocked: keep /login */ }
  }, []);
  return <Link href={href} className={className}>{children}</Link>;
}
