"use client";

import { useEffect, useRef } from "react";
import { clamp01, hold, lerp, rawStage, sm } from "./scroll-math";

/**
 * Phones: one continuous cherry that grows with the scroll position (no WebGL).
 * seed → cracks, roots, sprout → leaves, blossom with buyers circling → petals fall, fruit sets and ripens
 * (green → yellow → red) with a shine sweep → the plant falls away inside a glow ring → the cherries drop into a
 * crate, the lid closes, the crate ships out.
 *
 * The cherry lives in a sticky liquid-glass window under the nav; the text scrolls beneath it, so the growth is
 * always in view. Each stage rests while its text is read and changes between stages.
 * Every part is its own layer (a full-size SVG over one 240×240 box) moved ONLY with transform and opacity, so the
 * browser composites them on the GPU. One scroll value drives all of them: the same stage maths as the desktop 3D
 * scene (rawStage over the story's [data-stage] sections), lightly smoothed. True SVG path morphing is not used: it
 * animates the `d` attribute (main-thread layout and paint, and Safari cannot animate it in CSS), so the "morph" is
 * done with overlapping layers that scale, rotate, slide and cross-fade.
 * prefers-reduced-motion: this layer is hidden and each stage shows its static picture instead (see page.tsx).
 * Illustration only: no audit data.
 */

type Pose = { t?: string; o?: number };
const STEM = "#4d7c0f";
const LEAF = "#65a30d";
const SEED = "#9a6b4a";
const SEED_D = "#7a4f33";
const WOOD = "#c9a47e";
const WOOD_D = "#a47c56";
const GREY = "#a8a29e";
const origin = (x: number, y: number) => `${(x / 2.4).toFixed(3)}% ${(y / 2.4).toFixed(3)}%`;
const f = (n: number) => Number(n.toFixed(3));

// falling petals: start on the open blossom, drift down and spin away
const PETALS = Array.from({ length: 5 }, (_, i) => {
  const a = (i * 72 * Math.PI) / 180;
  return { i, x: 120 + Math.sin(a) * 18, y: 70 - Math.cos(a) * 18, rot: i * 72, dx: [-16, 12, -7, 18, -20][i], spin: 160 + i * 45 };
});
const BUYERS = Array.from({ length: 8 }, (_, i) => {
  const a = (i / 8) * Math.PI * 2 - Math.PI / 2;
  return { x: 120 + Math.cos(a) * 66, y: 80 + Math.sin(a) * 66 };
});

