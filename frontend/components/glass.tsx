import { cn } from "@/lib/utils";

/**
 * One glass surface (liquid glass). Pick by what the surface holds:
 * - default: dense glass (translucent, no blur) for data, so tables and numbers stay crisp.
 * - `blur`: frosted panel (backdrop-filter), for a few top-level panels only.
 * - `liquid`: frosted + edge refraction, for large static hero surfaces only (never inside lists or tables).
 * Tokens live in globals.css: --glass-bg, --glass-bg-dense, --glass-tint, --glass-highlight, --glass-edge,
 * --glass-glow, --glass-blur, --glass-shadow.
 */
export function GlassCard({ blur = false, liquid = false, lift = false, className, ...props }:
  React.ComponentProps<"div"> & { blur?: boolean; liquid?: boolean; lift?: boolean }) {
  return (
    <div className={cn("rounded-xl border border-border", liquid ? "glass-liquid rise-in" : blur ? "glass rise-in" : "glass-card",
                       lift && "lift", className)} {...props} />
  );
}
