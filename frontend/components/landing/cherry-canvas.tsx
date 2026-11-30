"use client";

/**
 * The 3D cherry (react-three-fiber, procedural: no model or texture files to download).
 * One object that never cuts, after the Florilegium template: every scroll stage reshapes the same scene.
 *   0 seed → 1 roots → 2 blossom (+ 8 AI buyers orbiting) → 3 fruit (found buyers turn red)
 *   → 4 harvest (score ring) → 5 packed in a crate and shipped out.
 * Realistic look: smooth lathe-profile cherries with a stem dimple and clear-coat skin, tapered stems, a curved leaf,
 * cupped notched blossom petals, image-based lighting (three's RoomEnvironment, generated locally) and a soft contact
 * shadow. The scroll position arrives through a ref and is damped per frame; nothing re-renders React per frame.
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
  seed: new THREE.Color("#7d5134"),
  seedLight: new THREE.Color("#a97b55"),
  root: new THREE.Color("#a8825f"),
  stem: new THREE.Color("#5b7a2a"),
  leaf: new THREE.Color("#4f8a1f"),
  vein: new THREE.Color("#9cc45a"),
  petal: new THREE.Color("#fff1f3"),
  stamen: new THREE.Color("#f5d36b"),
  unripe: new THREE.Color("#86a632"),
  cherry: new THREE.Color("#8e0a22"),
  ripe: new THREE.Color("#4d0514"),
  buyer: new THREE.Color("#b7aeaa"),
  found: new THREE.Color("#d3123c"),
  wood: new THREE.Color("#d2ad84"),
  woodDark: new THREE.Color("#a9804f"),
};
const TOP = V(0, 1.45, 0); // where the blossom opens and the cherry pair hangs from
const CHERRIES = [V(-0.46, 0.12, 0.14), V(0.48, 0.28, -0.12)];
const CHERRY_TOP = 0.3; // y of the stem dimple in the cherry's own space

/** Tapered tube along points, translated so its first point is the origin (scaling grows it from the base). */
function tubeFrom(points: THREE.Vector3[], radius: number, segments = 32, taper = 0.55) {
  const o = points[0];
  const curve = new THREE.CatmullRomCurve3(points.map((p) => p.clone().sub(o)));
  const radial = 12;
  const g = new THREE.TubeGeometry(curve, segments, radius, radial);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const c = new THREE.Vector3(), v = new THREE.Vector3();
  for (let k = 0; k < pos.count; k++) {
    const t = Math.floor(k / (radial + 1)) / segments;
    curve.getPointAt(t, c);
    v.fromBufferAttribute(pos, k).sub(c).multiplyScalar(lerp(1, taper, t)).add(c);
    pos.setXYZ(k, v.x, v.y, v.z);
  }
  g.computeVertexNormals();
  return g;
}

/** Cherry: lathe of a heart-ish profile, dimple at the top, soft point at the bottom; darker towards the base. */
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

/** Cherry pit: pointed, slightly flattened, with a faint suture ridge. */
function pitGeometry() {
  const profile = new THREE.SplineCurve([
    new THREE.Vector2(0, -0.36), new THREE.Vector2(0.12, -0.3), new THREE.Vector2(0.24, -0.12), new THREE.Vector2(0.27, 0.05),
    new THREE.Vector2(0.22, 0.22), new THREE.Vector2(0.1, 0.34), new THREE.Vector2(0, 0.38),
  ]).getPoints(40);
  const g = new THREE.LatheGeometry(profile, 64);
  const pos = g.attributes.position as THREE.BufferAttribute;
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), z = pos.getZ(k), a = Math.atan2(z, x);
    const ridge = 1 + 0.06 * Math.exp(-Math.pow(Math.sin(a) * 6, 2));
    pos.setXYZ(k, x * ridge, pos.getY(k), z * 0.82);
  }
  g.computeVertexNormals();
  return g;
}

/** Leaf: pointed oval, folded along the midrib and arched along its length. */
function leafGeometry() {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.14, 0.15, 0.48, 0.2, 0.72, 0);
  s.bezierCurveTo(0.48, -0.2, 0.14, -0.15, 0, 0);
  const g = new THREE.ShapeGeometry(s, 24);
  const pos = g.attributes.position as THREE.BufferAttribute;
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), y = pos.getY(k);
    pos.setZ(k, Math.abs(y) * 0.35 - Math.sin((x / 0.72) * Math.PI) * 0.06 + x * x * 0.18);
  }
  g.computeVertexNormals();
  return g;
}

