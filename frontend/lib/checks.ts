import type { ListingChecks } from "@/lib/types";

export type Tone = "good" | "warn" | "bad";
export interface Chip {
  label: string;
  value: string;
  tone: Tone;
}

/**
 * Presentation rules for the listing-check chips. The VALUES come from the live snapshot
 * (backend ListingChecks); only the green/amber/red colouring is decided here.
 * Amazon.in title limit is 200 characters; 5 bullet slots exist on a detail page.
 */
export function checkChips(c: ListingChecks): Chip[] {
  const chips: Chip[] = [
    {
      label: "Title",
      value: `${c.title_length} chars`,
      tone: c.title_length > 200 ? "bad" : c.title_length < 60 ? "warn" : "good",
    },
    { label: "Bullets", value: String(c.bullet_count), tone: c.bullet_count >= 5 ? "good" : c.bullet_count >= 3 ? "warn" : "bad" },
    { label: "Images", value: String(c.image_count), tone: c.image_count >= 7 ? "good" : c.image_count >= 4 ? "warn" : "bad" },
    { label: "A+ content", value: c.has_aplus ? "Yes" : "No", tone: c.has_aplus ? "good" : "warn" },
  ];
  if (c.price_vs_median_pct !== null && c.price_vs_median_pct !== undefined) {
    const p = c.price_vs_median_pct;
    chips.push({
      label: "Price vs median",
      value: `${p > 0 ? "+" : ""}${p}%`,
      tone: p <= 0 ? "good" : p <= 10 ? "warn" : "bad",
    });
  }
  return chips;
}

export const toneClass: Record<Tone, string> = {
  good: "bg-success-bg text-success border-success/20",
  warn: "bg-warning-bg text-warning border-warning/20",
  bad: "bg-accent text-accent-foreground border-primary/20",
};

export function inr(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : `₹${v.toLocaleString("en-IN")}`;
}
