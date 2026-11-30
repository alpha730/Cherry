export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 font-(family-name:--font-space-grotesk) text-[22px] font-bold tracking-tight ${className}`}>
      <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
        <path d="M13 3c0 5-3 7-6 9M13 3c1 4 4 6 7 8" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="7.5" cy="17" r="5" fill="var(--primary)" />
        <circle cx="19" cy="16" r="5" fill="var(--primary)" />
      </svg>
      cherry
    </span>
  );
}
