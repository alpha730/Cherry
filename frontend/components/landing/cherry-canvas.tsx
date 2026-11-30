"use client";

/**
 * The 3D cherry (react-three-fiber, low-poly, procedural: no model files to download).
 * One object that never cuts, after the Florilegium template: every scroll stage reshapes the same scene.
 *   0 seed → 1 roots → 2 blossom (+ 8 AI buyers orbiting) → 3 fruit (found buyers turn red)
 *   → 4 harvest (score ring) → 5 packed in a crate and shipped out.
 * The scroll position arrives through a ref; nothing here re-renders React per frame.
 */
import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { keyframe, lerp, sm } from "./scroll-math";

export type StageSignal = { c: number; raw: number; px: number; py: number };

const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
const COL = {
  seed: new THREE.Color("#9a6b4a"),
  seedLight: new THREE.Color("#c99f7c"),
  stem: new THREE.Color("#4d7c0f"),
  leaf: new THREE.Color("#65a30d"),
  petal: new THREE.Color("#ffe4e6"),
  centre: new THREE.Color("#facc15"),
  unripe: new THREE.Color("#a3c43a"),
  cherry: new THREE.Color("#be123c"),
  ripe: new THREE.Color("#881337"),
  buyer: new THREE.Color("#a8a29e"),
  found: new THREE.Color("#e11d48"),
  wood: new THREE.Color("#c9a47e"),
  woodDark: new THREE.Color("#a47c56"),
};
const TOP = V(0, 1.45, 0); // where the blossom opens and the cherry pair hangs from
const CHERRIES = [V(-0.46, 0.12, 0.14), V(0.48, 0.28, -0.12)];

/** Tube along points, translated so its first point is the origin (so scaling grows it from the base). */
function tubeFrom(points: THREE.Vector3[], radius: number, segments = 14) {
  const o = points[0];
  const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points.map((p) => p.clone().sub(o))), segments, radius, 5);
  return g;
}

function leafGeometry() {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.bezierCurveTo(0.18, 0.12, 0.42, 0.14, 0.62, 0);
  s.bezierCurveTo(0.42, -0.12, 0.18, -0.1, 0, 0);
  return new THREE.ShapeGeometry(s, 4);
}

