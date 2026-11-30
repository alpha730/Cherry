/** Cherry Score colour scale (presentation only; the score itself comes from the backend). */
export function scoreTone(score: number | null | undefined): { text: string; bg: string; label: string } {
  if (score === null || score === undefined) return { text: "text-muted-foreground", bg: "bg-muted", label: "Not scored yet" };
  if (score >= 60) return { text: "text-success", bg: "bg-success-bg", label: "Often picked" };
  if (score >= 30) return { text: "text-warning", bg: "bg-warning-bg", label: "Sometimes picked" };
  return { text: "text-primary", bg: "bg-accent", label: "Rarely picked" };
}
