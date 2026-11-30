"use client";

/**
 * The 3D cherry (react-three-fiber, procedural: no model or texture files to download).
 * One object that never cuts, after the Florilegium template: the whole life of a cherry follows the scroll.
 *   c 0  hero: a cherry pit floating in front of the wordmark
 *   c 1  planted: the pit settles into a clump of soil
 *   c 2  the shell cracks, roots reach down, a sprout rises with two seed leaves
 *   c 3  the stem climbs, true leaves unfurl, a bud swells and opens into the blossom (8 AI buyers arrive)
 *   c 4  petals drift away, tiny green fruit set and swell, ripening green → yellow → red (found buyers turn red)
 *   c 5  harvest: the plant falls away, the ripe pair glows inside the Cherry Score ring
 *   c 6  packed into a crate, then shipped out
 * Ambient feel: warm studio image lighting, a golden glow behind the plant, drifting pollen and soft light shafts.
 * The scroll position arrives through a ref and is damped per frame; nothing re-renders React per frame.
 */
import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { keyframe, lerp, sm } from "./scroll-math";

export type StageSignal = { c: number; raw: number; px: number; py: number };

const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
const COL = {
  pit: new THREE.Color("#a9774e"),
  pitLight: new THREE.Color("#c9996c"),
  root: new THREE.Color("#c9a77c"),
  sprout: new THREE.Color("#c8dc8c"),
  stem: new THREE.Color("#5b7a2a"),
  cotyledon: new THREE.Color("#93bf45"),
  leaf: new THREE.Color("#4f8a1f"),
  vein: new THREE.Color("#a7cf62"),
  sepal: new THREE.Color("#6f9a2c"),
  petal: new THREE.Color("#fff1f3"),
  stamen: new THREE.Color("#f5d36b"),
  unripe: new THREE.Color("#86a632"),
  yellow: new THREE.Color("#e2c241"),
  cherry: new THREE.Color("#8e0a22"),
  ripe: new THREE.Color("#4d0514"),
  buyer: new THREE.Color("#d9cfc4"),
  found: new THREE.Color("#d3123c"),
  wood: new THREE.Color("#d2ad84"),
  woodDark: new THREE.Color("#a9804f"),
};
const SOIL_Y = -0.6; // top of the soil clump
const STEM_BASE = -0.55;
const STEM_LEN = 2.0;
const TOP = V(0, STEM_BASE + STEM_LEN, 0); // where the blossom opens and the cherry pair hangs from
const SPROUT = 0.4; // first height of the sprout (where the seed leaves stay)
const CHERRIES = [V(-0.6, 0.12, 0.16), V(0.62, 0.28, -0.14)];
const CHERRY_TOP = 0.3;

