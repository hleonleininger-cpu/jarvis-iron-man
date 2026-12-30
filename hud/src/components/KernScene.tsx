import { useEffect, useRef } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  Group,
  Line,
  Mesh,
  PerspectiveCamera,
  PlaneGeometry,
  Points,
  Scene,
  ShaderMaterial,
  WebGLRenderer,
} from "three";
import { DISTANCE, FOV } from "../flug";
import { createMeter, createPlayhead, INTRO_SECONDS, reveal, wantedTime, type Intro, type Stats } from "../intro";
import { createIntroWorld, watchShaders } from "../introWorld";
import { IS_MAC } from "../keys";
import { CLOUD_RADIUS, cloudPoints, CORE_RADIUS, CORE_SPOT, TEAM_SPOTS, type Lit } from "../kern";
import { accentFor, levelStrength } from "../orb";
import type { Ring } from "../state";

interface Props {
  ring: Ring;
  lit: Lit;
  tints: string[];
  level: { value: number; at: number } | null;
  now: () => number;
  /** Die laufende Öffnungs-Sequenz, sonst null. */
  intro: Intro | null;
  /** Das erste Bild der Sequenz steht. */
  onStage: () => void;
  onEnd: (problem: string) => void;
  onStats: (stats: Stats) => void;
  onFail: () => void;
}

const DOTS_VERTEX = `
uniform float uSize, uLit, uTime;
attribute float aSeed;
varying float vAlpha;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  float big = step(0.95, aSeed);
  float breathe = 0.85 + 0.15 * sin(uTime * (0.5 + aSeed) + aSeed * 40.0);
  vAlpha = (0.3 + 0.55 * fract(aSeed * 13.0) + 0.45 * big) * breathe * (1.0 + 0.7 * uLit);
  gl_PointSize = uSize * (0.6 + 0.8 * fract(aSeed * 7.0) + 1.6 * big) * (1.0 + 0.35 * uLit) * (${DISTANCE.toFixed(4)} / -mv.z);
  gl_Position = projectionMatrix * mv;
}`;

const DOTS_FRAGMENT = `
uniform vec3 uColor;
uniform float uFade;
varying float vAlpha;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = smoothstep(1.0, 0.15, d) * vAlpha * uFade;
  gl_FragColor = vec4(mix(uColor, vec3(1.0), smoothstep(0.55, 0.0, d) * 0.45), a);
}`;

