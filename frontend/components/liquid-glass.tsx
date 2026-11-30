"use client";

import { useEffect } from "react";

/**
 * SVG filters for liquid-glass edge refraction, used by `.glass-liquid` and the chrome droplets via
 * `backdrop-filter: url(#cherry-refract)`. Only Chromium renders SVG filters inside backdrop-filter, so the
 * `data-refract` flag (which turns them on in globals.css) is set only there; everywhere else, and for people who
 * ask for reduced transparency, surfaces keep the plain blur.
 *
 * How the filter bends only the rim: a flood the size of the surface is eroded and blurred into a soft inset
 * rectangle; its horizontal/vertical slope (feConvolveMatrix) is 0 in the middle and rises at the edges, and that
 * slope drives feDisplacementMap. The middle of the backdrop is untouched, the rim is pulled inwards like the
 * edge of a thick lens.
 */
function RimRefraction({ id, inset, soft, scale }: { id: string; inset: number; soft: number; scale: number }) {
  return (
    <filter id={id} x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
      <feFlood floodColor="#fff" result="full" />
      <feMorphology in="full" operator="erode" radius={inset} result="inner" />
      <feGaussianBlur in="inner" stdDeviation={soft} result="soft" />
      {/* alpha -> grey, so the slope can be read from the colour channels */}
      <feColorMatrix in="soft" type="matrix" values="0 0 0 1 0  0 0 0 1 0  0 0 0 1 0  0 0 0 0 1" result="grey" />
      <feConvolveMatrix in="grey" order="3 1" kernelMatrix="1 0 -1" divisor="0.3" bias="0.5" edgeMode="duplicate" preserveAlpha="true" result="dx" />
      <feConvolveMatrix in="grey" order="1 3" kernelMatrix="1 0 -1" divisor="0.3" bias="0.5" edgeMode="duplicate" preserveAlpha="true" result="dy" />
      <feColorMatrix in="dx" type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0 1" result="mx" />
      <feColorMatrix in="dy" type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 0 1" result="my" />
      <feComposite in="mx" in2="my" operator="arithmetic" k1="0" k2="1" k3="1" k4="0" result="map" />
      <feDisplacementMap in="SourceGraphic" in2="map" scale={scale} xChannelSelector="R" yChannelSelector="G" />
    </filter>
  );
}

export function LiquidGlassFilters() {
  useEffect(() => {
    const brands = (navigator as Navigator & { userAgentData?: { brands?: { brand: string }[] } }).userAgentData?.brands ?? [];
    const chromium = brands.some((b) => b.brand === "Chromium");
    const calm = window.matchMedia("(prefers-reduced-transparency: reduce)").matches;
    if (chromium && !calm) document.documentElement.dataset.refract = "";
    return () => { delete document.documentElement.dataset.refract; };
  }, []);
  return (
    <svg aria-hidden width="0" height="0" style={{ position: "absolute", width: 0, height: 0, overflow: "hidden" }}>
      <defs>
        <RimRefraction id="cherry-refract" inset={14} soft={8} scale={22} />
        <RimRefraction id="cherry-refract-sm" inset={5} soft={3} scale={10} />
      </defs>
    </svg>
  );
}