/** Small seeded PRNG (mulberry32): stable values, so rendering stays pure. */
function seeded(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const noise3 = (x: number, y: number, z: number) =>
  0.5 * Math.sin(3.1 * x + 1.3) * Math.sin(3.7 * y + 0.7) * Math.sin(2.9 * z + 2.1) +
  0.25 * Math.sin(7.3 * x + 0.4) * Math.sin(6.1 * z + 1.1) + 0.12 * Math.sin(13.1 * y + 5.3 * x);

/** Tapered tube along points, translated so its first point is the origin (scaling grows it from the base). */
function tubeFrom(points: THREE.Vector3[], radius: number, segments = 32, taper = 0.55, colors?: [THREE.Color, THREE.Color]) {
  const o = points[0];
  const curve = new THREE.CatmullRomCurve3(points.map((p) => p.clone().sub(o)));
  const radialSegs = 12;
  const g = new THREE.TubeGeometry(curve, segments, radius, radialSegs);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const col = colors ? new Float32Array(pos.count * 3) : null;
  const c = new THREE.Vector3(), v = new THREE.Vector3(), cc = new THREE.Color();
  for (let k = 0; k < pos.count; k++) {
    const t = Math.floor(k / (radialSegs + 1)) / segments;
    curve.getPointAt(t, c);
    v.fromBufferAttribute(pos, k).sub(c).multiplyScalar(lerp(1, taper, t)).add(c);
    pos.setXYZ(k, v.x, v.y, v.z);
    if (col && colors) { cc.lerpColors(colors[0], colors[1], sm(0, 0.35, t)); col.set([cc.r, cc.g, cc.b], k * 3); }
  }
  if (col) g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  g.computeVertexNormals();
  return g;
}

function cherryGeometry() {
  const profile = new THREE.SplineCurve([
    new THREE.Vector2(0.0, -0.4), new THREE.Vector2(0.05, -0.395), new THREE.Vector2(0.2, -0.35), new THREE.Vector2(0.34, -0.23),
    new THREE.Vector2(0.42, -0.05), new THREE.Vector2(0.43, 0.1), new THREE.Vector2(0.39, 0.23), new THREE.Vector2(0.29, 0.33),
    new THREE.Vector2(0.16, 0.36), new THREE.Vector2(0.06, 0.33), new THREE.Vector2(0.0, CHERRY_TOP),
  ]).getPoints(64);
  const g = new THREE.LatheGeometry(profile, 96);
  g.computeVertexNormals();
  const pos = g.attributes.position as THREE.BufferAttribute;
  const colors = new Float32Array(pos.count * 3);
  for (let k = 0; k < pos.count; k++) {
    const y = pos.getY(k);
    const shade = 0.72 + 0.28 * sm(-0.42, 0.25, y) - 0.12 * sm(0.28, 0.36, y) * (1 - Math.hypot(pos.getX(k), pos.getZ(k)) / 0.2);
    colors.set([shade, shade, shade], k * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  return g;
}

/** One half of the cherry pit (the two halves split apart when it germinates). */
function pitHalf(phiStart: number) {
  const profile = new THREE.SplineCurve([
    new THREE.Vector2(0, -0.36), new THREE.Vector2(0.12, -0.3), new THREE.Vector2(0.24, -0.12), new THREE.Vector2(0.27, 0.05),
    new THREE.Vector2(0.22, 0.22), new THREE.Vector2(0.1, 0.34), new THREE.Vector2(0, 0.38),
  ]).getPoints(40);
  const g = new THREE.LatheGeometry(profile, 32, phiStart, Math.PI);
  const pos = g.attributes.position as THREE.BufferAttribute;
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), z = pos.getZ(k), y = pos.getY(k);
    const bump = 1 + 0.025 * noise3(x * 4, y * 4, z * 4);
    pos.setXYZ(k, x * 0.82 * bump, y, z * bump);
  }
  g.computeVertexNormals();
  return g;
}

/** Soil clump: a lumpy, flattened ball with colour variation. */
function soilGeometry() {
  const g = new THREE.SphereGeometry(1, 64, 40);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const colors = new Float32Array(pos.count * 3);
  const dark = new THREE.Color("#2e1b0e"), light = new THREE.Color("#6b4527"), c = new THREE.Color();
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), y = pos.getY(k), z = pos.getZ(k);
    const n = noise3(x * 2, y * 2, z * 2);
    const r = 1 + 0.09 * n + 0.03 * Math.sin(19 * x + 11 * z);
    pos.setXYZ(k, x * r * 0.85, Math.min(y * r, 0.82) * 0.4, z * r * 0.85);
    c.lerpColors(dark, light, THREE.MathUtils.clamp(0.45 + n * 0.6 + (y > 0.7 ? 0.15 : 0), 0, 1));
    colors.set([c.r, c.g, c.b], k * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  g.computeVertexNormals();
  return g;
}

function leafGeometry(len = 0.72, width = 0.2, fold = 0.35) {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(len * 0.2, width * 0.75, len * 0.66, width, len, 0);
  s.bezierCurveTo(len * 0.66, -width, len * 0.2, -width * 0.75, 0, 0);
  const g = new THREE.ShapeGeometry(s, 24);
  const pos = g.attributes.position as THREE.BufferAttribute;
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), y = pos.getY(k);
    pos.setZ(k, Math.abs(y) * fold - Math.sin((x / len) * Math.PI) * 0.06 + x * x * 0.18);
  }
  g.computeVertexNormals();
  return g;
}

function petalGeometry(base = "#f9a8c0", tip = "#ffffff") {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.1, 0.12, 0.3, 0.2, 0.42, 0.1);
  s.quadraticCurveTo(0.44, 0.03, 0.39, 0);
  s.quadraticCurveTo(0.44, -0.03, 0.42, -0.1);
  s.bezierCurveTo(0.3, -0.2, 0.1, -0.12, 0, 0);
  const g = new THREE.ShapeGeometry(s, 20);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const colors = new Float32Array(pos.count * 3);
  const a = new THREE.Color(base), b = new THREE.Color(tip), c = new THREE.Color();
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), y = pos.getY(k);
    pos.setZ(k, x * x * 0.55 + y * y * 1.2);
    c.lerpColors(a, b, sm(0.02, 0.22, x));
    colors.set([c.r, c.g, c.b], k * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  g.computeVertexNormals();
  return g;
}

