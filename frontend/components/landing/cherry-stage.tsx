"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import type { StageSignal } from "./cherry-canvas";
import { hold, rawStage } from "./scroll-math";
import { LABELS, StageArt } from "./stage-art";

// three.js + react-three-fiber load only on capable desktops, after the page is interactive.
const CherryCanvas = dynamic(() => import("./cherry-canvas"), { ssr: false });

const NAMES = ["Seed", "Roots", "Blossom", "Fruit", "Harvest", "Packed & shipped"];

function canRun3D() {
  try {
    if (!window.matchMedia("(min-width: 768px)").matches) return false;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
    const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
    if ((nav.hardwareConcurrency ?? 8) < 4 || (nav.deviceMemory ?? 8) < 4 || nav.connection?.saveData) return false;
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

/** Sticky visual for the scroll story: the 3D cherry when the device can afford it, else the static pictures. */
export function CherryStage({ found, score }: { found: number; score: number }) {
  const box = useRef<HTMLDivElement>(null);
  const signal = useRef<StageSignal>({ c: 0, raw: 0, px: 0, py: 0 });
  const [three, setThree] = useState(false);
  const [stage, setStage] = useState(0);
  const [onScreen, setOnScreen] = useState(true);

  useEffect(() => {
    if (!canRun3D()) return;
    const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number; cancelIdleCallback?: (id: number) => void };
    if (w.requestIdleCallback) {
      const id = w.requestIdleCallback(() => setThree(true), { timeout: 1500 });
      return () => w.cancelIdleCallback?.(id);
    }
    const t = setTimeout(() => setThree(true), 600);
    return () => clearTimeout(t);
  }, []);

  useEffect(() => {
    const story = box.current?.closest<HTMLElement>("[data-story]");
    if (!story) return;
    const articles = Array.from(story.querySelectorAll<HTMLElement>("[data-stage]"));
    let frame = 0;
    const update = () => {
      frame = 0;
      const centres = articles.map((a) => { const r = a.getBoundingClientRect(); return r.top + r.height / 2; });
      const raw = rawStage(centres, window.innerHeight / 2);
      signal.current.raw = raw;
      signal.current.c = hold(raw, articles.length, 0.08); // short rests: the growth stays visible while scrolling
      const idx = Math.min(articles.length - 1, Math.round(raw));
      setStage((s) => (idx === s ? s : idx));
    };
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update); };
    const onPointer = (e: PointerEvent) => {
      signal.current.px = (e.clientX / window.innerWidth) * 2 - 1;
      signal.current.py = (e.clientY / window.innerHeight) * 2 - 1;
    };
    const io = new IntersectionObserver(([e]) => setOnScreen(e.isIntersecting), { rootMargin: "100px" });
    io.observe(story);
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    window.addEventListener("pointermove", onPointer, { passive: true });
    return () => {
      io.disconnect();
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      window.removeEventListener("pointermove", onPointer);
    };
  }, []);

  const goTo = (i: number) => {
    const el = box.current?.closest("[data-story]")?.querySelectorAll<HTMLElement>("[data-stage]")[i + 1];
    el?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
  };

  const story = stage - 1; // -1 = hero
  return (
    <div ref={box} className="relative h-full w-full">
      {three ? (
        <div className="absolute inset-0"><CherryCanvas signal={signal} found={found} score={score} active={onScreen} /></div>
      ) : (
        <div className={cn("absolute inset-y-0 flex items-center justify-center p-12 transition-[left,right] duration-500",
                           story < 0 ? "inset-x-0" : "left-1/2 right-0")}>
          <StageArt key={stage} stage={Math.max(0, story)} found={found} score={score} className="rise-in h-auto w-full max-w-md text-foreground" />
        </div>
      )}
      <ol className={cn("pointer-events-auto absolute bottom-8 right-6 flex flex-col items-end gap-1.5 text-xs transition-opacity duration-300",
                        story < 0 && "pointer-events-none opacity-0")} aria-label="Story stages">
        {NAMES.map((n, i) => (
          <li key={n}>
            <button type="button" onClick={() => goTo(i)} title={LABELS[i]}
                    className={cn("inline-flex items-center gap-2 rounded-full px-2 py-0.5 transition-colors duration-200",
                      i === story ? "font-medium text-foreground" : "text-muted-foreground hover:text-foreground")}>
              {n}
              <span className={cn("h-px transition-all duration-200", i === story ? "w-6 bg-primary" : "w-3 bg-current")} />
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}
