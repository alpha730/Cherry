/*
 * Scroll → scene math adapted from "Florilegium" (Botanical 3D Flower Landing Page) by Kedhareswer Naidu,
 * 21st.dev community template, MIT License, Copyright (c) 2026 Kedhareswer Naidu.
 * https://21st.dev/community/templates/botanical-3d-flower-landing-page
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
 * documentation files (the "Software"), to deal in the Software without restriction, including without limitation
 * the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
 * to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above
 * copyright notice and this permission notice shall be included in all copies or substantial portions of the
 * Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
 */

export const clamp01 = (x: number) => (x <= 0 ? 0 : x > 1 ? 1 : x);
export const easeInOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
/** Smoothstep of x between a and b. */
export const sm = (a: number, b: number, x: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

/** A raw scene position 0..n-1 → one that holds still around each integer (each stage rests while read). */
export const hold = (t: number, n: number, h: number) => {
  if (n <= 1) return 0;
  const i = Math.min(Math.floor(t), n - 2);
  const half = h / 2;
  // Cherry: smootherstep instead of a cubic ease, so transitions have a gentle, even slope
  const x = clamp01((t - i - half) / (1 - 2 * half));
  return i + x * x * x * (x * (x * 6 - 15) + 10);
};

/** Where the viewport centre sits among the stage centres, as a continuous 0..n-1 (Cherry: per-article, any height). */
export const rawStage = (centres: number[], viewportCentre: number) => {
  const n = centres.length;
  if (!n) return 0;
  if (viewportCentre <= centres[0]) return 0;
  for (let i = 0; i < n - 1; i++) {
    if (viewportCentre <= centres[i + 1]) return i + (viewportCentre - centres[i]) / Math.max(1, centres[i + 1] - centres[i]);
  }
  // past the last stage: keep counting (the hold() clamps the shape; the "ship out" uses this overshoot)
  const spacing = n > 1 ? Math.max(1, centres[n - 1] - centres[n - 2]) : 1;
  return n - 1 + (viewportCentre - centres[n - 1]) / spacing;
};

/** Piecewise-linear lookup of per-stage keyframes at a continuous stage c. */
export const keyframe = (values: number[], c: number) => {
  const i = Math.max(0, Math.min(values.length - 2, Math.floor(c)));
  return lerp(values[i], values[i + 1], clamp01(c - i));
};