const GLOW_VERTEX = `
varying vec2 vAt;
void main() {
  vAt = uv * 2.0 - 1.0;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

// uHeart: helles Zentrum (nur der Kern), uFade: Stärke des Scheins.
const GLOW_FRAGMENT = `
uniform vec3 uColor;
uniform float uHeart, uFade;
varying vec2 vAt;
void main() {
  float d = length(vAt);
  float halo = exp(-d * d * 9.0) * 0.45 + exp(-d * 3.8) * 0.18;
  float heart = uHeart * (exp(-d * d * 150.0) + 0.35 * exp(-d * d * 45.0));
  float edge = smoothstep(1.0, 0.6, d);
  vec3 rgb = uColor * halo * uFade + vec3(0.86, 0.98, 1.0) * heart;
  gl_FragColor = vec4(rgb * edge, 1.0);
}`;

// Bahnen und Verbindungen: aT läuft 0..1 an der Linie entlang.
const LINE_VERTEX = `
attribute float aT;
varying float vT, vDepth;
void main() {
  vT = aT;
  vec4 world = modelMatrix * vec4(position, 1.0);
  vDepth = clamp(0.5 + world.z * 1.3, 0.0, 1.0);
  gl_Position = projectionMatrix * viewMatrix * world;
}`;

// uFlow 0: Umlaufbahn (vorn heller, ein Lichtschweif kreist). uFlow 1: Verbindung zum Kern
// (an den Enden weich, bei Aktivität laufen Lichtpunkte).
const LINE_FRAGMENT = `
uniform vec3 uColor;
uniform float uTime, uLit, uFade, uFlow;
varying float vT, vDepth;
void main() {
  float orbit = (0.16 + 0.42 * vDepth) + 0.7 * pow(max(fract(vT - uTime), 0.0), 14.0);
  float ends = smoothstep(0.0, 0.3, vT) * smoothstep(1.0, 0.7, vT);
  float link = ends * (0.28 + uLit * (0.35 + 0.9 * pow(max(fract(vT * 2.0 - uTime), 0.0), 8.0)));
  gl_FragColor = vec4(uColor, mix(orbit, link, uFlow) * uFade);
}`;

const rgb = (color: Color, value: string) =>
  color.setRGB(parseInt(value.slice(1, 3), 16) / 255, parseInt(value.slice(3, 5), 16) / 255, parseInt(value.slice(5, 7), 16) / 255);

const material = (vertexShader: string, fragmentShader: string, uniforms: Record<string, number> = {}) =>
  new ShaderMaterial({
    vertexShader,
    fragmentShader,
    uniforms: {
      uColor: { value: new Color() },
      ...Object.fromEntries(Object.entries(uniforms).map(([key, value]) => [key, { value }])),
    },
    transparent: true,
    depthWrite: false,
    depthTest: false,
    blending: AdditiveBlending,
  });

/** Punkte mit festem Zufallswert je Punkt. */
function dots(positions: Float32Array, size: number): Points<BufferGeometry, ShaderMaterial> {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  const seeds = Float32Array.from({ length: positions.length / 3 }, (_, i) => (i * 0.6180339887) % 1);
  geometry.setAttribute("aSeed", new BufferAttribute(seeds, 1));
  const found = new Points(geometry, material(DOTS_VERTEX, DOTS_FRAGMENT, { uSize: size, uLit: 0, uTime: 0, uFade: 1 }));
  found.frustumCulled = false;
  return found;
}

function line(points: number, at: (t: number) => [number, number, number], flow: number) {
  const positions = new Float32Array((points + 1) * 3);
  const along = new Float32Array(points + 1);
  for (let i = 0; i <= points; i++) {
    positions.set(at(i / points), i * 3);
    along[i] = i / points;
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(positions, 3));
  geometry.setAttribute("aT", new BufferAttribute(along, 1));
  const found = new Line(geometry, material(LINE_VERTEX, LINE_FRAGMENT, { uTime: 0, uLit: 0, uFade: 1, uFlow: flow }));
  found.frustumCulled = false;
  return found;
}

const circle = (radius: number) => (t: number): [number, number, number] => [
  radius * Math.cos(t * Math.PI * 2),
  0,
  radius * Math.sin(t * Math.PI * 2),
];

function glow(radius: number, heart: number) {
  const found = new Mesh(new PlaneGeometry(radius * 2, radius * 2), material(GLOW_VERTEX, GLOW_FRAGMENT, { uHeart: heart, uFade: 1 }));
  found.frustumCulled = false;
  return found;
}

/** Sterne: wenige, klein, in einer weiten Scheibe hinter allem. */
function starField(): Float32Array {
  const flat = cloudPoints(11, 420);
  for (let i = 0; i < flat.length; i += 3) {
    flat[i]! *= 4.2;
    flat[i + 1]! *= 2.6;
    flat[i + 2] = -1.5 + flat[i + 2]! * 0.8;
  }
  return flat;
}

/** Neigung (x, z) und Halbmesser der Bahnen um den Kern, in Kernradien; dazu Umlauftempo. */
const ORBITS = [
  { tilt: 0.34, roll: -0.32, radius: 1.75, speed: 0.045 },
  { tilt: 0.3, roll: 0.55, radius: 2.3, speed: -0.03 },
  { tilt: 1.15, roll: 1.25, radius: 1.45, speed: 0.06 },
  { tilt: 0.2, roll: 0.08, radius: 2.85, speed: 0.018 },
];

function build() {
  const scene = new Scene();
  const stars = dots(starField(), 1.5);
  rgb(stars.material.uniforms.uColor!.value as Color, "#9fc4e8");
  stars.material.uniforms.uFade!.value = 0.55;
  const nebula = glow(1.9, 0);
  rgb(nebula.material.uniforms.uColor!.value as Color, "#0e3a66");
  nebula.material.uniforms.uFade!.value = 0.42;

  const core = new Group();
  const halo = glow(CORE_RADIUS * 3.6, 1);
  const shell = dots(
    cloudPoints(5, 900).map((v) => v * CORE_RADIUS),
    2.1,
  );
  const inner = dots(
    cloudPoints(9, 500).map((v) => v * CORE_RADIUS * 0.55),
    2.4,
  );
  const orbits = ORBITS.map(({ tilt, roll, radius, speed }) => {
    const frame = new Group();
    frame.rotation.set(tilt, 0, roll);
    const path = line(220, circle(CORE_RADIUS * radius), 0);
    const bead = dots(new Float32Array(3), 6.5);
    frame.add(path, bead);
    core.add(frame);
    return { path, bead, radius: CORE_RADIUS * radius, speed };
  });
  core.add(halo, shell, inner);

  const team = TEAM_SPOTS.map((spot, i) => {
    const group = new Group();
    const cloud = dots(
      cloudPoints(i + 1, 1100).map((v) => v * CLOUD_RADIUS),
      2.0,
    );
    const haze = glow(CLOUD_RADIUS * 1.9, 0);
    const ring = line(120, circle(CLOUD_RADIUS * 1.25), 0);
    ring.rotation.set(0.38 + i * 0.1, 0, [0.4, -0.35, 0.2, -0.2][i] ?? 0);
    group.add(haze, cloud, ring);
    const link = line(90, () => [0, 0, 0], 1);
    scene.add(link);
    return { spot, group, cloud, haze, ring, link, lit: 0 };
  });

  scene.add(nebula, stars, ...team.map((member) => member.group), core);
  return { scene, stars, nebula, core, halo, shell, inner, orbits, team };
}

/** Verbindung vom Rand des Kerns bis kurz vor die Wolke, leicht gebogen. */
function bend(geometry: BufferGeometry, from: [number, number], to: [number, number], side: number) {
  const position = geometry.getAttribute("position") as BufferAttribute;
  const dx = to[0] - from[0];
  const dy = to[1] - from[1];
  const length = Math.hypot(dx, dy) || 1;
  const start = Math.min(0.4, (CORE_RADIUS * 0.9) / length);
  const end = Math.max(0.6, 1 - (CLOUD_RADIUS * 0.6) / length);
  const via = [from[0] + dx / 2 - (dy / length) * 0.14 * side, from[1] + dy / 2 + (dx / length) * 0.14 * side];
  for (let i = 0; i < position.count; i++) {
    const u = start + (end - start) * (i / (position.count - 1));
    position.setXYZ(
      i,
      (1 - u) ** 2 * from[0] + 2 * (1 - u) * u * via[0]! + u * u * to[0],
      (1 - u) ** 2 * from[1] + 2 * (1 - u) * u * via[1]! + u * u * to[1],
      0,
    );
  }
  position.needsUpdate = true;
}

const REVEALED = { core: 1, orbits: 1, stars: 1, team: TEAM_SPOTS.map(() => 1), links: TEAM_SPOTS.map(() => 1) };
const HIDDEN = { core: 0, orbits: 0, stars: 0, team: TEAM_SPOTS.map(() => 0), links: TEAM_SPOTS.map(() => 0) };
/** Länger wartet das erste Bild nicht auf die Übersetzung der Programme. */
const READY_MS = 4000;

/** Die gezeichnete Kern-Ansicht (WebGL2). Ohne sie bleibt das ruhige SVG-Bild. */
export default function KernScene(props: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live = useRef(props);
  useEffect(() => {
    live.current = props;
  });
  const { onFail } = props;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ canvas, antialias: true, alpha: false });
    } catch {
      onFail();
      return;
    }
    renderer.setClearColor(0x02040a, 1); // Color rechnet selbst in den Farbraum um
    const world = build();
    const camera = new PerspectiveCamera(FOV, 1, 0.1, 30);
    camera.position.z = DISTANCE;
    const lost = () => onFail();
    canvas.addEventListener("webglcontextlost", lost);
    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const started = performance.now();
    let frame = 0;
    let last = -Infinity;
    let jarvisLit = 0;
    let layout = "";
    // Teile der Öffnungs-Sequenz: nur solange sie läuft.
    let opening: { id: number; world: ReturnType<typeof createIntroWorld>; ready: boolean; playhead: ReturnType<typeof createPlayhead>; meter: ReturnType<typeof createMeter> } | null = null;
    let calm = false; // die Kamera steht noch nicht an ihrem Platz
    let failed = -1; // diese Sequenz ist fertig oder an der Grafik gescheitert
    let shader = "";
    watchShaders(renderer, (text) => (shader ||= text));
    const close = () => {
      opening?.world.dispose(); // Speicher der Sequenz freigeben
      opening = null;
    };
    const open = (id: number) => {
      const made = { id, world: createIntroWorld(renderer, camera, IS_MAC), ready: false, playhead: createPlayhead(), meter: createMeter() };
      world.scene.add(made.world.overlay);
      const go = () => (made.ready = true);
      // Ein Fehler dabei zeigt sich beim Zeichnen noch einmal und wird dort gemeldet.
      void Promise.race([made.world.ready(), new Promise((resolve) => setTimeout(resolve, READY_MS))]).then(go, go);
      return made;
    };

    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      if (document.hidden || time - last < (live.current.intro ? 0 : still ? 250 : 32)) return;
      const passed = (time - last) / 1000;
      const dt = Math.min(0.1, passed);
      last = time;
      const { ring, lit, tints, level, now, intro } = live.current;
      const width = canvas.clientWidth || 1;
      const height = canvas.clientHeight || 1;
      const ratio = Math.min(globalThis.devicePixelRatio || 1, 1.5);
      const aspect = width / height;
      const scale = Math.min(1, aspect); // hochkant wird alles kleiner, nichts fällt aus dem Bild
      // Punktgrößen in Bildpunkten, an ein 900 Punkte hohes Fenster angelehnt
      const pixels = ratio * Math.max(0.7, Math.min(height, width) / 900);
      let moved = false;
      if (layout !== `${width}x${height}x${ratio}`) {
        layout = `${width}x${height}x${ratio}`;
        renderer.setPixelRatio(ratio);
        renderer.setSize(width, height, false);
        camera.aspect = aspect;
        camera.updateProjectionMatrix();
        moved = true;
      }
      if (moved) {
        world.core.position.set(CORE_SPOT.x * aspect, CORE_SPOT.y, 0);
        world.core.scale.setScalar(scale);
        world.nebula.position.set(CORE_SPOT.x * aspect, CORE_SPOT.y, -0.4);
        world.team.forEach(({ spot, group, link }, i) => {
          group.position.set(spot.x * aspect, spot.y, 0);
          bend(link.geometry, [CORE_SPOT.x * aspect, CORE_SPOT.y], [spot.x * aspect, spot.y], i % 2 ? -1 : 1);
        });
      }
      let shown = REVEALED;
      let playing = intro !== null && failed !== intro.id;
      if (playing && intro) {
        shown = HIDDEN; // bis zum ersten Bild steht der Vorspann davor (KernView)
        try {
          if (opening?.id !== intro.id) {
            close();
            opening = open(intro.id);
          }
          if (opening.ready) {
            const first = intro.staged === null;
            const t = opening.playhead(first ? 0 : dt, wantedTime(intro, performance.now()));
            renderer.autoClear = true;
            opening.world.render({
              t: Math.min(t, INTRO_SECONDS),
              variant: intro.variant,
              dt,
              width,
              height,
              ratio,
              pixels,
              team: TEAM_SPOTS.map((spot, i) => ({ at: [spot.x * aspect, spot.y], color: tints[i] ?? "#5fd4ff" })),
            });
            if (shader) throw new Error(shader);
            if (first) live.current.onStage();
            else live.current.onStats(opening.meter(passed, opening.world.level()));
            shown = reveal(intro.variant, t);
            if (t >= INTRO_SECONDS) {
              failed = intro.id; // fertig: dieselbe Sequenz nicht noch einmal öffnen
              live.current.onEnd("");
              playing = false;
            }
          }
        } catch (error) {
          // Kann die Grafik den Flug nicht, erscheint die Kern-Ansicht trotzdem, mit Grund im Protokoll.
          failed = intro.id;
          shader = "";
          shown = REVEALED;
          playing = false;
          live.current.onEnd(String(error));
        }
        calm = true;
      }
      if (!playing) {
        close();
        if (calm) {
          camera.position.set(0, 0, DISTANCE);
          camera.lookAt(0, 0, 0);
          camera.fov = FOV;
          camera.updateProjectionMatrix();
          calm = false;
        }
      }
      // Die Kern-Ansicht leuchtet nur (additiv): sie legt sich über das fertige Flugbild.
      renderer.autoClear = !opening?.ready;
      const t = still ? 14 : (time - started) / 1000;
      const ease = still ? 1 : 1 - Math.exp(-dt / 0.35);
      const voice = level ? levelStrength(level.value, now() - level.at) : 0;
      const offline = ring === "offline";
      jarvisLit += ((lit.jarvis ? 1 : 0) - jarvisLit) * ease;
      const beat = still ? 0 : jarvisLit * (0.05 * Math.sin(t * 5) + 0.12 * voice);
      const accent = accentFor("cyan", ring, t);

      const set = (target: { material: ShaderMaterial }, values: Record<string, number>, color?: string) => {
        for (const [key, value] of Object.entries(values)) target.material.uniforms[key]!.value = value;
        if (color) rgb(target.material.uniforms.uColor!.value as Color, color);
      };
      set(world.stars, { uSize: 1.5 * pixels, uTime: t, uFade: 0.55 * shown.stars });
      set(world.nebula, { uFade: 0.42 * shown.stars });
      // Der Kern zündet, sobald er steht: kurzes Aufleuchten, das bis zur Landung abklingt.
      const ignite = 4 * shown.core * (1 - shown.core);
      set(world.halo, { uFade: ((offline ? 0.3 : 0.75 + 0.6 * jarvisLit) + beat) * shown.core + ignite, uHeart: (offline ? 0.3 : 0.85 + 0.15 * jarvisLit) * shown.core }, accent);
      world.halo.scale.setScalar(1 + 0.12 * jarvisLit + beat);
      for (const [points, size] of [
        [world.shell, 2.1],
        [world.inner, 2.4],
      ] as const) {
        set(points, { uSize: size * pixels, uLit: jarvisLit, uTime: t, uFade: (offline ? 0.35 : 0.85) * shown.core }, accent);
      }
      world.shell.rotation.set(0.35, t * (0.07 + 0.12 * jarvisLit), 0);
      world.inner.rotation.set(-0.4, -t * (0.11 + 0.16 * jarvisLit), 0);
      world.orbits.forEach(({ path, bead, radius, speed }, i) => {
        const turn = (((t * speed + i * 0.31) % 1) + 1) % 1;
        set(path, { uTime: turn, uFade: ((offline ? 0.3 : 0.75) + 0.25 * jarvisLit) * shown.orbits }, accent);
        const [x, y, z] = circle(radius)(turn);
        bead.position.set(x, y, z);
        set(bead, { uSize: 6.5 * pixels, uFade: (offline ? 0.3 : 1) * shown.orbits }, accent);
      });
      // die Bahnen kippen kaum merklich: Bewegung ohne Unruhe
      world.core.rotation.y = Math.sin(t * 0.05) * 0.35;
      world.core.rotation.x = Math.sin(t * 0.037) * 0.08;

      world.team.forEach((member, i) => {
        member.lit += ((lit.agent === member.spot.name ? 1 : 0) - member.lit) * ease;
        const on = member.lit;
        const color = offline ? "#5a6b78" : (tints[i] ?? accent);
        const pulse = still ? 0 : on * (0.06 * Math.sin(t * 5) + 0.14 * voice);
        const born = shown.team[i]!;
        member.group.scale.setScalar(scale * (1 + 0.2 * on + pulse) * (0.35 + 0.65 * born));
        member.cloud.rotation.set(0.25, t * (0.05 + 0.2 * on) + i * 2, 0.1 * i);
        set(member.cloud, { uSize: 2.0 * pixels, uLit: on, uTime: t, uFade: (offline ? 0.4 : 0.72 + 0.28 * on) * born }, color);
        set(member.haze, { uFade: (0.2 + 0.75 * on + pulse) * born + 2.5 * born * (1 - born) }, color);
        set(member.ring, { uTime: (t * 0.04 + i * 0.4) % 1, uFade: (0.4 + 0.6 * on) * born }, color);
        set(member.link, { uTime: (t * 0.55) % 1, uLit: on, uFade: (offline ? 0.25 : 1) * shown.links[i]! }, color);
      });
      renderer.render(world.scene, camera);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      canvas.removeEventListener("webglcontextlost", lost);
      close();
      world.scene.traverse((object) => {
        const part = object as Partial<Mesh<BufferGeometry, ShaderMaterial>>;
        part.geometry?.dispose();
        part.material?.dispose();
      });
      renderer.dispose();
      // Den Grafik-Kontext erst freigeben, wenn die Fläche wirklich weg ist (nicht beim Neustart des Effekts).
      queueMicrotask(() => {
        if (!canvas.isConnected) renderer.forceContextLoss();
      });
    };
  }, [onFail]);

  return <canvas ref={canvasRef} className="kern-canvas" />;
}
