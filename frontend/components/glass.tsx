import { cn } from "@/lib/utils";

/**
 * One glass surface. `blur` = frosted panel (backdrop-filter; use for a few top-level panels only).
 * Default = dense glass (translucent, no blur) for data, so tables and numbers stay crisp.
 * Tokens live in globals.css: --glass-bg, --glass-bg-dense, --glass-border, --glass-blur, --glass-shadow.
 */
export function GlassCard({ blur = false, lift = false, className, ...props }:
  React.ComponentProps<"div"> & { blur?: boolean; lift?: boolean }) {
  return (
    <div className={cn("rounded-xl border border-border", blur ? "glass rise-in" : "glass-card", lift && "lift", className)} {...props} />
  );
}
