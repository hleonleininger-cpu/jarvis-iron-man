import { useEffect, useRef } from "react";
import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  Line,
  LineBasicMaterial,
  PerspectiveCamera,
  Points,
  Scene,
  ShaderMaterial,
  Sprite,
  SpriteMaterial,
  WebGLRenderer,
} from "three";
import { headPoints, shade } from "../head";
import { accentFor, levelStrength, type Scheme } from "../orb";
import type { Ring } from "../state";

interface Props {
  ring: Ring;
  scheme: Scheme;
  level: { value: number; at: number } | null;
  now?: () => number;
  onFail: () => void;
}

const HEAD_VERTEX = `
uniform float uTime, uTalk, uHeight, uScan;
attribute float aRelief;
varying float vAlpha;
float square(float x) { return x * x; }
void main() {
  vec3 p = position;
  // Unterkiefer und Kinn bewegen sich beim Sprechen
  float jaw = smoothstep(0.08, -0.04, p.y) * smoothstep(-0.3, -0.16, p.y) * step(0.1, p.z);
  p.y -= jaw * uTalk * 0.09;
  p.x *= 1.0 + 0.006 * sin(uTime * 1.3 + p.y * 3.0);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vec3 n = normalize(normalMatrix * normalize(vec3(position.x, 0.12 * position.y, position.z)));
  float facing = abs(n.z);
  float rim = pow(max(1.0 - facing, 0.0), 2.0);
  float eye = exp(-square((abs(position.x) - 0.19) / 0.07) - square((position.y - 0.43) / 0.05)) * step(0.2, position.z);
  float scan = smoothstep(0.1, 0.0, abs(position.y - uScan));
  float back = smoothstep(-6.2, -4.7, mv.z);
  vAlpha = (0.3 + 0.95 * rim + 0.25 * facing) * mix(0.16, 1.0, back) + clamp(aRelief * 1.6, -0.4, 0.75) + scan * 0.5 + eye;
  vAlpha *= 1.7 * smoothstep(-1.66, -1.25, position.y);
  gl_PointSize = uHeight * (0.016 + 0.007 * eye) / -mv.z;
  gl_Position = projectionMatrix * mv;
}`;

const DOT_FRAGMENT = `
uniform vec3 uColor;
varying float vAlpha;
void main() {
  float d = length(gl_PointCoord - 0.5);
  gl_FragColor = vec4(uColor, smoothstep(0.5, 0.05, d) * vAlpha);
}`;

const SPARK_VERTEX = `
uniform float uTime, uHeight;
attribute float aSeed;
varying float vAlpha;
void main() {
  vec3 p = position;
  float u = fract(aSeed + uTime * (0.03 + 0.05 * fract(aSeed * 7.0)));
  p.y += u * 2.6;
  p.x += sin(u * 6.0 + aSeed * 30.0) * 0.16;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vAlpha = sin(3.14159 * u) * 0.8;
  gl_PointSize = uHeight * 0.02 / -mv.z;
  gl_Position = projectionMatrix * mv;
}`;

const ROWS = 34; // Linien der Wellenlandschaft
const COLUMNS = 150;

function glow(): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const context = canvas.getContext("2d");
  if (context) {
    const gradient = context.createRadialGradient(64, 64, 0, 64, 64, 64);
    gradient.addColorStop(0, "rgba(255,255,255,1)");
    gradient.addColorStop(0.2, "rgba(255,255,255,0.4)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, 128, 128);
  }
  return new CanvasTexture(canvas);
}