function Model({ signal, found, score }: { signal: React.RefObject<StageSignal>; found: number; score: number }) {
  const root = useRef<THREE.Group>(null!);
  const seed = useRef<THREE.Mesh>(null!);
  const seedMat = useRef<THREE.MeshStandardMaterial>(null!);
  const roots = useRef<THREE.Group>(null!);
  const stem = useRef<THREE.Mesh>(null!);
  const leaf = useRef<THREE.Mesh>(null!);
  const blossom = useRef<THREE.Group>(null!);
  const petals = useRef<THREE.Group[]>([]);
  const fruit = useRef<THREE.Group>(null!);
  const cherryMats = useRef<THREE.MeshStandardMaterial[]>([]);
  const buyers = useRef<THREE.Mesh[]>([]);
  const ring = useRef<THREE.Group>(null!);
  const crate = useRef<THREE.Group>(null!);

  const geo = useMemo(() => {
    const rootTubes = Array.from({ length: 6 }, (_, i) => {
      const a = (i / 6) * Math.PI * 2 + 0.4;
      const r = 0.55 + (i % 3) * 0.12;
      return tubeFrom([V(0, 0, 0), V(Math.cos(a) * 0.18, -0.32, Math.sin(a) * 0.18), V(Math.cos(a) * r * 0.7, -0.7 - (i % 2) * 0.12, Math.sin(a) * r * 0.7),
        V(Math.cos(a) * r, -1.05 - (i % 2) * 0.2, Math.sin(a) * r)], 0.032 - (i % 3) * 0.006, 12);
    });
    const stemTube = tubeFrom([V(0, -0.62, 0), V(0.06, 0.1, 0.02), V(-0.04, 0.8, 0), V(0, 1.45, 0)], 0.045, 16);
    const twinStems = CHERRIES.map((c) => tubeFrom([TOP, V(c.x * 0.45, 1.25, c.z * 0.4), V(c.x * 0.9, c.y + 0.75, c.z), V(c.x, c.y + 0.36, c.z)], 0.026, 14));
    const twig = tubeFrom([TOP, V(0.08, 1.75, 0), V(0.22, 2.0, -0.04)], 0.04, 8);
    return {
      rootTubes, stemTube, twinStems, twig,
      seed: new THREE.IcosahedronGeometry(0.3, 2),
      petal: new THREE.SphereGeometry(1, 10, 6),
      centre: new THREE.IcosahedronGeometry(0.11, 1),
      cherry: new THREE.IcosahedronGeometry(0.42, 2),
      buyer: new THREE.IcosahedronGeometry(0.075, 1),
      leaf: leafGeometry(),
      ringTrack: new THREE.TorusGeometry(1.3, 0.018, 6, 96),
      ringArc: new THREE.TorusGeometry(1.3, 0.05, 8, 64, Math.max(0.04, (Math.min(100, score) / 100) * Math.PI * 2)),
      slat: new THREE.BoxGeometry(1, 1, 1),
    };
  }, [score]);

  const crateSlats = useMemo(() => {
    const W = 1.95, D = 1.25, H = 0.72, t = 0.06, gap = 0.08, h = (H - gap) / 2;
    const s: { p: [number, number, number]; s: [number, number, number]; dark?: boolean }[] = [];
    s.push({ p: [0, t / 2, 0], s: [W, t, D], dark: true });
    for (const row of [0, 1]) {
      const y = t + row * (h + gap) + h / 2;
      s.push({ p: [0, y, D / 2], s: [W, h, t] }, { p: [0, y, -D / 2], s: [W, h, t] });
      s.push({ p: [W / 2, y, 0], s: [t, h, D] }, { p: [-W / 2, y, 0], s: [t, h, D] });
    }
    for (const x of [-W / 2, W / 2]) for (const z of [-D / 2, D / 2]) s.push({ p: [x, H / 2, z], s: [0.1, H + 0.04, 0.1], dark: true });
    return s;
  }, []);

  useFrame((state, dt) => {
    const { c, raw, px, py } = signal.current;
    const time = state.clock.elapsedTime;

    // camera: close on the seed, wide for the plant, centred on the fruit
    const cam = state.camera;
    const camZ = keyframe([3.5, 5.4, 6.6, 5.6, 7.0, 6.9], c);
    const camY = keyframe([-0.55, -0.75, 0.55, 0.62, 0.42, 0.22], c);
    cam.position.x = lerp(cam.position.x, px * 0.35, 1 - Math.exp(-dt * 3));
    cam.position.y = lerp(cam.position.y, camY + 0.25 - py * 0.2, 1 - Math.exp(-dt * 3));
    cam.position.z = lerp(cam.position.z, camZ, 1 - Math.exp(-dt * 4));
    cam.lookAt(0, camY, 0);

    // whole model: idle turn + pointer, and at the very end it ships out to the right
    const ship = sm(5.08, 5.5, raw);
    root.current.rotation.y = Math.sin(time * 0.25) * 0.35 + px * 0.4 + ship * 0.5;
    root.current.position.x = ship * 4.8;
    root.current.position.y = Math.sin(time * 0.9) * 0.03 - ship * 0.35;
    root.current.rotation.z = -ship * 0.12;

    // seed → sprouting → gone once fruit forms
    const fade = 1 - sm(2.1, 2.8, c);
    seed.current.scale.set(1, 1.28, 1).multiplyScalar(0.0001 + fade);
    seed.current.rotation.z = sm(0.5, 1.3, c) * 0.25;
    seedMat.current.color.lerpColors(COL.seedLight, COL.seed, sm(0, 1, c));

    // roots: grow at stage 1, retract by the fruit
    const rootGrow = sm(0.12, 0.92, c) * fade;
    roots.current.scale.setScalar(0.0001 + rootGrow);

    // stem + leaf + blossom
    const stemGrow = sm(1.05, 1.75, c) * fade;
    stem.current.scale.set(1, 0.0001 + stemGrow, 1);
    leaf.current.scale.setScalar(0.0001 + sm(1.45, 1.95, c));
    const bloom = sm(1.3, 1.92, c);
    const fall = sm(2.05, 2.6, c);
    blossom.current.scale.setScalar(0.0001 + bloom * (1 - fall));
    petals.current.forEach((p, i) => {
      p.rotation.z = lerp(-1.25, -0.18, bloom) - fall * 0.9;
      p.rotation.y = (i / 5) * Math.PI * 2 + time * 0.05;
    });

    // fruit: green → cherry red → ripe
    const grow = sm(2.1, 2.85, c);
    fruit.current.scale.setScalar(0.0001 + grow);
    cherryMats.current.forEach((m) => {
      m.color.lerpColors(COL.unripe, COL.cherry, sm(2.35, 2.92, c));
      if (c > 3.05) m.color.lerp(COL.ripe, sm(3.1, 3.85, c) * 0.55);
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
      (b.material as THREE.MeshStandardMaterial).color.lerpColors(COL.buyer, isFound ? COL.found : COL.buyer, judge);
    });

    // score ring at the harvest
    const ringOn = sm(3.3, 3.9, c) * (1 - sm(4.1, 4.5, c));
    ring.current.scale.setScalar(0.0001 + ringOn);
    ring.current.rotation.y = -root.current.rotation.y; // keep facing the camera

    // the crate rises around the cherries
    const up = sm(4.15, 4.9, c);
    crate.current.position.y = lerp(-3.8, -0.62, up);
    crate.current.visible = up > 0.001;
    // parts shrunk to nothing are hidden (a zero-height tube would still show its cross-section)
    for (const o of [seed.current, roots.current, stem.current, leaf.current, blossom.current, fruit.current, ring.current]) o.visible = o.scale.y > 0.002;
  });

  const std = { flatShading: true, roughness: 0.6 } as const;
  return (
    <group ref={root}>
      <group>
        <mesh ref={seed} geometry={geo.seed} position={[0, -0.72, 0]}>
          <meshStandardMaterial ref={seedMat} {...std} roughness={0.45} />
        </mesh>
        <group ref={roots} position={[0, -0.8, 0]}>
          {geo.rootTubes.map((g, i) => (
            <mesh key={i} geometry={g}><meshStandardMaterial {...std} color={COL.seed} /></mesh>
          ))}
        </group>
        <mesh ref={stem} geometry={geo.stemTube} position={[0, -0.62, 0]}>
          <meshStandardMaterial {...std} color={COL.stem} />
        </mesh>
        <mesh ref={leaf} geometry={geo.leaf} position={[0.05, 1.62, 0.02]} rotation={[0.3, 0.4, 0.55]}>
          <meshStandardMaterial {...std} color={COL.leaf} side={THREE.DoubleSide} />
        </mesh>
        <group ref={blossom} position={TOP.toArray()}>
          {Array.from({ length: 5 }, (_, i) => (
            <group key={i} ref={(g) => { if (g) petals.current[i] = g; }}>
              <mesh geometry={geo.petal} position={[0.26, 0, 0]} scale={[0.27, 0.045, 0.17]}>
                <meshStandardMaterial {...std} color={COL.petal} roughness={0.8} />
              </mesh>
            </group>
          ))}
          <mesh geometry={geo.centre}><meshStandardMaterial {...std} color={COL.centre} /></mesh>
        </group>
      </group>

      <group ref={fruit} position={TOP.toArray()}>
        <mesh geometry={geo.twig}>
          <meshStandardMaterial {...std} color={COL.stem} />
        </mesh>
        {CHERRIES.map((p, i) => (
          <group key={i}>
            <mesh geometry={geo.twinStems[i]}>
              <meshStandardMaterial {...std} color={COL.stem} />
            </mesh>
            <mesh geometry={geo.cherry} position={p.clone().sub(TOP).toArray()} scale={[1, 0.94, 1]}>
              <meshStandardMaterial ref={(m) => { if (m) cherryMats.current[i] = m; }} flatShading roughness={0.28} metalness={0.05} />
            </mesh>
          </group>
        ))}
      </group>

      {Array.from({ length: 8 }, (_, i) => (
        <mesh key={i} ref={(m) => { if (m) buyers.current[i] = m; }} geometry={geo.buyer}>
          <meshStandardMaterial {...std} roughness={0.4} />
        </mesh>
      ))}

      <group ref={ring} position={[0.02, 0.35, 0]}>
        <mesh geometry={geo.ringTrack}><meshBasicMaterial color={COL.buyer} transparent opacity={0.35} /></mesh>
        <mesh geometry={geo.ringArc} rotation={[0, 0, Math.PI / 2]}><meshStandardMaterial color={COL.cherry} roughness={0.3} /></mesh>
      </group>

      <group ref={crate}>
        {crateSlats.map((s, i) => (
          <mesh key={i} geometry={geo.slat} position={s.p} scale={s.s}>
            <meshStandardMaterial {...std} color={s.dark ? COL.woodDark : COL.wood} roughness={0.85} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

export default function CherryCanvas({ signal, found, score, active }:
  { signal: React.RefObject<StageSignal>; found: number; score: number; active: boolean }) {
  return (
    <Canvas frameloop={active ? "always" : "never"} dpr={[1, 1.75]} camera={{ fov: 35, position: [0, 0, 4], near: 0.1, far: 50 }}
            gl={{ antialias: true, alpha: true, powerPreference: "low-power" }} aria-hidden>
      <hemisphereLight args={["#ffffff", "#f3c6cf", 1.25]} />
      <directionalLight position={[3, 5, 4]} intensity={2.3} />
      <directionalLight position={[-4, 2, -3]} intensity={0.9} color="#fda4af" />
      <Model signal={signal} found={found} score={score} />
    </Canvas>
  );
}