/** Blossom petal: rounded with a notch at the tip, cupped; pink at the base fading to white. */
function petalGeometry() {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.1, 0.12, 0.3, 0.2, 0.42, 0.1);
  s.quadraticCurveTo(0.44, 0.03, 0.39, 0);
  s.quadraticCurveTo(0.44, -0.03, 0.42, -0.1);
  s.bezierCurveTo(0.3, -0.2, 0.1, -0.12, 0, 0);
  const g = new THREE.ShapeGeometry(s, 20);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const colors = new Float32Array(pos.count * 3);
  const base = new THREE.Color("#f9a8c0"), tip = new THREE.Color("#ffffff"), c = new THREE.Color();
  for (let k = 0; k < pos.count; k++) {
    const x = pos.getX(k), y = pos.getY(k);
    pos.setZ(k, x * x * 0.55 + y * y * 1.2);
    c.lerpColors(base, tip, sm(0.02, 0.22, x));
    colors.set([c.r, c.g, c.b], k * 3);
  }
  g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  g.computeVertexNormals();
  return g;
}

/** Wood grain drawn once on a small canvas (no downloads). */
function woodTexture() {
  const cv = document.createElement("canvas");
  cv.width = 512; cv.height = 64;
  const x = cv.getContext("2d")!;
  x.fillStyle = "#d9b58c"; x.fillRect(0, 0, 512, 64);
  for (let i = 0; i < 46; i++) {
    const y = Math.random() * 64, w = 0.6 + Math.random() * 1.8;
    x.strokeStyle = `rgba(120, 78, 40, ${0.08 + Math.random() * 0.16})`;
    x.lineWidth = w;
    x.beginPath(); x.moveTo(0, y);
    for (let px = 0; px <= 512; px += 32) x.lineTo(px, y + Math.sin(px / 60 + i) * 2.5);
    x.stroke();
  }
  const t = new THREE.CanvasTexture(cv);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

/** Soft round shadow under the model (radial gradient). */
function shadowTexture() {
  const cv = document.createElement("canvas");
  cv.width = cv.height = 128;
  const x = cv.getContext("2d")!;
  const gr = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, "rgba(40, 10, 18, 0.55)");
  gr.addColorStop(0.5, "rgba(40, 10, 18, 0.18)");
  gr.addColorStop(1, "rgba(40, 10, 18, 0)");
  x.fillStyle = gr; x.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(cv);
}

/** Image-based lighting from three's procedural studio room: soft reflections on the glossy cherry skin. */
function addStudio({ gl, scene }: { gl: THREE.WebGLRenderer; scene: THREE.Scene }) {
  const pmrem = new THREE.PMREMGenerator(gl);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.75;
  pmrem.dispose();
}