function canvasTexture(w: number, h: number, draw: (x: CanvasRenderingContext2D) => void, srgb = true) {
  const cv = document.createElement("canvas");
  cv.width = w; cv.height = h;
  draw(cv.getContext("2d")!);
  const t = new THREE.CanvasTexture(cv);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
const radialFill = (stops: [number, string][]) => (x: CanvasRenderingContext2D) => {
  const s = x.canvas.width / 2;
  const g = x.createRadialGradient(s, s, 0, s, s, s);
  stops.forEach(([o, c]) => g.addColorStop(o, c));
  x.fillStyle = g; x.fillRect(0, 0, s * 2, s * 2);
};

function addStudio({ gl, scene }: { gl: THREE.WebGLRenderer; scene: THREE.Scene }) {
  const pmrem = new THREE.PMREMGenerator(gl);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.6;
  pmrem.dispose();
}

/** Golden glow, drifting pollen and slow light shafts: the ambient layer. */
function Atmosphere({ signal }: { signal: React.RefObject<StageSignal> }) {
  const glow = useRef<THREE.Sprite>(null!);
  const pollen = useRef<THREE.Points>(null!);
  const shafts = useRef<THREE.Group>(null!);
  const N = 260;
  const data = useMemo(() => {
    const p = new Float32Array(N * 3), speed = new Float32Array(N), phase = new Float32Array(N);
    const rnd = seeded(7);
    for (let i = 0; i < N; i++) {
      p.set([(rnd() - 0.5) * 7, (rnd() - 0.5) * 6, (rnd() - 0.5) * 3.5 - 0.3], i * 3);
      speed[i] = 0.05 + rnd() * 0.12; phase[i] = rnd() * Math.PI * 2;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(p, 3));
    return { geo, speed, phase };
  }, []);
  const tex = useMemo(() => ({
    glow: canvasTexture(256, 256, radialFill([[0, "rgba(255,226,140,0.9)"], [0.35, "rgba(255,196,90,0.35)"], [1, "rgba(255,180,60,0)"]])),
    dot: canvasTexture(64, 64, radialFill([[0, "rgba(255,250,220,1)"], [0.3, "rgba(255,236,170,0.75)"], [1, "rgba(255,220,140,0)"]])),
    shaft: canvasTexture(64, 256, (x) => {
      const g = x.createLinearGradient(0, 0, 64, 0);
      g.addColorStop(0, "rgba(255,230,160,0)"); g.addColorStop(0.5, "rgba(255,236,180,0.55)"); g.addColorStop(1, "rgba(255,230,160,0)");
      x.fillStyle = g; x.fillRect(0, 0, 64, 256);
      const f = x.createLinearGradient(0, 0, 0, 256);
      f.addColorStop(0, "rgba(0,0,0,0)"); f.addColorStop(0.25, "rgba(0,0,0,1)"); f.addColorStop(1, "rgba(0,0,0,0)");
      x.globalCompositeOperation = "destination-in"; x.fillStyle = f; x.fillRect(0, 0, 64, 256);
    }),
  }), []);

  useFrame((state, dt) => {
    const t = state.clock.elapsedTime;
    const { c } = signal.current;
    const target = state.camera.userData.target as THREE.Vector3 | undefined;
    if (target) {
      glow.current.position.set(target.x, target.y + 0.2, -1.6);
      shafts.current.position.set(target.x + 0.6, target.y + 1.2, -2.2);
      pollen.current.position.x = target.x;
    }
    const s = 5.2 + Math.sin(t * 0.6) * 0.15 + sm(2.6, 3.2, c) * 0.8;
    glow.current.scale.set(s, s, 1);
    const after = sm(0.35, 1, c);
    glow.current.material.opacity = 0.75 * after;
    const pos = pollen.current.geometry.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < N; i++) {
      let y = pos.getY(i) + data.speed[i] * Math.min(dt, 0.05);
      if (y > 3) y = -3;
      pos.setY(i, y);
      pos.setX(i, pos.getX(i) + Math.sin(t * 0.5 + data.phase[i]) * 0.0015);
    }
    pos.needsUpdate = true;
    shafts.current.children.forEach((m, i) => {
      ((m as THREE.Mesh).material as THREE.MeshBasicMaterial).opacity = (0.16 + Math.sin(t * 0.35 + i * 1.7) * 0.07) * after;
    });
  });

  return (
    <>
      <sprite ref={glow} renderOrder={-2}>
        <spriteMaterial map={tex.glow} transparent opacity={0.75} depthWrite={false} blending={THREE.AdditiveBlending} />
      </sprite>
      <group ref={shafts} rotation={[0, 0, -0.42]}>
        {[-0.9, 0, 0.8].map((x, i) => (
          <mesh key={i} position={[x, 0, 0]} scale={[0.5 + i * 0.15, 6, 1]} renderOrder={-1}>
            <planeGeometry />
            <meshBasicMaterial map={tex.shaft} transparent depthWrite={false} blending={THREE.AdditiveBlending} />
          </mesh>
        ))}
      </group>
      <points ref={pollen} geometry={data.geo}>
        <pointsMaterial map={tex.dot} size={0.07} sizeAttenuation transparent depthWrite={false} opacity={0.85}
                        blending={THREE.AdditiveBlending} color="#fff1b8" />
      </points>
    </>
  );
}

