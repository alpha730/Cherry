/* eslint-disable @next/next/no-img-element -- Amazon CDN images, shown as-is from the live snapshot */
import { Star } from "lucide-react";
import { checkChips, inr, toneClass } from "@/lib/checks";
import type { ListingChecks, ProductSnapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

export function ProductCard({ snapshot: p, checks, footer, compact = false }: {
  snapshot: ProductSnapshot;
  checks?: ListingChecks | null;
  footer?: React.ReactNode;
  compact?: boolean;
}) {
  const image = p.main_image ?? p.images?.[0];
  return (
    <div className="lift rounded-xl border border-border glass-card p-4">
      <div className="flex gap-4">
        <div className={cn("flex shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-white",
                           compact ? "size-16" : "size-24")}>
          {image ? <img src={image} alt="" className="max-h-full max-w-full object-contain" /> :
            <span className="text-xs text-muted-foreground">No image</span>}
        </div>
        <div className="min-w-0 flex-1">
          <p className={cn("font-medium leading-snug", compact ? "line-clamp-1 text-sm" : "line-clamp-2")}>{p.title}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
            <span className="font-heading text-base font-semibold text-foreground">{inr(p.price)}</span>
            {p.rating !== null && p.rating !== undefined && (
              <span className="inline-flex items-center gap-1">
                <Star className="size-3.5 fill-warning text-warning" /> {p.rating}
                {p.review_count !== null && p.review_count !== undefined && (
                  <span className="text-muted-foreground">({p.review_count.toLocaleString("en-IN")} reviews)</span>
                )}
              </span>
            )}
            <span className="text-muted-foreground">ASIN {p.asin}</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {p.badges.amazons_choice && <Badge>Amazon&apos;s Choice</Badge>}
            {p.brand && <Badge muted>{p.brand}</Badge>}
            {p.number_of_people_bought && <Badge muted>{p.number_of_people_bought}</Badge>}
          </div>
        </div>
      </div>
      {checks && !compact && (
        <div className="mt-4 flex flex-wrap gap-2">
          {checkChips(checks).map((c) => (
            <span key={c.label} className={cn("rounded-full border px-2.5 py-1 text-xs font-medium", toneClass[c.tone])}>
              {c.label}: {c.value}
            </span>
          ))}
        </div>
      )}
      {footer && <div className="mt-4">{footer}</div>}
    </div>
  );
}

function Badge({ children, muted = false }: { children: React.ReactNode; muted?: boolean }) {
  return (
    <span className={cn("rounded-md px-2 py-0.5 text-xs",
                        muted ? "bg-muted text-ink-2" : "bg-[#1C1917] text-white")}>
      {children}
    </span>
  );
}