function Model({ signal, found, score }: { signal: React.RefObject<StageSignal>; found: number; score: number }) {
  const root = useRef<THREE.Group>(null!);
  const seed = useRef<THREE.Mesh>(null!);
  const seedMat = useRef<THREE.MeshPhysicalMaterial>(null!);
  const roots = useRef<THREE.Group>(null!);
  const stem = useRef<THREE.Mesh>(null!);
  const leaf = useRef<THREE.Group>(null!);
  const blossom = useRef<THREE.Group>(null!);
  const petals = useRef<THREE.Group[]>([]);
  const fruit = useRef<THREE.Group>(null!);
  const cherryMats = useRef<THREE.MeshPhysicalMaterial[]>([]);
  const buyers = useRef<THREE.Mesh[]>([]);
  const ring = useRef<THREE.Group>(null!);
  const crate = useRef<THREE.Group>(null!);
  const shadow = useRef<THREE.Mesh>(null!);
  // damped copies of the scroll signal: the scene glides to the scroll position instead of stepping with it
  const smooth = useRef({ c: -1, raw: -1 });

  const geo = useMemo(() => {
    const rootTubes = Array.from({ length: 7 }, (_, i) => {
      const a = (i / 7) * Math.PI * 2 + 0.4;
      const r = 0.5 + (i % 3) * 0.14;
      return tubeFrom([V(0, 0, 0), V(Math.cos(a) * 0.16, -0.3, Math.sin(a) * 0.16), V(Math.cos(a) * r * 0.7, -0.7 - (i % 2) * 0.12, Math.sin(a) * r * 0.7),
        V(Math.cos(a) * r, -1.05 - (i % 2) * 0.2, Math.sin(a) * r)], 0.034 - (i % 3) * 0.006, 40, 0.15);
    });
    const stemTube = tubeFrom([V(0, -0.62, 0), V(0.06, 0.1, 0.02), V(-0.04, 0.8, 0), V(0, 1.45, 0)], 0.05, 48, 0.6);
    const twinStems = CHERRIES.map((c) => tubeFrom([TOP, V(c.x * 0.45, 1.25, c.z * 0.4), V(c.x * 0.9, c.y + 0.75, c.z), V(c.x, c.y + CHERRY_TOP + 0.02, c.z)], 0.024, 40, 0.75));
    const twig = tubeFrom([TOP, V(0.08, 1.75, 0), V(0.22, 2.0, -0.04)], 0.042, 24, 0.5);
    const midrib = tubeFrom([V(0, 0, 0), V(0.3, 0, 0.035), V(0.66, 0, 0.09)], 0.008, 16, 0.3);
    return {
      rootTubes, stemTube, twinStems, twig, midrib,
      seed: pitGeometry(),
      petal: petalGeometry(),
      cherry: cherryGeometry(),
      buyer: new THREE.SphereGeometry(0.075, 32, 20),
      leaf: leafGeometry(),
      stamen: new THREE.CylinderGeometry(0.004, 0.004, 0.16, 6),
      anther: new THREE.SphereGeometry(0.014, 12, 8),
      ringTrack: new THREE.TorusGeometry(1.3, 0.012, 12, 160),
      ringArc: new THREE.TorusGeometry(1.3, 0.045, 20, 96, Math.max(0.04, (Math.min(100, score) / 100) * Math.PI * 2)),
      shadow: new THREE.PlaneGeometry(1, 1),
    };
  }, [score]);

  const tex = useMemo(() => ({ wood: woodTexture(), shadow: shadowTexture() }), []);

  const crateSlats = useMemo(() => {
    const W = 1.95, D = 1.25, H = 0.72, t = 0.06, gap = 0.08, h = (H - gap) / 2;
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

  const stamens = useMemo(() => Array.from({ length: 16 }, (_, i) => {
    const a = (i / 16) * Math.PI * 2, r = 0.035 + (i % 3) * 0.012, tilt = 0.35 + (i % 4) * 0.08;
    return { a, r, tilt };
  }), []);

  useFrame((state, dt) => {
    const sig = signal.current;
    const s = smooth.current;
    if (s.c < 0) { s.c = sig.c; s.raw = sig.raw; }
    const k = 1 - Math.exp(-Math.min(dt, 0.05) * 5.5);
    s.c += (sig.c - s.c) * k;
    s.raw += (sig.raw - s.raw) * k;
    const { c, raw } = s;
    const { px, py } = sig;
    const time = state.clock.elapsedTime;

    // camera: close on the seed, wide for the plant, centred on the fruit
    const cam = state.camera;
    const camZ = keyframe([3.5, 5.4, 6.6, 5.6, 7.0, 6.9], c);
    const camY = keyframe([-0.55, -0.75, 0.55, 0.62, 0.42, 0.22], c);
    const kc = 1 - Math.exp(-Math.min(dt, 0.05) * 3);
    cam.position.x = lerp(cam.position.x, px * 0.35, kc);
    cam.position.y = lerp(cam.position.y, camY + 0.25 - py * 0.2, kc);
    cam.position.z = lerp(cam.position.z, camZ, kc);
    cam.lookAt(0, camY, 0);

    // whole model: idle turn + pointer, and at the very end it ships out to the right
    const ship = sm(5.08, 5.5, raw);
    root.current.rotation.y = Math.sin(time * 0.25) * 0.35 + px * 0.4 + ship * 0.5;
    root.current.position.x = ship * 4.8;
    root.current.position.y = Math.sin(time * 0.9) * 0.03 - ship * 0.35;
    root.current.rotation.z = -ship * 0.12;

    // seed → sprouting → gone once fruit forms
    const fade = 1 - sm(2.1, 2.8, c);
    seed.current.scale.setScalar(0.0001 + fade);
    seed.current.rotation.z = sm(0.5, 1.3, c) * 0.25;
    seedMat.current.color.lerpColors(COL.seedLight, COL.seed, sm(0, 1, c));

    // roots: grow at stage 1, retract by the fruit
    roots.current.scale.setScalar(0.0001 + sm(0.12, 0.92, c) * fade);

    // stem + leaf + blossom
    stem.current.scale.set(1, 0.0001 + sm(1.05, 1.75, c) * fade, 1);
    leaf.current.scale.setScalar(0.0001 + sm(1.45, 1.95, c));
    leaf.current.rotation.x = 0.3 + Math.sin(time * 0.8) * 0.04;
    const bloom = sm(1.3, 1.92, c);
    const fall = sm(2.05, 2.6, c);
    blossom.current.scale.setScalar(0.0001 + bloom * (1 - fall) * 1.55);
    petals.current.forEach((p, i) => {
      p.rotation.z = lerp(1.3, 0.32, bloom) - fall * 1.2;
      p.rotation.y = (i / 5) * Math.PI * 2 + time * 0.05;
    });

    // fruit: green → cherry red → deep ripe
    fruit.current.scale.setScalar(0.0001 + sm(2.1, 2.85, c));
    cherryMats.current.forEach((m) => {
      m.color.lerpColors(COL.unripe, COL.cherry, sm(2.35, 2.92, c));
      if (c > 3.05) m.color.lerp(COL.ripe, sm(3.1, 3.85, c) * 0.5);
    });

    // 8 AI buyers orbit the blossom; at the fruit, the ones that found the product turn red and come closer
    const show = sm(1.3, 1.9, c) * (1 - sm(3.1, 3.6, c));
    const judge = sm(2.3, 2.92, c);
    buyers.current.forEach((b, i) => {
      const isFound = i < found;
      const a = (i / 8) * Math.PI * 2 + time * 0.22;
      const r = lerp(1.45, isFound ? 1.0 : 1.75, judge);
      b.position.set(Math.cos(a) * r, lerp(1.45, 0.55, judge) + Math.sin(a * 2 + time) * 0.06, Math.sin(a) * r);
      b.scale.setScalar(0.0001 + show * (isFound ? 1 : 1 - judge * 0.35));
      (b.material as THREE.MeshPhysicalMaterial).color.lerpColors(COL.buyer, isFound ? COL.found : COL.buyer, judge);
    });

    // score ring at the harvest
    ring.current.scale.setScalar(0.0001 + sm(3.3, 3.9, c) * (1 - sm(4.1, 4.5, c)));
    ring.current.rotation.y = -root.current.rotation.y; // keep facing the camera

    // the crate rises around the cherries
    const up = sm(4.15, 4.9, c);
    crate.current.position.y = lerp(-3.8, -0.62, up);
    crate.current.visible = up > 0.001;

    // contact shadow follows whatever sits lowest
    shadow.current.position.y = keyframe([-1.12, -2.02, -2.02, -0.42, -0.36, -0.64], c);
    shadow.current.scale.setScalar(keyframe([1.1, 2.2, 2.0, 2.0, 2.0, 2.8], c));
    (shadow.current.material as THREE.MeshBasicMaterial).opacity = 0.85 * (1 - ship);

    // parts shrunk to nothing are hidden (a zero-height tube would still show its cross-section)
    for (const o of [seed.current, roots.current, stem.current, leaf.current, blossom.current, fruit.current, ring.current]) o.visible = o.scale.y > 0.002;
  });

  const plantMat = (color: THREE.Color, roughness = 0.55) => (
    <meshPhysicalMaterial color={color} roughness={roughness} clearcoat={0.15} clearcoatRoughness={0.6} />
  );
  return (
    <group ref={root}>
      <mesh ref={shadow} geometry={geo.shadow} rotation={[-Math.PI / 2, 0, 0]} renderOrder={-1}>
        <meshBasicMaterial map={tex.shadow} transparent depthWrite={false} />
      </mesh>

      <mesh ref={seed} geometry={geo.seed} position={[0, -0.72, 0]}>
        <meshPhysicalMaterial ref={seedMat} roughness={0.5} clearcoat={0.3} clearcoatRoughness={0.5} />
      </mesh>
      <group ref={roots} position={[0, -0.95, 0]}>
        {geo.rootTubes.map((g, i) => <mesh key={i} geometry={g}>{plantMat(COL.root, 0.8)}</mesh>)}
      </group>
      <mesh ref={stem} geometry={geo.stemTube} position={[0, -0.62, 0]}>{plantMat(COL.stem)}</mesh>
      <group ref={leaf} position={[0.05, 1.62, 0.02]} rotation={[0.3, 0.4, 0.55]}>
        <mesh geometry={geo.leaf}>
          <meshPhysicalMaterial color={COL.leaf} roughness={0.42} clearcoat={0.5} clearcoatRoughness={0.35} side={THREE.DoubleSide} sheen={0.4} sheenColor={COL.vein} />
        </mesh>
        <mesh geometry={geo.midrib}>{plantMat(COL.vein, 0.5)}</mesh>
      </group>
      <group ref={blossom} position={TOP.toArray()}>
        {Array.from({ length: 5 }, (_, i) => (
          <group key={i} ref={(g) => { if (g) petals.current[i] = g; }}>
            <mesh geometry={geo.petal} rotation={[-Math.PI / 2, 0, 0]}>
              <meshPhysicalMaterial vertexColors color={COL.petal} roughness={0.6} sheen={1} sheenColor="#ffd6e0" side={THREE.DoubleSide} />
            </mesh>
          </group>
        ))}
        {stamens.map((s, i) => (
          <group key={i} rotation={[0, s.a, -s.tilt]}>
            <mesh geometry={geo.stamen} position={[s.r, 0.08, 0]}>{plantMat(new THREE.Color("#f3f0d8"), 0.6)}</mesh>
            <mesh geometry={geo.anther} position={[s.r, 0.165, 0]}>{plantMat(COL.stamen, 0.5)}</mesh>
          </group>
        ))}
      </group>

      <group ref={fruit} position={TOP.toArray()}>
        <mesh geometry={geo.twig}>{plantMat(COL.stem)}</mesh>
        {CHERRIES.map((p, i) => (
          <group key={i}>
            <mesh geometry={geo.twinStems[i]}>{plantMat(COL.stem, 0.5)}</mesh>
            <mesh geometry={geo.cherry} position={p.clone().sub(TOP).toArray()} rotation={[0.08 * (i ? -1 : 1), i * 1.7, 0.06 * (i ? 1 : -1)]}>
              <meshPhysicalMaterial ref={(m) => { if (m) cherryMats.current[i] = m; }} vertexColors roughness={0.22} envMapIntensity={0.55}
                                    clearcoat={1} clearcoatRoughness={0.06} sheen={0.25} sheenColor="#ff6b81" />
            </mesh>
          </group>
        ))}
      </group>

      {Array.from({ length: 8 }, (_, i) => (
        <mesh key={i} ref={(m) => { if (m) buyers.current[i] = m; }} geometry={geo.buyer}>
          <meshPhysicalMaterial roughness={0.25} clearcoat={0.8} clearcoatRoughness={0.1} />
        </mesh>
      ))}

      <group ref={ring} position={[0.02, 0.35, 0]}>
        <mesh geometry={geo.ringTrack}><meshBasicMaterial color={COL.buyer} transparent opacity={0.35} /></mesh>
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
            gl={{ antialias: true, alpha: true, powerPreference: "high-performance", toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: 0.95 }} onCreated={addStudio} aria-hidden>
      <hemisphereLight args={["#ffffff", "#f3c6cf", 0.55]} />
      <directionalLight position={[3, 5, 4]} intensity={2.1} />
      <directionalLight position={[-4, 2, -3]} intensity={1.1} color="#ffc2cc" />
      <Model signal={signal} found={found} score={score} />
    </Canvas>
  );
}
