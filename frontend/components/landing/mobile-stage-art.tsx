"use client";

import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { StageArt } from "./stage-art";

/**
 * Phones (no WebGL): the stage picture plays its CSS animation the first time it scrolls into view, so the cherry
 * grows stage by stage as you scroll (seed → sprout → blossom → fruit → ripe cherry → crate). Looping touches pause
 * off screen. Server HTML and prefers-reduced-motion show the finished static picture.
 */
export function MobileStageArt({ stage, className, svgClassName }: { stage: number; className?: string; svgClassName?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [play, setPlay] = useState<"idle" | "false" | "true">("idle");
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver(([e]) => {
      setVisible(e.isIntersecting);
      setPlay((p) => (p === "true" ? p : e.isIntersecting ? "true" : "false"));
    }, { threshold: 0.3 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <div ref={ref} className={className} data-play={play === "idle" ? undefined : play} data-visible={play === "idle" ? undefined : String(visible)}>
      <StageArt stage={stage} className={cn("h-auto w-full text-foreground", svgClassName)} />
    </div>
  );
}
