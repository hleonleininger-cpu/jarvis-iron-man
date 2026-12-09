import { useEffect, useRef } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  PerspectiveCamera,
  Points,
  PointsMaterial,
  Scene,
  WebGLRenderer,
} from "three";
import { baseAmplitude, fibonacciSphere, levelStrength, ORB_COLORS, orbSpin, pointRadius, type Scheme } from "../orb";
import type { Ring } from "../state";

const POINTS = 2200;

interface Props {
  ring: Ring;
  scheme: Scheme;
  /** Aktueller Pegel des Sprachclients (0..7) mit Zeitpunkt, oder null. */
  level: { value: number; at: number } | null;
  now?: () => number;
  /** Ohne WebGL: zurück zum flachen Ring. */
  onFail: () => void;
}

/** Weiches Punktbild als Textur (runder Fleck mit Verlauf), damit die Punkte leuchten statt eckig zu sein. */
function dotTexture(): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const context = canvas.getContext("2d");
  if (context) {
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    gradient.addColorStop(0, "rgba(255,255,255,1)");
    gradient.addColorStop(0.35, "rgba(255,255,255,0.55)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
  }
  return new CanvasTexture(canvas);
}

/** Leuchtende Partikelkugel (M3.11): sie wallt mit dem Zustand und schlägt mit dem Pegel aus. */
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
    const fit = () => {
      const size = element.clientWidth || 480;
      renderer.setSize(size, size, false);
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
    camera.position.set(0, 0, 5.2);

    const base = fibonacciSphere(POINTS);
    const positions = new Float32Array(base.length);
    positions.set(base);
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new BufferAttribute(positions, 3));
    const texture = dotTexture();
    const material = new PointsMaterial({
      size: 0.075,
      map: texture,
      color: new Color(ORB_COLORS[live.current.scheme][live.current.ring]),
      transparent: true,
      depthWrite: false,
      blending: AdditiveBlending,
      sizeAttenuation: true,
    });
    const points = new Points(geometry, material);
    points.rotation.x = 0.3;
    scene.add(points);

    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const interval = still ? 250 : 33; // höchstens 30 Bilder je Sekunde, bei reduzierter Bewegung 4
    let frame = 0;
    let last = performance.now();
    let smooth = 0; // geglättete Pegelstärke, damit die Kugel nicht zuckt
    let spin = 0;
    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      if (time - last < interval || document.hidden) return;
      const seconds = Math.min(0.1, (time - last) / 1000);
      last = time;
      const { ring: current, scheme: colors, level: signal } = live.current;
      material.color.setHex(ORB_COLORS[colors][current]);
      const target = levelStrength(signal ? signal.value : null, signal ? now() - signal.at : 0);
      smooth += (target - smooth) * Math.min(1, seconds * 12);
      const amplitude = baseAmplitude(current) + smooth * 0.42;
      const t = still ? 0 : time / 1000;
      for (let i = 0; i < POINTS; i += 1) {
        const x = base[i * 3] ?? 0;
        const y = base[i * 3 + 1] ?? 0;
        const z = base[i * 3 + 2] ?? 0;
        const r = pointRadius(x, y, z, t, amplitude);
        positions[i * 3] = x * r;
        positions[i * 3 + 1] = y * r;
        positions[i * 3 + 2] = z * r;
      }
      geometry.attributes.position!.needsUpdate = true;
      if (!still) spin += seconds * orbSpin(current) * Math.PI * 2;
      points.rotation.y = spin;
      points.scale.setScalar(1 + smooth * 0.08);
      renderer.render(scene, camera);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      resize?.disconnect();
      renderer.domElement.removeEventListener("webglcontextlost", lost);
      geometry.dispose();
      material.dispose();
      texture.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [onFail, now]);

  return <div ref={host} className="orb" aria-hidden="true" />;
}