/** The whole scene at scroll position c (0 = hero, 1..6 = the six stages, >6 = scrolled past Shipped). */
export function pose(c: number): Record<string, Pose> {
  const land = sm(0.1, 1, c);
  const crack = sm(1.05, 1.6, c);
  const seedGone = sm(1.6, 2.2, c);
  const plantOut = sm(4.55, 4.95, c);
  const grow = sm(1.5, 2.8, c);
  const leafA = sm(1.95, 2.65, c);
  const leafB = sm(2.25, 2.95, c);
  const bloom = sm(2.6, 3.2, c);
  const bloomOff = sm(3.3, 3.6, c);
  const fall = clamp01((c - 3.3) / 0.62);
  const set = sm(3.45, 4.1, c);
  const yellow = sm(4.15, 4.35, c) * (1 - sm(4.45, 4.65, c));
  const red = sm(4.4, 4.7, c);
  const halo = sm(4.55, 4.9, c) * (1 - sm(5.2, 5.45, c));
  const crateIn = sm(5.1, 5.45, c);
  const drop = sm(5.3, 5.65, c);
  const lid = sm(5.6, 5.95, c);
  const ship = sm(6.45, 7.1, c);
  const buyers = sm(2.6, 2.95, c) * (1 - sm(4.2, 4.5, c));
  const lit = sm(3.55, 3.95, c);
  const shipX = `translateX(${f(ship * 130)}%)`;
  const fruitT = `${shipX} translateY(${f(drop * 26)}%) scale(${f(lerp(lerp(0.2, 1, set), 0.78, drop))})`;
  const crateT = `${shipX} translateY(${f((1 - crateIn) * 60)}%)`;
  const out: Record<string, Pose> = {
    glowA: { t: `translate3d(0, ${f(-c * 14)}px, 0) scale(${f(1 + 0.05 * c)})`, o: f(0.55 + 0.3 * sm(4.4, 5, c)) },
    glowB: { t: `translate3d(0, ${f(-c * 30)}px, 0)`, o: f(0.35 + 0.25 * sm(2.5, 3.2, c)) },
    decoL: { t: `translate3d(0, ${f(-c * 38)}px, 0) rotate(${f(c * 6)}deg)` },
    decoR: { t: `translate3d(0, ${f(-c * 22)}px, 0) rotate(${f(-c * 5)}deg)` },
    soil: { t: `translateY(${f(plantOut * 8)}%)`, o: f(sm(0.5, 1, c) * (1 - plantOut)) },
    roots: { t: `scaleY(${f(sm(1.2, 2.0, c))})`, o: f((c > 1.15 ? 1 : 0) * (1 - plantOut)) },
    seedL: { t: `translateY(${f(lerp(-31.7, 0, land))}%) scale(${f(lerp(1.7, 1, land))}) rotate(${f(-28 * crack)}deg)`, o: f(1 - seedGone) },
    seedR: { t: `translateY(${f(lerp(-31.7, 0, land))}%) scale(${f(lerp(1.7, 1, land))}) rotate(${f(28 * crack)}deg)`, o: f(1 - seedGone) },
    stem: { t: `scaleY(${f(grow)})`, o: f((grow > 0.001 ? 1 : 0) * (1 - plantOut)) },
    leafA: { t: `scale(${f(leafA)}) rotate(${f(lerp(-50, 0, leafA))}deg)`, o: f(1 - plantOut) },
    leafB: { t: `scale(${f(leafB)}) rotate(${f(lerp(50, 0, leafB))}deg)`, o: f(1 - plantOut) },
    bloom: { t: `scale(${f(bloom * (1 - 0.3 * bloomOff))}) rotate(${f(lerp(-70, 0, bloom))}deg)`, o: f(1 - bloomOff) },
    buyers: { t: `rotate(${f(c * 140)}deg)`, o: f(buyers) },
    buyersLit: { t: `rotate(${f(c * 140)}deg)`, o: f(buyers * lit) },
    fruitG: { t: fruitT, o: f(sm(3.45, 3.6, c) * (1 - ship)) },
    fruitY: { t: fruitT, o: f(yellow * (1 - ship)) },
    fruitR: { t: fruitT, o: f(red * (1 - ship)) },
    shine: { t: fruitT, o: f(sm(4.55, 4.85, c) * (1 - drop)) },
    halo: { t: `scale(${f(lerp(0.7, 1, halo))}) rotate(${f(c * 30)}deg)`, o: f(halo) },
    crateBack: { t: crateT, o: f(crateIn * (1 - ship)) },
    crateFront: { t: crateT, o: f(crateIn * (1 - ship)) },
    lid: { t: `${crateT} rotate(${f(lerp(-115, 0, lid))}deg)`, o: f(crateIn * (1 - ship)) },
    speed: { t: `translateX(${f(-ship * 20)}%)`, o: f(sm(6.3, 6.6, c) * (1 - sm(7.0, 7.3, c))) },
  };
  for (const p of PETALS) {
    out[`petal${p.i}`] = {
      t: `translate(${f(p.dx * fall)}%, ${f(fall * 75)}%) rotate(${f(fall * p.spin)}deg)`,
      o: f(c < 3.3 ? 0 : 1 - fall),
    };
  }
  return out;
}

const START = pose(0);
const style = (key: string, ox: number, oy: number) => ({
  transform: START[key]?.t, opacity: START[key]?.o, transformOrigin: origin(ox, oy),
});
function Layer({ k, ox = 120, oy = 120, children }: { k: string; ox?: number; oy?: number; children: React.ReactNode }) {
  return <svg data-part={k} viewBox="0 0 240 240" className="absolute inset-0 h-full w-full overflow-visible will-change-transform" style={style(k, ox, oy)} aria-hidden>{children}</svg>;
}
const Fruit = ({ fill }: { fill: string }) => (
  <g>
    <path d="M120 72 C112 92 102 106 98 114 M120 72 C130 90 138 100 142 108" fill="none" stroke={STEM} strokeWidth="3.5" strokeLinecap="round" />
    <circle cx="98" cy="128" r="16" fill={fill} />
    <circle cx="142" cy="122" r="16" fill={fill} />
  </g>
);

