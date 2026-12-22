import { useEffect, useRef } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  Float32BufferAttribute,
  Group,
  IcosahedronGeometry,
  Line,
  LineBasicMaterial,
  LineSegments,
  PerspectiveCamera,
  Points,
  PointsMaterial,
  Scene,
  ShaderMaterial,
  Sprite,
  SpriteMaterial,
  WebGLRenderer,
  WireframeGeometry,
} from "three";
import { baseAmplitude, coreGlow, fibonacciSphere, levelStrength, ORB_ACCENT, ORB_COLORS, orbSpin, type Scheme } from "../orb";
import type { Ring } from "../state";

const POINTS = 2600;
const SPARKS = 56;

interface Props {
  ring: Ring;
  scheme: Scheme;
  /** Aktueller Pegel des Sprachclients (0..7) mit Zeitpunkt, oder null. */
  level: { value: number; at: number } | null;
  now?: () => number;
  /** Ohne WebGL: zurück zum flachen Ring. */
  onFail: () => void;
}

// Die Verformung der Kugel läuft auf der Grafikkarte: die CPU setzt je Bild nur ein paar Zahlen.
const VERTEX = `
uniform float uTime;
uniform float uAmp;
uniform float uSize;
uniform float uHeight;
uniform float uScan;
attribute float aSeed;
varying float vAlpha;
void main() {
  vec3 p = position;
  float wave = (sin(p.x * 3.1 + uTime * 1.7) + sin(p.y * 2.6 - uTime * 1.3) + sin(p.z * 3.7 + uTime * 0.9)) / 3.0;
  vec4 mv = modelViewMatrix * vec4(p * (1.0 + uAmp * wave), 1.0);
  float front = smoothstep(-6.9, -4.9, mv.z);
  float twinkle = 0.65 + 0.35 * sin(uTime * 2.0 + aSeed * 40.0);
  float scan = smoothstep(0.14, 0.0, abs(p.y - uScan));
  vAlpha = mix(0.22, 1.0, front) * twinkle + scan * 0.9;
  gl_PointSize = uSize * uHeight * 0.5 / -mv.z * (1.0 + scan * 1.2);
  gl_Position = projectionMatrix * mv;
}`;

const FRAGMENT = `
uniform vec3 uColor;
varying float vAlpha;
void main() {
  float d = length(gl_PointCoord - 0.5);
  float a = pow(smoothstep(0.5, 0.0, d), 1.6);
  gl_FragColor = vec4(uColor, a * vAlpha);
}`;

/** Weicher Leuchtfleck als Textur (Kern, Funken). */
function glowTexture(): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d");
  if (context) {
    const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, "rgba(255,255,255,1)");
    gradient.addColorStop(0.25, "rgba(255,255,255,0.45)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, 128, 128);
  }
  return new CanvasTexture(canvas);
}

/** Kreisbogen in der XY-Ebene; `sweep` in Bogenmaß. */
function arc(radius: number, start: number, sweep: number, segments = 96): BufferGeometry {
  const points: number[] = [];
  for (let i = 0; i <= segments; i += 1) {
    const angle = start + (sweep * i) / segments;
    points.push(Math.cos(angle) * radius, Math.sin(angle) * radius, 0);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(points, 3));
  return geometry;
}

/** Skalenstriche rund um den Kern: alle 5 Grad ein kurzer, alle 30 Grad ein langer Strich. */
function ticks(radius: number): BufferGeometry {
  const points: number[] = [];
  for (let degree = 0; degree < 360; degree += 5) {
    const angle = (degree * Math.PI) / 180;
    const length = degree % 30 === 0 ? 0.1 : 0.04;
    points.push(Math.cos(angle) * radius, Math.sin(angle) * radius, 0);
    points.push(Math.cos(angle) * (radius + length), Math.sin(angle) * (radius + length), 0);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(points, 3));
  return geometry;
}

/** Funken auf einer Kreisbahn mit etwas Streuung. */
function sparks(count: number, radius: number): BufferGeometry {
  const points: number[] = [];
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2 + Math.sin(i * 12.9898) * 0.3;
    const spread = 1 + Math.sin(i * 78.233) * 0.06;
    points.push(Math.cos(angle) * radius * spread, Math.sin(angle) * radius * spread, Math.sin(i * 3.7) * 0.05);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(points, 3));
  return geometry;
}

/**
 * Der holografische Kern (M3.11, überarbeitet): Partikelkugel mit Leuchtkern, Bogenringen,
 * Skalenring, goldenen Funken und Abtastlinie. Er wallt mit dem Zustand, schlägt mit dem Pegel aus
 * und läuft mit bis zu 60 Bildern je Sekunde, weil die Verformung auf der Grafikkarte passiert.
 */