/** Das Gesicht (M17.11): Büste aus Lichtpunkten vor einer Wellenlandschaft, füllt den Hintergrund. */
export default function Head({ ring, scheme, level, now = Date.now, onFail }: Props) {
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
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 1.5));
    const scene = new Scene();
    const camera = new PerspectiveCamera(34, 1, 0.1, 100);
    camera.position.set(0, 0.05, 5.4);
    const uniforms = {
      uTime: { value: 0 },
      uTalk: { value: 0 },
      uHeight: { value: 800 },
      uScan: { value: 3 },
      uColor: { value: new Color() },
    };
    const gold = new Color(0xffb347);
    const additive = { transparent: true, depthWrite: false, blending: AdditiveBlending } as const;

    const headGeometry = new BufferGeometry();
    const points = headPoints();
    const light = new Float32Array(points.length / 3);
    for (let i = 0; i < light.length; i += 1) {
      if (points[i * 3 + 2]! > 0.1) light[i] = shade(points[i * 3]!, points[i * 3 + 1]!);
    }
    headGeometry.setAttribute("position", new BufferAttribute(points, 3));
    headGeometry.setAttribute("aRelief", new BufferAttribute(light, 1));
    const headMaterial = new ShaderMaterial({ uniforms, vertexShader: HEAD_VERTEX, fragmentShader: DOT_FRAGMENT, ...additive });
    const head = new Points(headGeometry, headMaterial);
    head.position.y = 0.12;

    const sparkCount = 260;
    const sparkPositions = new Float32Array(sparkCount * 3);
    const sparkSeeds = new Float32Array(sparkCount);
    for (let i = 0; i < sparkCount; i += 1) {
      const seed = (Math.sin(i * 12.9898) * 43758.5453) % 1;
      sparkSeeds[i] = Math.abs(seed);
      sparkPositions.set([((i % 40) / 40 - 0.5) * 5.2, -1.6, -0.4 - (i % 7) * 0.18], i * 3);
    }
    const sparkGeometry = new BufferGeometry();
    sparkGeometry.setAttribute("position", new BufferAttribute(sparkPositions, 3));
    sparkGeometry.setAttribute("aSeed", new BufferAttribute(sparkSeeds, 1));
    const sparkMaterial = new ShaderMaterial({
      uniforms: { uTime: uniforms.uTime, uHeight: uniforms.uHeight, uColor: { value: gold } },
      vertexShader: SPARK_VERTEX,
      fragmentShader: DOT_FRAGMENT,
      ...additive,
    });

    const terrain = Array.from({ length: ROWS }, (_, row) => {
      const geometry = new BufferGeometry();
      geometry.setAttribute("position", new BufferAttribute(new Float32Array(COLUMNS * 3), 3));
      const material = new LineBasicMaterial({ opacity: 0.08 + 0.3 * (row / ROWS), ...additive });
      const line = new Line(geometry, material);
      scene.add(line);
      return { geometry, material };
    });
    const shape = (seconds: number, loud: number) => {
      terrain.forEach(({ geometry }, row) => {
        const positions = geometry.getAttribute("position") as BufferAttribute;
        const depth = row / ROWS;
        for (let i = 0; i < COLUMNS; i += 1) {
          const x = (i / (COLUMNS - 1) - 0.5) * 10;
          const side = Math.min(1, Math.abs(x) / 2.6); // in der Mitte flach, außen Berge
          const wave =
            Math.sin(x * 1.7 + depth * 9 + seconds * 0.5) +
            0.6 * Math.sin(x * 3.9 - depth * 14 - seconds * 0.8) +
            0.35 * Math.sin(x * 8.3 + depth * 23 + seconds * 1.3);
          const height = Math.abs(wave) * side * (0.3 + 0.45 * loud) * (1 - 0.5 * depth);
          positions.setXYZ(i, x, -1.45 + height - depth * 0.35, -3.2 + depth * 3.1);
        }
        positions.needsUpdate = true;
      });
    };

    const glowMap = glow();
    const coreMaterial = new SpriteMaterial({ map: glowMap, opacity: 0.45, ...additive });
    const core = new Sprite(coreMaterial);
    core.position.set(0, 0.78, 0); // Stirn

    scene.add(head, new Points(sparkGeometry, sparkMaterial), core);

    const fit = () => {
      const width = element.clientWidth || 1200;
      const height = element.clientHeight || 800;
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      uniforms.uHeight.value = height * renderer.getPixelRatio();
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
    const pointer = { x: 0, y: 0 };
    const move = (event: PointerEvent) => {
      pointer.x = (event.clientX / Math.max(1, innerWidth)) * 2 - 1;
      pointer.y = (event.clientY / Math.max(1, innerHeight)) * 2 - 1;
    };
    addEventListener("pointermove", move);

    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    let frame = 0;
    let last = performance.now();
    let talk = 0;
    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      const { ring: current, scheme: colors, level: signal } = live.current;
      const calm = current === "idle" || current === "sleep" || current === "offline";
      if (time - last < (still ? 250 : calm ? 30 : 0) || document.hidden) return;
      const dt = Math.min(0.1, (time - last) / 1000);
      last = time;
      const seconds = still ? 0 : time / 1000;
      const heard = levelStrength(signal ? signal.value : null, signal ? now() - signal.at : 0);
      const spoken = current === "speaking" ? Math.abs(Math.sin(seconds * 9.4) * Math.sin(seconds * 2.3 + 1)) : 0;
      talk += (spoken - talk) * Math.min(1, dt * 18);
      uniforms.uTime.value = seconds;
      uniforms.uTalk.value = talk;
      uniforms.uScan.value = current === "thinking" || current === "executing" ? 1.3 - ((seconds * 0.8) % 3) : 3;
      uniforms.uColor.value.set(accentFor(colors, current, seconds));
      for (const line of terrain) line.material.color.copy(uniforms.uColor.value);
      coreMaterial.color.copy(uniforms.uColor.value);
      shape(seconds, Math.max(heard, talk * 0.8, current === "thinking" ? 0.35 : 0));
      const breathe = 0.5 + 0.5 * Math.sin(seconds * 1.4);
      core.scale.setScalar(0.55 + 0.12 * breathe + 0.45 * talk + (current === "thinking" ? 0.25 : 0));
      const dim = current === "offline" || current === "sleep" ? 0.45 : 1;
      renderer.domElement.style.opacity = String(dim);
      head.rotation.y = still ? 0 : Math.sin(seconds * 0.23) * 0.16 + pointer.x * 0.12;
      head.rotation.x = pointer.y * 0.05;
      renderer.render(scene, camera);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("pointermove", move);
      resize?.disconnect();
      renderer.domElement.removeEventListener("webglcontextlost", lost);
      headGeometry.dispose();
      headMaterial.dispose();
      sparkGeometry.dispose();
      sparkMaterial.dispose();
      for (const line of terrain) {
        line.geometry.dispose();
        line.material.dispose();
      }
      coreMaterial.dispose();
      glowMap.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [onFail, now]);

  return <div ref={host} className="head" aria-hidden="true" />;
}