export function MobilePlant({ className = "" }: { className?: string }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = box.current;
    if (!root || window.matchMedia("(prefers-reduced-motion: reduce)").matches || window.matchMedia("(min-width: 768px)").matches) return;
    const story = root.closest<HTMLElement>("[data-story]");
    if (!story) return;
    const articles = Array.from(story.querySelectorAll<HTMLElement>("[data-stage]"));
    const parts = Array.from(root.querySelectorAll<HTMLElement | SVGElement>("[data-part]")).map((el) => [el.dataset.part!, el] as const);
    // the stage "reading line": the middle of the space under the cherry window
    const line = () => (root.getBoundingClientRect().bottom + window.innerHeight) / 2;
    // at the very top the hero counts as stage 0 exactly (the seed waits in front of the wordmark)
    const hero = articles[0];
    const heroOffset = hero ? Math.max(0, line() - (hero.getBoundingClientRect().top + window.scrollY + hero.offsetHeight / 2)) : 0;
    let target = 0, cur = -1, frame = 0;
    const apply = (c: number) => {
      const p = pose(c);
      for (const [k, el] of parts) {
        const v = p[k];
        if (!v) continue;
        if (v.t !== undefined) el.style.transform = v.t;
        if (v.o !== undefined) el.style.opacity = String(v.o);
      }
    };
    const tick = () => {
      frame = 0;
      const centres = articles.map((a) => { const r = a.getBoundingClientRect(); return r.top + r.height / 2; });
      centres[0] += heroOffset;
      const raw = rawStage(centres, line());
      target = raw > articles.length - 1 ? raw : hold(raw, articles.length, 0.3); // rest while a stage is read
      cur = cur < 0 ? target : cur + (target - cur) * 0.22; // light smoothing: follows the finger, no jitter
      if (Math.abs(target - cur) < 0.0008) cur = target;
      apply(cur);
      if (cur !== target) frame = requestAnimationFrame(tick);
    };
    const kick = () => { if (!frame) frame = requestAnimationFrame(tick); };
    // each stage's glass card floats up when it arrives
    const io = new IntersectionObserver((es) => es.forEach((e) => { (e.target as HTMLElement).dataset.in = String(e.isIntersecting); }), { threshold: 0.12 });
    articles.filter((a) => a.hasAttribute("data-card-stage")).forEach((a) => io.observe(a));
    kick();
    window.addEventListener("scroll", kick, { passive: true });
    window.addEventListener("resize", kick);
    return () => {
      io.disconnect();
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener("scroll", kick);
      window.removeEventListener("resize", kick);
    };
  }, []);

  return (
    <div ref={box} className={className} aria-hidden>
      {/* the window: liquid glass, the page scrolls beneath it */}
      {/* depth: glow blobs and big soft leaves drift at different speeds than the plant */}
      <div data-part="glowA" className="absolute left-1/2 -top-[20%] size-[120vw] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgb(255_236_200/0.55),transparent)] will-change-transform dark:bg-[radial-gradient(closest-side,rgb(251_113_133/0.28),transparent)]" style={{ transform: START.glowA.t, opacity: START.glowA.o }} />
      <div data-part="glowB" className="absolute -right-[20vw] top-[40%] size-[70vw] rounded-full bg-[radial-gradient(closest-side,rgb(255_255_255/0.35),transparent)] will-change-transform dark:bg-[radial-gradient(closest-side,rgb(255_190_205/0.14),transparent)]" style={{ transform: START.glowB.t, opacity: START.glowB.o }} />
      <svg data-part="decoL" viewBox="0 0 100 160" className="absolute -left-10 top-[45%] w-36 opacity-25 will-change-transform" style={{ transform: START.decoL.t }}>
        <path d="M90 150 C20 120 0 60 30 10 C70 40 100 100 90 150Z" fill={LEAF} />
      </svg>
      <svg data-part="decoR" viewBox="0 0 100 160" className="absolute -right-8 top-[8%] w-24 opacity-20 will-change-transform" style={{ transform: START.decoR.t }}>
        <path d="M10 150 C80 120 100 60 70 10 C30 40 0 100 10 150Z" fill={LEAF} />
      </svg>

      {/* the plant: one 240×240 box, every part a GPU layer */}
      {/* the nav pills float over the top 76 px of the window; the plant sits below them */}
      <div className="absolute inset-x-0 bottom-0 top-[76px]">
      <div className="absolute left-1/2 top-1/2 aspect-square h-[96%] -translate-x-1/2 -translate-y-1/2">
        <svg viewBox="0 0 240 240" className="absolute inset-0 h-full w-full"><ellipse cx="120" cy="228" rx="70" ry="6" fill="currentColor" opacity=".08" /></svg>
        <Layer k="halo" oy={112}>
          <circle cx="120" cy="112" r="60" fill="none" stroke="var(--primary)" strokeOpacity=".25" strokeWidth="14" />
          <circle cx="120" cy="112" r="60" fill="none" stroke="var(--primary)" strokeWidth="3.5" strokeDasharray="300 77" strokeLinecap="round" />
        </Layer>
        <Layer k="roots" ox={120} oy={206}>
          {[-34, -14, 12, 32].map((dx) => (
            <path key={dx} d={`M120 206 C${120 + dx * 0.3} 220 ${120 + dx * 0.8} 228 ${120 + dx} 238`} fill="none" stroke={SEED} strokeWidth="2.5" strokeLinecap="round" />
          ))}
        </Layer>
        <Layer k="soil" oy={214}><ellipse cx="120" cy="214" rx="48" ry="11" fill="#7c4a2d" /><ellipse cx="112" cy="210" rx="20" ry="4" fill="#9a6440" opacity=".6" /></Layer>
        <Layer k="stem" ox={120} oy={212}><path d="M120 212 C116 170 125 120 120 70" fill="none" stroke={STEM} strokeWidth="4.5" strokeLinecap="round" /></Layer>
        <Layer k="leafA" ox={119} oy={160}><path d="M119 160 C98 146 82 150 74 160 C90 170 106 170 119 160Z" fill={LEAF} /></Layer>
        <Layer k="leafB" ox={122} oy={128}><path d="M122 128 C142 112 160 114 168 122 C152 134 136 134 122 128Z" fill={LEAF} /></Layer>
        <Layer k="seedL" ox={120} oy={216}><path d="M120 176 A16 20 0 0 0 120 216 Z" fill={SEED} /><ellipse cx="113" cy="190" rx="4" ry="7" fill="#fff" opacity=".25" /></Layer>
        <Layer k="seedR" ox={120} oy={216}><path d="M120 176 A16 20 0 0 1 120 216 Z" fill={SEED_D} /></Layer>
        <Layer k="bloom" ox={120} oy={70}>
          {Array.from({ length: 5 }, (_, i) => (
            <ellipse key={i} cx="120" cy="51" rx="11" ry="19" fill="#ffe4e6" stroke="#fda4af" strokeWidth="1.2" transform={`rotate(${i * 72} 120 70)`} />
          ))}
          <circle cx="120" cy="70" r="7" fill="#facc15" />
        </Layer>
        {PETALS.map((p) => (
          <Layer key={p.i} k={`petal${p.i}`} ox={p.x} oy={p.y}>
            <ellipse cx={p.x} cy={p.y} rx="7" ry="12" fill="#ffe4e6" stroke="#fda4af" strokeWidth="1" transform={`rotate(${p.rot} ${p.x} ${p.y})`} />
          </Layer>
        ))}
        <Layer k="buyers" ox={120} oy={80}>{BUYERS.map((b, i) => <circle key={i} cx={b.x} cy={b.y} r="5" fill={GREY} />)}</Layer>
        <Layer k="buyersLit" ox={120} oy={80}>{BUYERS.slice(0, 3).map((b, i) => <circle key={i} cx={b.x} cy={b.y} r="6.5" fill="var(--primary)" />)}</Layer>
        <Layer k="crateBack" ox={120} oy={190}><rect x="58" y="166" width="124" height="58" rx="3" fill={WOOD_D} /></Layer>
        <Layer k="fruitG" ox={120} oy={72}><Fruit fill="#a3c43a" /></Layer>
        <Layer k="fruitY" ox={120} oy={72}><Fruit fill="#facc15" /></Layer>
        <Layer k="fruitR" ox={120} oy={72}>
          <Fruit fill="var(--primary)" />
          <circle cx="91" cy="121" r="4.5" fill="#fff" opacity=".45" /><circle cx="135" cy="115" r="4.5" fill="#fff" opacity=".45" />
        </Layer>
        <Layer k="shine" ox={120} oy={72}>
          <defs><clipPath id="mp-cherries"><circle cx="98" cy="128" r="16" /><circle cx="142" cy="122" r="16" /></clipPath></defs>
          <g clipPath="url(#mp-cherries)"><rect className="mp-shine" x="60" y="96" width="14" height="60" fill="#fff" opacity=".55" transform="rotate(20 120 125)" /></g>
        </Layer>
        <Layer k="crateFront" ox={120} oy={200}>
          <rect x="58" y="186" width="124" height="38" rx="3" fill={WOOD} />
          <rect x="58" y="203" width="124" height="5" fill={WOOD_D} />
          <rect x="58" y="186" width="9" height="38" fill={WOOD_D} /><rect x="173" y="186" width="9" height="38" fill={WOOD_D} />
        </Layer>
        <Layer k="lid" ox={58} oy={164}><rect x="58" y="158" width="124" height="10" rx="2.5" fill={WOOD} stroke={WOOD_D} strokeWidth="2" /></Layer>
        <Layer k="speed"><path d="M18 180 H44 M10 198 H40 M20 216 H46" stroke="currentColor" strokeOpacity=".35" strokeWidth="3" strokeLinecap="round" /></Layer>
      </div>
      </div>
    </div>
  );
}