function Model({ signal, found, score }: { signal: React.RefObject<StageSignal>; found: number; score: number }) {
  const root = useRef<THREE.Group>(null!);
  const plant = useRef<THREE.Group>(null!);
  const plantMats = useRef<THREE.Material[]>([]);
  const pit = useRef<THREE.Group>(null!);
  const halves = useRef<THREE.Group[]>([]);
  const soil = useRef<THREE.Group>(null!);
  const roots = useRef<THREE.Group>(null!);
  const stem = useRef<THREE.Mesh>(null!);
  const cotyledons = useRef<THREE.Group[]>([]);
  const trueLeaves = useRef<THREE.Group[]>([]);
  const blossom = useRef<THREE.Group>(null!);
  const petals = useRef<THREE.Group[]>([]);
  const petalMats = useRef<THREE.MeshPhysicalMaterial[]>([]);
  const sepals = useRef<THREE.Group[]>([]);
  const stamens = useRef<THREE.Group>(null!);
  const fruit = useRef<THREE.Group>(null!);
  const twigLeaf = useRef<THREE.Group>(null!);
  const cherryMats = useRef<THREE.MeshPhysicalMaterial[]>([]);
  const buyers = useRef<THREE.Mesh[]>([]);
  const ring = useRef<THREE.Group>(null!);
  const crate = useRef<THREE.Group>(null!);
  const shadow = useRef<THREE.Mesh>(null!);
  const blossomLight = useRef<THREE.PointLight>(null!);
  const fruitLight = useRef<THREE.PointLight>(null!);
  const smooth = useRef({ c: -1, raw: -1 });
  const target = useMemo(() => new THREE.Vector3(), []);
  const keepMat = (m: THREE.Material | null) => { if (m && !plantMats.current.includes(m)) plantMats.current.push(m); };

  const geo = useMemo(() => {
    const rootTubes = Array.from({ length: 9 }, (_, i) => {
      const a = (i / 9) * Math.PI * 2 + 0.4;
      const r = 0.45 + (i % 3) * 0.16;
      const d = 1.0 + (i % 2) * 0.35;
      return tubeFrom([V(0, 0, 0), V(Math.cos(a) * 0.14, -0.3, Math.sin(a) * 0.14), V(Math.cos(a) * r * 0.65, -d * 0.6, Math.sin(a) * r * 0.65),
        V(Math.cos(a) * r, -d, Math.sin(a) * r), V(Math.cos(a + 0.4) * r * 1.15, -d - 0.25, Math.sin(a + 0.4) * r * 1.15)], 0.03 - (i % 3) * 0.006, 48, 0.12);
    });
    const taproot = tubeFrom([V(0, 0, 0), V(0.04, -0.5, 0.02), V(-0.05, -1.1, 0), V(0.02, -1.6, 0.03)], 0.04, 48, 0.1);
    const stemTube = tubeFrom([V(0, STEM_BASE, 0), V(0.06, 0.1, 0.02), V(-0.04, 0.8, 0), V(0, TOP.y, 0)], 0.05, 64, 0.6, [COL.sprout, COL.stem]);
    const twinStems = CHERRIES.map((c) => tubeFrom([TOP, V(c.x * 0.45, 1.25, c.z * 0.4), V(c.x * 0.9, c.y + 0.75, c.z), V(c.x, c.y + CHERRY_TOP + 0.02, c.z)], 0.024, 40, 0.75));
    const twig = tubeFrom([TOP, V(0.08, 1.75, 0), V(0.22, 2.0, -0.04)], 0.042, 24, 0.5);
    const midrib = tubeFrom([V(0, 0, 0), V(0.3, 0, 0.035), V(0.66, 0, 0.09)], 0.008, 16, 0.3);
    return {
      rootTubes, taproot, stemTube, twinStems, twig, midrib,
      pitA: pitHalf(0), pitB: pitHalf(Math.PI),
      soil: soilGeometry(),
      pebble: new THREE.IcosahedronGeometry(0.05, 2),
      petal: petalGeometry(),
      sepal: petalGeometry("#5f8a24", "#86b23a"),
      cherry: cherryGeometry(),
      buyer: new THREE.SphereGeometry(0.075, 32, 20),
      leaf: leafGeometry(),
      cotyledon: leafGeometry(0.3, 0.13, 0.2),
      stamen: new THREE.CylinderGeometry(0.004, 0.004, 0.16, 6),
      anther: new THREE.SphereGeometry(0.014, 12, 8),
      ringTrack: new THREE.TorusGeometry(1.3, 0.012, 12, 160),
      ringArc: new THREE.TorusGeometry(1.3, 0.045, 20, 96, Math.max(0.04, (Math.min(100, score) / 100) * Math.PI * 2)),
      plane: new THREE.PlaneGeometry(1, 1),
    };
  }, [score]);

  const tex = useMemo(() => {
    const wood = canvasTexture(512, 64, (x) => {
      x.fillStyle = "#d9b58c"; x.fillRect(0, 0, 512, 64);
      const rnd = seeded(11);
      for (let i = 0; i < 46; i++) {
        const y = rnd() * 64;
        x.strokeStyle = `rgba(120, 78, 40, ${0.08 + rnd() * 0.16})`;
        x.lineWidth = 0.6 + rnd() * 1.8;
        x.beginPath(); x.moveTo(0, y);
        for (let px = 0; px <= 512; px += 32) x.lineTo(px, y + Math.sin(px / 60 + i) * 2.5);
        x.stroke();
      }
    });
    wood.anisotropy = 4;
    const shadowTex = canvasTexture(128, 128, radialFill([[0, "rgba(70,35,5,0.55)"], [0.5, "rgba(70,35,5,0.18)"], [1, "rgba(70,35,5,0)"]]), false);
    return { wood, shadow: shadowTex };
  }, []);

  const pebbles = useMemo(() => Array.from({ length: 9 }, (_, i) => {
    const a = i * 2.39, r = 0.25 + (i % 4) * 0.13;
    return { p: [Math.cos(a) * r, SOIL_Y + 0.005 - r * r * 0.12, Math.sin(a) * r] as [number, number, number], s: 0.6 + (i % 3) * 0.35 };
  }), []);

  const crateSlats = useMemo(() => {
    const W = 2.4, D = 1.3, H = 0.72, t = 0.06, gap = 0.08, h = (H - gap) / 2;
    const s: { p: [number, number, number]; g: THREE.BufferGeometry; dark?: boolean }[] = [];
    const box = (w: number, hh: number, d: number) => new RoundedBoxGeometry(w, hh, d, 3, Math.min(w, hh, d) * 0.35);
    s.push({ p: [0, t / 2, 0], g: box(W, t, D), dark: true });
    for (const row of [0, 1]) {
      const y = t + row * (h + gap) + h / 2;
      const long = box(W, h, t), short = box(t, h, D);
      s.push({ p: [0, y, D / 2], g: long }, { p: [0, y, -D / 2], g: long });
      s.push({ p: [W / 2, y, 0], g: short }, { p: [-W / 2, y, 0], g: short });
    }
    const post = box(0.1, H + 0.04, 0.1);
    for (const x of [-W / 2, W / 2]) for (const z of [-D / 2, D / 2]) s.push({ p: [x, H / 2, z], g: post, dark: true });
    return s;
  }, []);

  const stamenSet = useMemo(() => Array.from({ length: 16 }, (_, i) => ({ a: (i / 16) * Math.PI * 2, r: 0.035 + (i % 3) * 0.012, tilt: 0.35 + (i % 4) * 0.08 })), []);

  useFrame((state, dt) => {
    const sig = signal.current;
    const s = smooth.current;
    if (s.c < 0) { s.c = sig.c; s.raw = sig.raw; }
    const k = 1 - Math.exp(-Math.min(dt, 0.05) * 5);
    s.c += (sig.c - s.c) * k;
    s.raw += (sig.raw - s.raw) * k;
    const { c, raw } = s;
    const { px, py } = sig;
    const time = state.clock.elapsedTime;

    // ---- camera: framing per stage; after the hero the plant sits in the right half of the screen
    const cam = state.camera as THREE.PerspectiveCamera;
    const camZ = keyframe([4.4, 4.4, 6.4, 7.6, 6.9, 6.9, 7.4], c);
    const camY = keyframe([-0.3, -0.5, -0.65, 0.4, 0.5, 0.42, 0.22], c);
    const halfW = camZ * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)) * cam.aspect;
    const offset = sm(0.08, 0.85, c) * halfW * 0.5;
    const kc = 1 - Math.exp(-Math.min(dt, 0.05) * 3);
    cam.position.x = lerp(cam.position.x, -offset + px * 0.3, kc);
    cam.position.y = lerp(cam.position.y, camY + 0.25 - py * 0.2, kc);
    cam.position.z = lerp(cam.position.z, camZ, kc);
    target.set(-offset, camY, 0);
    cam.lookAt(target);
    cam.userData.target = target;

    // ---- whole model: idle sway + pointer; at the very end it ships out to the right
    const ship = sm(6.08, 6.5, raw);
    root.current.rotation.y = Math.sin(time * 0.25) * 0.3 + px * 0.35 + ship * 0.5;
    root.current.position.x = ship * 4.8;
    root.current.position.y = Math.sin(time * 0.9) * 0.025 - ship * 0.35;
    root.current.rotation.z = -ship * 0.12;

    // ---- 0 → 1: the pit floats, then is planted into the soil
    const plantIn = sm(0.15, 0.95, c);
    pit.current.position.y = lerp(-0.05 + Math.sin(time * 1.2) * 0.04, STEM_BASE - 0.05, plantIn);
    pit.current.rotation.set(lerp(0.4, 0, plantIn), time * 0.3 * (1 - plantIn) + plantIn * 0.6, lerp(-0.3, 0, plantIn));
    soil.current.scale.setScalar(0.0001 + plantIn);
    soil.current.position.y = lerp(-0.4, 0, plantIn);

    // ---- 1 → 2: the shell cracks, roots grow, a sprout rises with two seed leaves
    const crack = sm(1.0, 1.3, c);
    const shellOff = sm(1.85, 2.3, c);
    halves.current.forEach((h, i) => {
      h.rotation.z = (i ? 1 : -1) * (crack * 0.28 + shellOff * 0.9);
      h.position.x = (i ? -1 : 1) * shellOff * 0.25;
      h.position.y = -shellOff * 0.25;
      h.scale.setScalar(0.0001 + 1 - shellOff);
    });
    pit.current.visible = shellOff < 0.999;
    roots.current.scale.set(0.0001 + sm(1.1, 1.75, c), 0.0001 + sm(1.1, 1.9, c), 0.0001 + sm(1.1, 1.75, c));
    const height = SPROUT * sm(1.4, 1.85, c) + (STEM_LEN - SPROUT) * sm(2.0, 2.55, c);
    stem.current.scale.set(1, 0.0001 + height / STEM_LEN, 1);
    const cotOpen = sm(1.62, 1.98, c), cotWilt = sm(3.3, 3.8, c);
    cotyledons.current.forEach((g, i) => {
      g.scale.setScalar(0.0001 + sm(1.55, 1.8, c) * (1 - cotWilt));
      g.rotation.set(0, i * Math.PI + 0.3, lerp(1.35, 0.12, cotOpen) - cotWilt * 0.7);
    });

    // ---- 2 → 3: true leaves unfurl, a bud forms and opens into the blossom
    trueLeaves.current.forEach((g, i) => {
      const open = sm(2.2 + i * 0.14, 2.6 + i * 0.14, c);
      g.scale.setScalar(0.0001 + open * 0.85);
      g.rotation.z = lerp(1.25, 0.38, open) + Math.sin(time * 0.8 + i) * 0.03;
    });
    const bud = sm(2.42, 2.72, c);
    const bloom = sm(2.7, 2.98, c);
    blossom.current.scale.setScalar(0.0001 + bud * 1.55);
    sepals.current.forEach((g, i) => {
      g.scale.setScalar(0.0001 + bud * 1.55 * (1 - sm(3.4, 3.85, c)));
      g.rotation.set(0, (i / 5) * Math.PI * 2 + Math.PI / 5, lerp(1.45, -0.55, bloom));
    });

    // ---- 3 → 4: petals drift away, fruit set, swell and ripen
    petals.current.forEach((p, i) => {
      const fall = sm(3.02 + i * 0.05, 3.42 + i * 0.05, c);
      p.rotation.set(fall * (2.4 + i * 0.3), (i / 5) * Math.PI * 2 + time * 0.04, lerp(1.3, 0.3, bloom) - fall * 1.6);
      p.position.set(Math.sin(i * 2.3) * fall * 0.45, -fall * fall * 1.6, Math.cos(i * 1.7) * fall * 0.3);
      p.scale.setScalar(1 - fall * 0.25);
      const m = petalMats.current[i];
      if (m) m.opacity = 1 - sm(0.55, 1, fall);
      p.visible = fall < 0.999;
    });
    stamens.current.scale.setScalar(0.0001 + bloom * (1 - sm(3.05, 3.4, c)));
    fruit.current.scale.setScalar(0.0001 + sm(3.12, 3.9, c));
    twigLeaf.current.scale.setScalar(0.0001 + sm(3.35, 3.85, c));
    cherryMats.current.forEach((m) => {
      m.color.copy(COL.unripe).lerp(COL.yellow, sm(3.5, 3.72, c)).lerp(COL.cherry, sm(3.7, 3.97, c));
      m.color.lerp(COL.ripe, sm(4.05, 4.7, c) * 0.5);
    });

    // ---- 4 → 5: harvest: the plant falls away, the ripe pair stays
    const gone = sm(4.0, 4.55, c);
    plant.current.position.y = -gone * 0.8;
    plantMats.current.forEach((m) => { m.opacity = 1 - gone; });
    plant.current.visible = gone < 0.999;

    // 8 AI buyers circle the blossom; at the fruit, the ones that found the product turn red and come closer
    const show = sm(2.72, 3.0, c) * (1 - sm(4.05, 4.45, c));
    const judge = sm(3.45, 3.95, c);
    buyers.current.forEach((b, i) => {
      const isFound = i < found;
      const a = (i / 8) * Math.PI * 2 + time * 0.22;
      const r = lerp(1.45, isFound ? 1.0 : 1.75, judge);
      b.position.set(Math.cos(a) * r, lerp(TOP.y, 0.55, judge) + Math.sin(a * 2 + time) * 0.06, Math.sin(a) * r);
      b.scale.setScalar(0.0001 + show * (isFound ? 1 : 1 - judge * 0.35));
      b.visible = show > 0.002;
      (b.material as THREE.MeshPhysicalMaterial).color.lerpColors(COL.buyer, isFound ? COL.found : COL.buyer, judge);
    });

    ring.current.scale.setScalar(0.0001 + sm(4.25, 4.85, c) * (1 - sm(5.1, 5.45, c)));
    ring.current.rotation.y = -root.current.rotation.y;

    // ---- 5 → 6: the crate rises around the cherries
    const up = sm(5.15, 5.9, c);
    crate.current.position.y = lerp(-3.8, -0.62, up);
    crate.current.visible = up > 0.001;

    // ---- ambient lights that follow the story
    blossomLight.current.intensity = bloom * (1 - sm(3.1, 3.5, c)) * 5;
    fruitLight.current.intensity = sm(3.7, 4.2, c) * 2.5 * (1 - ship);

    // contact shadow under whatever sits lowest
    shadow.current.position.y = keyframe([-0.95, -1.22, -2.55, -2.55, -2.55, -0.42, -0.64], c);
    shadow.current.scale.setScalar(keyframe([1.0, 2.0, 2.6, 2.6, 2.6, 2.0, 2.8], c));
    (shadow.current.material as THREE.MeshBasicMaterial).opacity = 0.85 * (1 - ship) * sm(0.4, 1, c);

    for (const o of [soil.current, roots.current, stem.current, blossom.current, fruit.current, ring.current, stamens.current, twigLeaf.current]) {
      o.visible = o.scale.y > 0.002;
    }
  });

  const fadeMat = (color: THREE.Color, roughness = 0.55, extra: Partial<THREE.MeshPhysicalMaterialParameters> = {}) => (
    <meshPhysicalMaterial ref={keepMat} color={color} roughness={roughness} clearcoat={0.15} clearcoatRoughness={0.6} transparent {...extra} />
  );
  const leafMat = (color: THREE.Color, fade: boolean) => (
    <meshPhysicalMaterial ref={fade ? keepMat : undefined} color={color} roughness={0.42} clearcoat={0.5} clearcoatRoughness={0.35}
                          side={THREE.DoubleSide} sheen={0.4} sheenColor={COL.vein} transparent={fade} />
  );
  const leaf = (fade: boolean) => (
    <>
      <mesh geometry={geo.leaf}>{leafMat(COL.leaf, fade)}</mesh>
      <mesh geometry={geo.midrib}>{fade ? fadeMat(COL.vein, 0.5) : <meshPhysicalMaterial color={COL.vein} roughness={0.5} />}</mesh>
    </>
  );

  return (
    <group ref={root}>
      <pointLight ref={blossomLight} position={[0.2, TOP.y + 0.3, 0.9]} color="#ff9fbe" distance={4} decay={1.5} intensity={0} />
      <pointLight ref={fruitLight} position={[0.1, 0.4, 1.2]} color="#ff6a5a" distance={4} decay={1.5} intensity={0} />

      <mesh ref={shadow} geometry={geo.plane} rotation={[-Math.PI / 2, 0, 0]} renderOrder={-1}>
        <meshBasicMaterial map={tex.shadow} transparent depthWrite={false} />
      </mesh>

      {/* the pit: two halves that split when it germinates */}
      <group ref={pit}>
        {[geo.pitA, geo.pitB].map((g, i) => (
          <group key={i} ref={(x) => { if (x) halves.current[i] = x; }}>
            <mesh geometry={g}>
              <meshPhysicalMaterial color={i ? COL.pit : COL.pitLight} roughness={0.5} clearcoat={0.35} clearcoatRoughness={0.45} side={THREE.DoubleSide} />
            </mesh>
          </group>
        ))}
      </group>

      <group ref={plant}>
        <group ref={soil}>
          <mesh geometry={geo.soil} position={[0, SOIL_Y - 0.33, 0]}>
            <meshStandardMaterial ref={keepMat} vertexColors roughness={1} transparent />
          </mesh>
          {pebbles.map((p, i) => (
            <mesh key={i} geometry={geo.pebble} position={p.p} scale={[p.s, p.s * 0.6, p.s]}>
              <meshStandardMaterial ref={keepMat} color={i % 2 ? "#8a7a68" : "#5b4634"} roughness={0.8} transparent />
            </mesh>
          ))}
        </group>
        <group ref={roots} position={[0, SOIL_Y - 0.5, 0]}>
          <mesh geometry={geo.taproot}>{fadeMat(COL.root, 0.8)}</mesh>
          {geo.rootTubes.map((g, i) => <mesh key={i} geometry={g}>{fadeMat(COL.root, 0.8)}</mesh>)}
        </group>
        <mesh ref={stem} geometry={geo.stemTube} position={[0, STEM_BASE, 0]}>
          {fadeMat(new THREE.Color("#ffffff"), 0.5, { vertexColors: true })}
        </mesh>
        {[0, 1].map((i) => (
          <group key={i} position={[0, STEM_BASE + SPROUT - 0.02, 0]} ref={(x) => { if (x) cotyledons.current[i] = x; }}>
            <mesh geometry={geo.cotyledon}>{leafMat(COL.cotyledon, true)}</mesh>
          </group>
        ))}
        {[0.42, 0.88].map((y, i) => (
          <group key={i} position={[0.01, y, 0]} rotation={[0, i ? Math.PI + 0.5 : 0.3, 0]}>
            <group ref={(x) => { if (x) trueLeaves.current[i] = x; }}>{leaf(true)}</group>
          </group>
        ))}
        {/* sepals stay on the plant and fade with it */}
        <group position={TOP.toArray()}>
          {Array.from({ length: 5 }, (_, i) => (
            <group key={i} ref={(x) => { if (x) sepals.current[i] = x; }}>
              <mesh geometry={geo.sepal} rotation={[-Math.PI / 2, 0, 0]} scale={0.55}>
                {fadeMat(new THREE.Color("#ffffff"), 0.5, { vertexColors: true, side: THREE.DoubleSide })}
              </mesh>
            </group>
          ))}
        </group>
      </group>

      <group ref={blossom} position={TOP.toArray()}>
        {Array.from({ length: 5 }, (_, i) => (
          <group key={i} ref={(g) => { if (g) petals.current[i] = g; }}>
            <mesh geometry={geo.petal} rotation={[-Math.PI / 2, 0, 0]}>
              <meshPhysicalMaterial ref={(m) => { if (m) petalMats.current[i] = m; }} vertexColors color={COL.petal} roughness={0.6}
                                    sheen={1} sheenColor="#ffd6e0" side={THREE.DoubleSide} transparent />
            </mesh>
          </group>
        ))}
        <group ref={stamens}>
          {stamenSet.map((s, i) => (
            <group key={i} rotation={[0, s.a, -s.tilt]}>
              <mesh geometry={geo.stamen} position={[s.r, 0.08, 0]}><meshPhysicalMaterial color="#f3f0d8" roughness={0.6} /></mesh>
              <mesh geometry={geo.anther} position={[s.r, 0.165, 0]}><meshPhysicalMaterial color={COL.stamen} roughness={0.5} /></mesh>
            </group>
          ))}
        </group>
      </group>

      <group ref={fruit} position={TOP.toArray()}>
        <mesh geometry={geo.twig}><meshPhysicalMaterial color={COL.stem} roughness={0.55} clearcoat={0.15} /></mesh>
        {CHERRIES.map((p, i) => (
          <group key={i}>
            <mesh geometry={geo.twinStems[i]}><meshPhysicalMaterial color={COL.stem} roughness={0.5} clearcoat={0.15} /></mesh>
            <mesh geometry={geo.cherry} position={p.clone().sub(TOP).toArray()} rotation={[0.08 * (i ? -1 : 1), i * 1.7, 0.06 * (i ? 1 : -1)]}>
              <meshPhysicalMaterial ref={(m) => { if (m) cherryMats.current[i] = m; }} vertexColors roughness={0.22} envMapIntensity={0.55}
                                    clearcoat={1} clearcoatRoughness={0.06} sheen={0.25} sheenColor="#ff6b81" />
            </mesh>
          </group>
        ))}
      </group>
      <group ref={twigLeaf} position={[0.05, TOP.y + 0.17, 0.02]} rotation={[0.3, 0.4, 0.55]}>{leaf(false)}</group>

      {Array.from({ length: 8 }, (_, i) => (
        <mesh key={i} ref={(m) => { if (m) buyers.current[i] = m; }} geometry={geo.buyer}>
          <meshPhysicalMaterial roughness={0.25} clearcoat={0.8} clearcoatRoughness={0.1} />
        </mesh>
      ))}

      <group ref={ring} position={[0.02, 0.35, 0]}>
        <mesh geometry={geo.ringTrack}><meshBasicMaterial color={COL.buyer} transparent opacity={0.45} /></mesh>
        <mesh geometry={geo.ringArc} rotation={[0, 0, Math.PI / 2]}>
          <meshPhysicalMaterial color={COL.cherry} roughness={0.2} clearcoat={1} clearcoatRoughness={0.1} />
        </mesh>
      </group>

      <group ref={crate}>
        {crateSlats.map((s, i) => (
          <mesh key={i} geometry={s.g} position={s.p}>
            <meshStandardMaterial map={tex.wood} color={s.dark ? COL.woodDark : COL.wood} roughness={0.78} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

export default function CherryCanvas({ signal, found, score, active }:
  { signal: React.RefObject<StageSignal>; found: number; score: number; active: boolean }) {
  return (
    <Canvas frameloop={active ? "always" : "never"} dpr={[1, 2]} camera={{ fov: 35, position: [0, 0, 4], near: 0.1, far: 50 }}
            gl={{ antialias: true, alpha: true, powerPreference: "high-performance", toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 1.0 }}
            onCreated={addStudio} aria-hidden>
      <hemisphereLight args={["#fff3d1", "#c9861a", 0.6]} />
      <directionalLight position={[3, 5, 4]} intensity={2.3} color="#fff2d6" />
      <directionalLight position={[-3, 3, -4]} intensity={2.2} color="#ffc861" />
      <directionalLight position={[-4, 1, 3]} intensity={0.5} color="#ffd9e4" />
      <Atmosphere signal={signal} />
      <Model signal={signal} found={found} score={score} />
    </Canvas>
  );
}