export default function Orb({ ring, scheme, level, now = Date.now, onFail }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const live = useRef({ ring, scheme, level });
  useEffect(() => {
    live.current = { ring, scheme, level };
  }, [ring, scheme, level]);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ alpha: true, antialias: true });
    } catch {
      onFail();
      return;
    }
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2));
    const uniforms = {
      uTime: { value: 0 },
      uAmp: { value: 0.05 },
      uSize: { value: 0.085 },
      uHeight: { value: 600 },
      uScan: { value: 2 },
      uColor: { value: new Color(ORB_COLORS[live.current.scheme][live.current.ring]) },
    };
    const fit = () => {
      const size = element.clientWidth || 480;
      renderer.setSize(size, size, false);
      uniforms.uHeight.value = size * renderer.getPixelRatio();
    };
    fit();
    element.appendChild(renderer.domElement);
    const resize = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    resize?.observe(element);
    const lost = (event: Event) => {
      event.preventDefault();
      onFail();
    };
    renderer.domElement.addEventListener("webglcontextlost", lost);

    const scene = new Scene();
    const camera = new PerspectiveCamera(38, 1, 0.1, 100);
    camera.position.set(0, 0, 5.9);
    const glowMap = glowTexture();
    const accent = new Color(ORB_ACCENT[live.current.scheme]);

    // Kugel aus Punkten
    const base = fibonacciSphere(POINTS);
    const seeds = new Float32Array(POINTS);
    for (let i = 0; i < POINTS; i += 1) seeds[i] = (Math.sin(i * 12.9898) * 43758.5453) % 1;
    const sphereGeometry = new BufferGeometry();
    sphereGeometry.setAttribute("position", new BufferAttribute(base, 3));
    sphereGeometry.setAttribute("aSeed", new BufferAttribute(seeds, 1));
    const sphereMaterial = new ShaderMaterial({
      uniforms,
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      transparent: true,
      depthWrite: false,
      blending: AdditiveBlending,
    });
    const sphere = new Points(sphereGeometry, sphereMaterial);
    sphere.rotation.x = 0.3;

    // Gitter über der Kugel (Struktur des Hologramms)
    const meshGeometry = new WireframeGeometry(new IcosahedronGeometry(1.02, 2));
    const meshMaterial = new LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.045, blending: AdditiveBlending });
    const mesh = new LineSegments(meshGeometry, meshMaterial);

    // Leuchtkern
    const coreMaterial = new SpriteMaterial({ map: glowMap, color: 0x3fd0ff, transparent: true, opacity: 0.3, blending: AdditiveBlending, depthWrite: false });
    const core = new Sprite(coreMaterial);
    const hotMaterial = new SpriteMaterial({ map: glowMap, color: 0xffffff, transparent: true, opacity: 0.4, blending: AdditiveBlending, depthWrite: false });
    const hot = new Sprite(hotMaterial);

    // Bogenringe (Cyan) und goldener Ring, jeder in eigener Ebene und mit eigenem Tempo
    const ringDefs = [
      { radius: 1.3, start: 0.3, sweep: Math.PI * 1.55, gold: false, tilt: [1.15, 0.2], speed: 1.0, opacity: 0.55 },
      { radius: 1.52, start: 0, sweep: Math.PI * 0.62, gold: true, tilt: [1.35, -0.5], speed: -1.6, opacity: 0.85 },
      { radius: 1.52, start: Math.PI, sweep: Math.PI * 0.62, gold: true, tilt: [1.35, -0.5], speed: -1.6, opacity: 0.85 },
      { radius: 1.74, start: 0.8, sweep: Math.PI * 1.1, gold: false, tilt: [0.95, 0.9], speed: 0.6, opacity: 0.35 },
    ] as const;
    const rings: { group: Group; material: LineBasicMaterial; speed: number; gold: boolean; opacity: number }[] = [];
    const ringGroup = new Group();
    for (const def of ringDefs) {
      const material = new LineBasicMaterial({ color: def.gold ? accent : 0x3fd0ff, transparent: true, opacity: def.opacity, blending: AdditiveBlending });
      const group = new Group();
      group.add(new Line(arc(def.radius, def.start, def.sweep), material));
      group.rotation.x = def.tilt[0];
      group.rotation.y = def.tilt[1];
      ringGroup.add(group);
      rings.push({ group, material, speed: def.speed, gold: def.gold, opacity: def.opacity });
    }
    const tickMaterial = new LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.22, blending: AdditiveBlending });
    const tickRing = new LineSegments(ticks(1.84), tickMaterial);
    tickRing.rotation.x = 1.25;
    const sparkMaterial = new PointsMaterial({ size: 0.07, map: glowMap, color: accent, transparent: true, opacity: 0.9, depthWrite: false, blending: AdditiveBlending });
    const sparkRing = new Points(sparks(SPARKS, 1.52), sparkMaterial);
    sparkRing.rotation.x = 1.35;
    sparkRing.rotation.y = -0.5;

    scene.add(mesh, sphere, core, hot, ringGroup, tickRing, sparkRing);

    // leichte Mitbewegung mit dem Mauszeiger: Tiefe, ohne zu stören
    const pointer = { x: 0, y: 0 };
    const move = (event: PointerEvent) => {
      pointer.x = (event.clientX / Math.max(1, innerWidth)) * 2 - 1;
      pointer.y = (event.clientY / Math.max(1, innerHeight)) * 2 - 1;
    };
    addEventListener("pointermove", move);

    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const interval = still ? 250 : 0; // volle Bildrate der Anzeige (bis 60), bei reduzierter Bewegung 4
    const target = new Color();
    const accentTarget = new Color();
    let frame = 0;
    let last = performance.now();
    let smooth = 0; // geglättete Pegelstärke, damit die Kugel nicht zuckt
    let glow = 0.3;
    let spin = 0;
    let scan = 2;
    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      if (time - last < interval || document.hidden) return;
      const seconds = Math.min(0.1, (time - last) / 1000);
      last = time;
      const { ring: current, scheme: colors, level: signal } = live.current;
      const seconds0 = still ? 0 : time / 1000;

      // Farben gleiten zum Ziel statt zu springen
      target.setHex(ORB_COLORS[colors][current]);
      // Regenbogen: in gut 20 s einmal durch alle Farben; Fehler und Rückfrage behalten ihre Farbe
      if (colors === "regenbogen" && !["error", "confirm", "dictation", "offline"].includes(current))
        target.setHSL((seconds0 * 0.045) % 1, 0.95, 0.62);
      uniforms.uColor.value.lerp(target, Math.min(1, seconds * 6));
      accentTarget.setHex(current === "error" ? 0xff3b3b : ORB_ACCENT[colors]);
      accent.lerp(accentTarget, Math.min(1, seconds * 6));
      meshMaterial.color.copy(uniforms.uColor.value);
      tickMaterial.color.copy(uniforms.uColor.value);
      for (const item of rings) item.material.color.copy(item.gold ? accent : uniforms.uColor.value);

      const strength = levelStrength(signal ? signal.value : null, signal ? now() - signal.at : 0);
      smooth += (strength - smooth) * Math.min(1, seconds * 12);
      const flicker = current === "error" ? 0.5 + 0.5 * Math.sin(seconds0 * 38) : 0;
      uniforms.uTime.value = seconds0;
      uniforms.uAmp.value = baseAmplitude(current) + smooth * 0.42 + flicker * 0.06;

      // Abtastlinie nur bei Arbeit
      if (current === "thinking" || current === "executing") {
        scan += seconds * (current === "executing" ? 1.1 : 0.7);
        if (scan > 1.3) scan = -1.3;
      } else scan = 2;
      uniforms.uScan.value = scan;

      // Leuchtkern: ruhig atmen, mit Pegel und Zustand heller
      const breathe = 0.5 + 0.5 * Math.sin(seconds0 * (current === "idle" ? 1.1 : 2.4));
      glow += (coreGlow(current) - glow) * Math.min(1, seconds * 4);
      const energy = glow * (0.75 + 0.25 * breathe) + smooth * 0.5 + flicker * 0.25;
      coreMaterial.color.copy(uniforms.uColor.value);
      coreMaterial.opacity = Math.min(1, energy * 0.9);
      core.scale.setScalar(2.2 + energy * 1.6);
      hotMaterial.opacity = Math.min(1, energy * 0.7);
      hot.scale.setScalar(0.5 + energy * 0.9);

      if (!still) spin += seconds * orbSpin(current) * Math.PI * 2;
      sphere.rotation.y = spin;
      mesh.rotation.y = -spin * 0.6;
      mesh.rotation.x = 0.3;
      const fast = current === "executing" ? 2.2 : current === "thinking" ? 1.6 : 1;
      for (const item of rings) item.group.rotation.z += still ? 0 : seconds * item.speed * 0.5 * fast;
      tickRing.rotation.z += still ? 0 : seconds * 0.08 * fast;
      sparkRing.rotation.z += still ? 0 : seconds * -0.8 * fast;
      sparkMaterial.color.copy(accent);
      sparkMaterial.opacity = 0.55 + 0.35 * energy;
      ringGroup.rotation.x = pointer.y * 0.12;
      ringGroup.rotation.y = pointer.x * 0.12;
      sphere.rotation.x = 0.3 + pointer.y * 0.1;
      const pulse = 1 + smooth * 0.08;
      sphere.scale.setScalar(pulse);
      mesh.scale.setScalar(pulse);
      renderer.render(scene, camera);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("pointermove", move);
      resize?.disconnect();
      renderer.domElement.removeEventListener("webglcontextlost", lost);
      sphereGeometry.dispose();
      sphereMaterial.dispose();
      meshGeometry.dispose();
      meshMaterial.dispose();
      coreMaterial.dispose();
      hotMaterial.dispose();
      tickMaterial.dispose();
      tickRing.geometry.dispose();
      sparkMaterial.dispose();
      sparkRing.geometry.dispose();
      for (const item of rings) {
        item.material.dispose();
        for (const child of item.group.children) (child as Line).geometry.dispose();
      }
      glowMap.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [onFail, now]);

  return <div ref={host} className="orb" aria-hidden="true" />;
}
