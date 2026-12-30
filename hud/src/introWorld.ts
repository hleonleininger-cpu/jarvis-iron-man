// Die Teile, die es nur während der Öffnungs-Sequenz gibt: Partikel-Hologramm, Messringe,
// Lichtbögen, Impuls und Lichtbahnen. Alles eigenes Bild aus Formeln, keine Dateien. Nach der
// Sequenz gibt dispose() den Speicher frei.

import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  Group,
  Line,
  Mesh,
  PlaneGeometry,
  Points,
  RingGeometry,
  ShaderMaterial,
  Vector3,
  type IUniform,
} from "three";
import { ARRIVE_AT, DECIDE_AT, IMPACT_AT, pulse, ramp, SEND_AT, swarmCount, TRAIL_SECONDS, trailStart, type Variant } from "./intro";
import { cloudPoints, CORE_RADIUS } from "./kern";

const TAU = Math.PI * 2;
const CYAN = "#5fd4ff";
const DEEP = "#2b7bd8";

function glowing(vertexShader: string, fragmentShader: string, uniforms: Record<string, unknown>) {
  return new ShaderMaterial({
    vertexShader,
    fragmentShader,
    uniforms: Object.fromEntries(Object.entries(uniforms).map(([key, value]) => [key, { value }])) as Record<string, IUniform>,
    transparent: true,
    depthWrite: false,
    depthTest: false,
    side: DoubleSide,
    blending: AdditiveBlending,
  });
}

const put = (material: ShaderMaterial, values: Record<string, number>) => {
  for (const [key, value] of Object.entries(values)) material.uniforms[key]!.value = value;
};

function points(attributes: Record<string, [Float32Array, number]>, material: ShaderMaterial) {
  const geometry = new BufferGeometry();
  for (const [name, [data, size]] of Object.entries(attributes)) geometry.setAttribute(name, new BufferAttribute(data, size));
  const found = new Points(geometry, material);
  found.frustumCulled = false;
  return found;
}

const PLANE_VERTEX = `
varying vec2 vAt;
void main() {
  vAt = uv * 2.0 - 1.0;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

function plane(width: number, height: number, fragment: string, uniforms: Record<string, unknown>) {
  const found = new Mesh(new PlaneGeometry(width, height), glowing(PLANE_VERTEX, fragment, uniforms));
  found.frustumCulled = false;
  return found;
}

// Ein Messring auf einer Scheibe: Haarlinie (auf Wunsch in Segmenten), Skalenstriche, Zeichenbogen
// mit hellem Kopf und ein umlaufender Lichtfleck. Radius in Einheiten der Scheibe (-1..1).
const DIAL_FRAGMENT = `
uniform vec3 uColor;
uniform float uAlpha, uR, uWidth, uTicks, uTickLen, uSegments, uFill, uSweep, uTurn, uScan;
varying vec2 vAt;
void main() {
  float r = length(vAt);
  float px = fwidth(r) + 1e-5;
  float a = fract(atan(vAt.y, vAt.x) / ${TAU.toFixed(6)} - uTurn);
  float off = abs(r - uR);
  float line = 1.0 - smoothstep(uWidth * 0.5, uWidth * 0.5 + px * 1.4, off);
  float glow = exp(-off / (uWidth + 0.012)) * 0.16;
  float drawn = step(a, uSweep);
  float seg = uSegments < 0.5 ? 1.0 : step(fract(a * uSegments), uFill);
  float ticks = 0.0;
  if (uTicks > 0.5) {
    float at = a * uTicks;
    float major = step(mod(floor(at + 0.5), 10.0), 0.5);
    float len = uTickLen * (1.0 + 1.4 * major);
    float gap = abs(fract(at + 0.5) - 0.5) / uTicks * ${TAU.toFixed(6)} * r;
    float band = step(uR - len - 0.014, r) * step(r, uR - 0.014);
    ticks = (1.0 - smoothstep(px * 0.3, px * 1.5, gap)) * band * (0.45 + 0.55 * major);
  }
  float head = uSweep < 0.999 ? exp(-abs(a - uSweep) * 70.0) * line * 2.0 : 0.0;
  float scan = pow(fract(a - uScan), 9.0);
  float body = (line * seg * (0.55 + 0.9 * scan) + glow * seg * (0.6 + 1.4 * scan) + ticks * 0.8) * drawn + head;
  vec3 rgb = mix(uColor, vec3(1.0), clamp(head * 0.6 + line * scan, 0.0, 0.8));
  gl_FragColor = vec4(rgb, body * uAlpha);
}`;

interface DialSpec {
  /** Halbmesser in halben Bildhöhen. */
  r: number;
  width?: number;
  ticks?: number;
  tickLen?: number;
  segments?: number;
  fill?: number;
  color?: string;
  alpha: number;
  /** Umdrehungen je Sekunde. */
  spin: number;
  /** Wann der Ring gezeichnet wird. */
  from: number;
  /** Schräglage, bevor die Ringe einrasten. */
  tilt: [number, number];
}

const DIALS: DialSpec[] = [
  { r: 0.27, width: 0.0022, alpha: 0.9, spin: 0.22, from: 0.55, tilt: [1.15, 0.3], segments: 3, fill: 0.72 },
  { r: 0.345, ticks: 120, tickLen: 0.014, alpha: 0.75, spin: -0.09, from: 0.75, tilt: [-0.9, 0.7] },
  { r: 0.405, width: 0.012, segments: 48, fill: 0.55, alpha: 0.32, spin: 0.06, from: 0.95, tilt: [0.7, -1.0], color: DEEP },
  { r: 0.5, width: 0.0018, alpha: 0.85, spin: -0.14, from: 1.1, tilt: [-1.25, -0.25], segments: 2, fill: 0.86 },
  { r: 0.59, ticks: 240, tickLen: 0.012, alpha: 0.55, spin: 0.035, from: 1.3, tilt: [0.95, 0.85] },
  { r: 0.665, width: 0.02, segments: 5, fill: 0.16, alpha: 0.5, spin: -0.17, from: 1.55, tilt: [-0.55, 1.05] },
  { r: 0.76, width: 0.0012, segments: 180, fill: 0.3, alpha: 0.6, spin: 0.028, from: 1.7, tilt: [0.45, -0.65] },
  { r: 0.845, ticks: 72, tickLen: 0.02, width: 0.0016, alpha: 0.4, spin: -0.02, from: 1.9, tilt: [-0.35, -0.55] },
  { r: 1.18, width: 0.0012, segments: 4, fill: 0.6, alpha: 0.3, spin: 0.012, from: 2.1, tilt: [0.2, 0.3] },
  { r: 1.52, ticks: 360, tickLen: 0.012, width: 0.001, alpha: 0.2, spin: -0.008, from: 2.3, tilt: [-0.14, -0.2], color: DEEP },
];

function dial(spec: DialSpec) {
  const extent = spec.r + 0.09;
  // Nur der schmale Kreisring wird gerastert, nicht das ganze Quadrat (schont die Grafik).
  const inner = Math.max(0.01, spec.r - 0.09 - (spec.tickLen ?? 0) * 2.4);
  const material = glowing(PLANE_VERTEX, DIAL_FRAGMENT, {
    uColor: new Color(spec.color ?? CYAN),
    uAlpha: 0,
    uR: spec.r / extent,
    uWidth: (spec.width ?? 0.0016) / extent,
    uTicks: spec.ticks ?? 0,
    uTickLen: (spec.tickLen ?? 0) / extent,
    uSegments: spec.segments ?? 0,
    uFill: spec.fill ?? 1,
    uSweep: 0,
    uTurn: 0,
    uScan: 0,
  });
  const mesh = new Mesh(new RingGeometry(inner, extent, 128), material); // uv wie beim Quadrat
  mesh.frustumCulled = false;
  return mesh;
}

// Tausende Lichtpunkte: aus der Tiefe (aDeep) ins Hologramm (aShell), dann in den Kern (aCore).
const SWARM_VERTEX = `
uniform float uGather, uCollapse, uPinch, uSpin, uSize, uFar, uTime;
attribute vec3 aDeep, aShell, aCore;
attribute float aSeed;
varying float vAlpha, vWhite;
vec3 turn(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
void main() {
  float g = clamp(uGather * 1.7 - fract(aSeed * 7.31) * 0.7, 0.0, 1.0);
  g = 1.0 - pow(1.0 - g, 3.0);
  float k = clamp(uCollapse * 1.5 - fract(aSeed * 11.7) * 0.5, 0.0, 1.0);
  k = k * k * (3.0 - 2.0 * k);
  vec3 p = mix(aDeep * uFar, aShell, g);
  p = turn(p, (1.0 - g) * 2.6 + uSpin * (0.5 + 0.5 * step(0.45, fract(aSeed * 3.7))));
  // Atmen: kleine Wellen über die Oberfläche, damit das Gebilde lebt
  p *= 1.0 + 0.045 * sin(uTime * 3.0 + aShell.y * 17.0 + aShell.x * 9.0) * g * (1.0 - k);
  p = mix(p, turn(aCore, uSpin * 0.8) * uPinch, k);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  float big = step(0.975, aSeed);
  float twinkle = 0.75 + 0.25 * sin(uTime * (2.0 + fract(aSeed * 5.0) * 4.0) + aSeed * 60.0);
  vAlpha = (0.32 + 0.68 * fract(aSeed * 13.0) + 0.4 * big) * twinkle * (0.3 + 0.7 * g);
  vWhite = big + 0.5 * step(0.8, fract(aSeed * 17.0));
  gl_PointSize = uSize * (0.55 + 0.9 * fract(aSeed * 5.0) + 2.4 * big) * clamp(3.7 / -mv.z, 0.3, 3.0);
  gl_Position = projectionMatrix * mv;
}`;

const SWARM_FRAGMENT = `
uniform float uAlpha;
varying float vAlpha, vWhite;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = (smoothstep(1.0, 0.0, d) * 0.75 + smoothstep(0.55, 0.0, d) * 0.75) * vAlpha * uAlpha;
  vec3 rgb = mix(vec3(0.22, 0.68, 1.0), vec3(0.93, 0.99, 1.0), clamp(vWhite, 0.0, 1.0));
  gl_FragColor = vec4(rgb, a);
}`;

/** Hologramm: Kugelschale, zwei schräge Ringe, Spindel; Herkunft in einer tiefen Spirale. */
function swarm(count: number) {
  const deep = new Float32Array(count * 3);
  const shell = new Float32Array(count * 3);
  const core = cloudPoints(21, count).map((v) => v * CORE_RADIUS);
  const seeds = new Float32Array(count);
  const spread = cloudPoints(37, count);
  for (let i = 0; i < count; i++) {
    const s = (i * 0.6180339887) % 1;
    const u = (i * 0.7548776662) % 1;
    const v = (i * 0.569840291) % 1;
    seeds[i] = s;
    const arm = Math.floor(u * 4);
    const out = 1.2 + 3.2 * v;
    const angle = (arm / 4) * TAU + out * 1.7 + (s - 0.5) * 0.5;
    deep.set(
      [out * Math.cos(angle) + spread[i * 3]! * 0.35, spread[i * 3 + 1]! * 0.9 * (out / 3), out * Math.sin(angle) * 0.8 - 0.8],
      i * 3,
    );
    const kind = i % 20;
    if (kind < 11) {
      // Kugel aus Breitenkreisen: wirkt vermessen statt wolkig
      const lat = (Math.round(v * 22) / 22 - 0.5) * Math.PI * 0.96;
      const lon = u * TAU;
      shell.set([0.44 * Math.cos(lat) * Math.cos(lon), 0.44 * Math.sin(lat), 0.44 * Math.cos(lat) * Math.sin(lon)], i * 3);
    } else if (kind < 17) {
      const band = kind < 14 ? 1 : -1;
      const radius = 0.62 + (s - 0.5) * 0.06 * (1 + 2 * v);
      const x = radius * Math.cos(u * TAU);
      const z = radius * Math.sin(u * TAU);
      shell.set([x, z * 0.34 * band + (v - 0.5) * 0.012, z * 0.94], i * 3);
    } else {
      const h = v * 2 - 1;
      const radius = 0.02 + 0.12 * h * h * h * h;
      shell.set([radius * Math.cos(u * TAU), h * 0.78, radius * Math.sin(u * TAU)], i * 3);
    }
  }
  return points(
    { position: [new Float32Array(count * 3), 3], aDeep: [deep, 3], aShell: [shell, 3], aCore: [core, 3], aSeed: [seeds, 1] },
    glowing(SWARM_VERTEX, SWARM_FRAGMENT, { uGather: 0, uCollapse: 0, uPinch: 1, uSpin: 0, uSize: 2, uFar: 1, uTime: 0, uAlpha: 0 }),
  );
}

// Komet: ein Kopf mit Schweif entlang einer Bézierkurve. uU läuft 0..1+uLength.
const COMET_VERTEX = `
uniform vec3 uFrom, uVia, uTo;
uniform float uU, uLength, uSize, uJitter;
attribute vec3 aOff;
attribute float aAge;
varying float vAlpha;
void main() {
  float u = uU - aAge * uLength;
  float t = clamp(u, 0.0, 1.0);
  vec3 p = mix(mix(uFrom, uVia, t), mix(uVia, uTo, t), t) + aOff * uJitter * sqrt(aAge);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  float live = step(0.0, u) * step(u, 1.0);
  vAlpha = pow(1.0 - aAge, 2.2) * live;
  gl_PointSize = uSize * (0.35 + 3.0 * pow(1.0 - aAge, 6.0) + 0.5 * fract(aAge * 91.0)) * clamp(3.7 / -mv.z, 0.3, 3.0);
  gl_Position = projectionMatrix * mv;
}`;

const COMET_FRAGMENT = `
uniform vec3 uColor;
uniform float uAlpha;
varying float vAlpha;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = smoothstep(1.0, 0.0, d) * vAlpha * uAlpha;
  gl_FragColor = vec4(mix(uColor, vec3(1.0), smoothstep(0.6, 0.0, d) * 0.7 * vAlpha), a);
}`;

function comet(count: number, color: string) {
  const ages = Float32Array.from({ length: count }, (_, i) => i / count);
  return points(
    { position: [new Float32Array(count * 3), 3], aAge: [ages, 1], aOff: [cloudPoints(53, count), 3] },
    glowing(COMET_VERTEX, COMET_FRAGMENT, {
      uFrom: new Vector3(),
      uVia: new Vector3(),
      uTo: new Vector3(),
      uColor: new Color(color),
      uU: 0,
      uLength: 0.6,
      uSize: 3,
      uJitter: 0.04,
      uAlpha: 0,
    }),
  );
}

function path(target: Points<BufferGeometry, ShaderMaterial>, from: number[], via: number[], to: number[]) {
  (target.material.uniforms.uFrom!.value as Vector3).fromArray(from);
  (target.material.uniforms.uVia!.value as Vector3).fromArray(via);
  (target.material.uniforms.uTo!.value as Vector3).fromArray(to);
}

// Warten am Mac: feine Ströme von links, die sich zur Mitte hin bündeln.
const STREAM_VERTEX = `
uniform float uTime, uSize, uReach;
uniform vec3 uFrom;
attribute float aSeed;
varying float vAlpha;
void main() {
  float u = fract(aSeed * 7.13 + uTime * (0.16 + 0.2 * fract(aSeed * 3.1)));
  float lane = floor(fract(aSeed * 5.77) * 14.0) / 13.0 - 0.5;
  float wide = (1.0 - u) * (1.0 - u);
  vec3 p = vec3(uFrom.x * (1.0 - u), lane * 2.2 * wide + 0.1 * sin(u * 3.14159) * lane * 4.0, -0.5 * wide + lane * 0.3);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vAlpha = smoothstep(0.0, 0.15, u) * smoothstep(1.0, 0.82, u) * (0.55 + 0.45 * fract(aSeed * 11.0)) * step(u, uReach);
  gl_PointSize = uSize * (0.6 + 0.8 * fract(aSeed * 9.0)) * clamp(3.7 / -mv.z, 0.3, 3.0);
  gl_Position = projectionMatrix * mv;
}`;

function stream(count: number) {
  const seeds = Float32Array.from({ length: count }, (_, i) => (i * 0.6180339887) % 1);
  return points(
    { position: [new Float32Array(count * 3), 3], aSeed: [seeds, 1] },
    glowing(STREAM_VERTEX, COMET_FRAGMENT, { uTime: 0, uSize: 2, uReach: 0, uFrom: new Vector3(), uColor: new Color(CYAN), uAlpha: 0 }),
  );
}

// Boden aus Kreisen und Speichen: gibt dem Raum Tiefe.
const FLOOR_FRAGMENT = `
uniform vec3 uColor;
uniform float uAlpha, uTime, uReach;
varying vec2 vAt;
void main() {
  float r = length(vAt);
  float a = atan(vAt.y, vAt.x) / ${TAU.toFixed(6)};
  float rings = abs(fract(r * 11.0 - uTime * 0.25) - 0.5) / 11.0;
  float spokes = abs(fract(a * 48.0) - 0.5) / 48.0 * ${TAU.toFixed(6)} * r;
  float px = fwidth(r) * 1.2 + 1e-5;
  float line = max(1.0 - smoothstep(0.0, px, rings), (1.0 - smoothstep(0.0, px, spokes)) * 0.6);
  float fade = smoothstep(0.04, 0.2, r) * smoothstep(min(1.0, uReach), 0.0, r);
  float wave = exp(-pow((r - fract(uTime * 0.45)) * 14.0, 2.0));
  gl_FragColor = vec4(uColor, line * fade * (1.0 + 2.5 * wave) * uAlpha);
}`;

// Lichtstreifen quer durch die Mitte (Zündung, Absprung, Einschlag) und weicher Schein.
const STREAK_FRAGMENT = `
uniform float uAlpha, uReach;
varying vec2 vAt;
void main() {
  float x = abs(vAt.x) / max(uReach, 0.001);
  float thin = exp(-abs(vAt.y) * 60.0) + 0.22 * exp(-abs(vAt.y) * 9.0);
  float a = thin * max(0.0, 1.0 - x * x) * uAlpha;
  gl_FragColor = vec4(mix(vec3(0.3, 0.75, 1.0), vec3(1.0), exp(-abs(vAt.y) * 40.0)), a);
}`;

const FLASH_FRAGMENT = `
uniform float uAlpha;
varying vec2 vAt;
void main() {
  float d = length(vAt);
  float a = (exp(-d * d * 60.0) + 0.45 * exp(-d * 6.0)) * smoothstep(1.0, 0.6, d) * uAlpha;
  gl_FragColor = vec4(mix(vec3(0.25, 0.7, 1.0), vec3(1.0), exp(-d * d * 30.0)), a);
}`;

// Weiter, leiser Schein hinter dem Hologramm: Luft und Tiefe.
const HAZE_FRAGMENT = `
uniform float uAlpha;
varying vec2 vAt;
void main() {
  float d = length(vAt);
  float a = (exp(-d * d * 5.0) - exp(-5.0)) * uAlpha;
  gl_FragColor = vec4(mix(vec3(0.02, 0.16, 0.42), vec3(0.1, 0.45, 0.75), exp(-d * d * 14.0)), max(a, 0.0));
}`;

// Unscharfe Lichtflecken nah und fern: bei der Kamerafahrt ziehen sie verschieden schnell vorbei.
const BOKEH_VERTEX = `
uniform float uTime, uSize;
attribute float aSeed;
varying float vAlpha;
void main() {
  vec3 p = position * vec3(3.4, 1.8, 2.4) + vec3(0.0, 0.0, -0.4);
  p.y += 0.05 * sin(uTime * 0.6 + aSeed * 30.0);
  p.x += uTime * 0.03 * (fract(aSeed * 9.0) - 0.5);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  float soft = step(0.82, fract(aSeed * 3.3));
  vAlpha = mix(0.55, 0.16, soft) * (0.6 + 0.4 * sin(uTime * 2.0 + aSeed * 50.0));
  gl_PointSize = uSize * mix(1.0 + 2.0 * fract(aSeed * 7.0), 9.0 + 14.0 * fract(aSeed * 11.0), soft) * clamp(3.7 / -mv.z, 0.3, 4.0);
  gl_Position = projectionMatrix * mv;
}`;

const ARC_VERTEX = `
attribute float aT;
varying float vT;
void main() {
  vT = aT;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

const ARC_FRAGMENT = `
uniform float uAlpha, uHead;
varying float vT;
void main() {
  float ends = smoothstep(0.0, 0.12, vT) * smoothstep(1.0, 0.7, vT);
  float run = exp(-abs(vT - uHead) * 9.0);
  gl_FragColor = vec4(mix(vec3(0.3, 0.75, 1.0), vec3(1.0), run), ends * (0.25 + 0.9 * run) * uAlpha);
}`;

// Funken auf den Lichtbögen: dieselben Punkte wie die Linie, als weiches Glimmen.
const SPARK_VERTEX = `
uniform float uSize, uHead;
attribute float aT;
varying float vAlpha;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  float run = exp(-abs(aT - uHead) * 7.0);
  vAlpha = (0.1 + 0.9 * run) * smoothstep(1.0, 0.75, aT);
  gl_PointSize = uSize * (1.0 + 3.0 * run) * clamp(3.7 / -mv.z, 0.3, 3.0);
  gl_Position = projectionMatrix * mv;
}`;

const ARC_POINTS = 36;

function arc() {
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(ARC_POINTS * 3), 3));
  geometry.setAttribute("aT", new BufferAttribute(Float32Array.from({ length: ARC_POINTS }, (_, i) => i / (ARC_POINTS - 1)), 1));
  const found = new Line(geometry, glowing(ARC_VERTEX, ARC_FRAGMENT, { uAlpha: 0, uHead: 0 }));
  found.frustumCulled = false;
  const sparks = new Points(geometry, glowing(SPARK_VERTEX, COMET_FRAGMENT, { uSize: 2, uHead: 0, uColor: new Color(CYAN), uAlpha: 0 }));
  sparks.frustumCulled = false;
  found.add(sparks);
  return found;
}

/** Ein Lichtbogen vom Kern zu einem Ring, leicht zitternd; alle paar Zehntel ein neuer Ort. */
function strike(line: Line<BufferGeometry, ShaderMaterial>, i: number, t: number) {
  const beat = t * 2.3 + i * 0.37;
  const n = Math.floor(beat);
  const at = ((i * 0.381966 + n * 0.754877) % 1) * TAU;
  const reach = [0.5, 0.59, 0.76, 0.845][(i + n) % 4]!;
  const bow = (i % 2 ? 1 : -1) * 0.55;
  const position = line.geometry.getAttribute("position") as BufferAttribute;
  for (let p = 0; p < ARC_POINTS; p++) {
    const u = p / (ARC_POINTS - 1);
    const radius = 0.09 + (reach - 0.09) * u;
    const jitter = Math.sin(u * 31 + t * 37 + i * 5) * Math.sin(u * 13 - t * 23) * 0.022 * Math.sin(u * Math.PI);
    const angle = at + bow * u * u;
    position.setXYZ(p, (radius + jitter) * Math.cos(angle), (radius + jitter) * Math.sin(angle), Math.sin(u * Math.PI) * 0.12 * bow);
  }
  position.needsUpdate = true;
  put(line.material, { uHead: (beat % 1) * 1.3 });
}

export interface IntroFrame {
  t: number;
  variant: Variant | "offen";
  aspect: number;
  /** Ort des Kerns in Weltmaßen und die Größe (hochkant kleiner). */
  core: [number, number];
  scale: number;
  /** Bildpunkte je Maßeinheit der Punktgrößen. */
  pixels: number;
  team: { at: [number, number]; color: string }[];
  /** Wie viel vom ruhigen Kern schon steht: so weit geht das Hologramm zurück. */
  settled: number;
}

export function createIntroWorld(mac: boolean) {
  const group = new Group();
  const centre = new Group(); // alles, was um den Kern liegt
  const floor = plane(6, 6, FLOOR_FRAGMENT, { uColor: new Color(DEEP), uAlpha: 0, uTime: 0, uReach: 0 });
  floor.position.set(0, -0.78, 0);
  floor.rotation.x = -Math.PI / 2 + 0.12;
  const dials = DIALS.map((spec) => ({ spec, mesh: dial(spec) }));
  const shock = [0, 1].map(() => dial({ r: 1, width: 0.004, alpha: 1, spin: 0, from: 0, tilt: [0, 0] }));
  const holo = swarm(swarmCount(mac));
  // Zwei Nachbilder mit eigener Zeit teilen sich die Punkte: daraus werden Leuchtspuren.
  const echoes = [0.07, 0.15].map((lag) => {
    const material = holo.material.clone();
    const points = new Points(holo.geometry, material);
    points.frustumCulled = false;
    holo.add(points);
    return { lag, material };
  });
  const haze = plane(4.4, 3.2, HAZE_FRAGMENT, { uAlpha: 0 });
  const bokeh = points(
    { position: [cloudPoints(71, 260), 3], aSeed: [Float32Array.from({ length: 260 }, (_, i) => (i * 0.6180339887) % 1), 1] },
    glowing(BOKEH_VERTEX, COMET_FRAGMENT, { uTime: 0, uSize: 2, uColor: new Color(CYAN), uAlpha: 0 }),
  );
  const arcs = Array.from({ length: 9 }, arc);
  const streak = plane(8, 0.5, STREAK_FRAGMENT, { uAlpha: 0, uReach: 0 });
  const flash = plane(1.8, 1.8, FLASH_FRAGMENT, { uAlpha: 0 });
  const impulse = comet(mac ? 700 : 1100, CYAN);
  const trails = [0, 1, 2].map(() => comet(260, CYAN));
  const waiting = stream(1600);
  centre.add(haze, floor, ...dials.map((d) => d.mesh), ...shock, holo, ...arcs, flash);
  group.add(bokeh, centre, streak, waiting, impulse, ...trails);

  const update = ({ t, variant, aspect, core, scale, pixels, team, settled }: IntroFrame) => {
    const receiving = variant === "empfangen";
    const open = variant === "offen";
    centre.position.set(core[0], core[1], 0);
    centre.scale.setScalar(scale);
    const leave = 1 - ramp(t, receiving ? 5.2 : 4.3, 5.95); // Instrumente treten zurück

    // Wann die Ringe einrasten (flach und gemeinsam), und wann Verdichtung und Ausstoß liegen.
    const lockFrom = receiving ? IMPACT_AT : 2.45;
    const lock = ramp(t, lockFrom, lockFrom + 0.75);
    const burst = receiving ? IMPACT_AT : variant === "senden" ? SEND_AT : 3.55;

    dials.forEach(({ spec, mesh }, i) => {
      // Am Mac zeichnen sich vor dem Einschlag nur wenige, leise Ringe: er wartet.
      const calm = receiving && t < IMPACT_AT;
      const from = receiving ? (i % 3 === 0 ? DECIDE_AT + i * 0.2 : IMPACT_AT - 0.1 + i * 0.05) : Math.max(spec.from, DECIDE_AT); // vor der Wahl am Mac noch keine Ringe
      const drawn = ramp(t, from, from + (receiving && i % 3 === 0 ? 2.2 : 0.8));
      const tilt = receiving ? 0.5 : 1 - lock;
      mesh.rotation.set(spec.tilt[0] * tilt, spec.tilt[1] * tilt, 0);
      const kick = 1 + 0.1 * pulse(t, burst, 0.08, 0.22) * (i % 2 ? 1 : 0.5) - 0.07 * pulse(t, burst - 0.25, 0.4, 0.1);
      mesh.scale.setScalar((0.82 + 0.18 * drawn) * kick * (1 - 0.12 * (1 - leave)));
      put(mesh.material, {
        uSweep: drawn * 1.001,
        uTurn: spec.spin * t * (1 + 2 * (1 - lock)) + i * 0.17 + pulse(t, burst, 0.5, 0.3) * spec.spin,
        uScan: -t * (0.35 + 0.05 * i) * (i % 2 ? 1 : -1),
        uAlpha: spec.alpha * leave * (calm ? 0.45 : 1) * (1 + 0.9 * pulse(t, burst, 0.1, 0.3)),
      });
    });

    shock.forEach((ring, i) => {
      const age = t - burst - i * 0.14;
      const run = 1 - (1 - Math.min(1, Math.max(0, age / 0.9))) ** 3;
      ring.scale.setScalar(0.08 + run * (i ? 1.3 : 1.9));
      put(ring.material, { uSweep: 1.001, uAlpha: age > 0 && age < 0.9 ? (1 - run) * (i ? 0.5 : 1) : 0 });
    });

    // Hologramm: PC und allein bauen es aus der Tiefe auf, der Mac aus dem Einschlag.
    const gatherAt = (s: number) => (receiving ? ramp(s, IMPACT_AT, IMPACT_AT + 0.6) : ramp(s, 0.25, 2.75));
    const gather = gatherAt(t);
    const collapse = receiving ? ramp(t, IMPACT_AT + 0.5, 5.75) : ramp(t, burst + 0.15, 5.1);
    const pinch = receiving ? 1 : 1 - 0.55 * ramp(t, burst - 0.55, burst) * (1 - ramp(t, burst, burst + 0.5));
    // Kurz vor dem Ausstoß zieht sich alles zusammen (nicht am Mac).
    const draw = receiving ? 0 : ramp(t, burst - 0.55, burst - 0.02) * (1 - ramp(t, burst, burst + 0.35));
    holo.scale.setScalar(1 - 0.62 * draw + (receiving ? 0 : 0.22 * pulse(t, burst + 0.12, 0.12, 0.25)));
    holo.rotation.set(0.3 * (1 - collapse), 0, -0.14 * (1 - collapse));
    put(holo.material, {
      uGather: open ? 0 : gather,
      uCollapse: collapse,
      uPinch: pinch,
      uSpin: t * 0.55 + draw * 2.5,
      uFar: receiving ? 0.03 : 1,
      uTime: t,
      uSize: 3.1 * pixels,
      uAlpha: open ? 0 : ramp(t, receiving ? IMPACT_AT : mac ? DECIDE_AT : 0.2, receiving ? IMPACT_AT + 0.1 : mac ? 1.5 : 1.0) * (1 - 0.95 * settled) * (1 - ramp(t, 5.5, 5.98)),
    });

    for (const { lag, material } of echoes) {
      for (const [key, uniform] of Object.entries(holo.material.uniforms)) material.uniforms[key]!.value = uniform.value;
      put(material, {
        uGather: open ? 0 : gatherAt(t - lag),
        uSpin: (t - lag) * 0.55 + draw * 2.5,
        uSize: 2.4 * pixels,
        uAlpha: (holo.material.uniforms.uAlpha!.value as number) * (lag < 0.1 ? 0.45 : 0.22),
      });
    }
    put(haze.material, { uAlpha: ramp(t, 0.3, 2.6) * leave * (receiving && t < IMPACT_AT ? 0.3 : 0.75 + 0.35 * pulse(t, burst, 0.2, 0.4)) });
    put(bokeh.material, { uTime: t, uSize: 2 * pixels, uAlpha: ramp(t, 0.2, 1.4) * (1 - ramp(t, 4.6, 5.95)) });

    const arcing = receiving ? ramp(t, IMPACT_AT, IMPACT_AT + 0.1) * (1 - ramp(t, 4.9, 5.4)) : ramp(t, 1.5, 2.6) * (1 - ramp(t, burst, burst + 0.5));
    arcs.forEach((line, i) => {
      strike(line, i, t);
      const alpha = arcing * (0.7 + 0.3 * Math.sin(t * 9 + i * 2.1));
      put(line.material, { uAlpha: alpha });
      const sparks = (line.children[0] as Points<BufferGeometry, ShaderMaterial>).material;
      put(sparks, { uAlpha: alpha * 0.8, uSize: 2.6 * pixels, uHead: line.material.uniforms.uHead!.value as number });
    });

    put(floor.material, {
      uAlpha: 0.3 * ramp(t, 0.6, 2.2) * (1 - ramp(t, 4.6, 5.9)) * (receiving && t < IMPACT_AT ? 0.45 : 1),
      uTime: t,
      uReach: ramp(t, 0.6, 2.6),
    });

    // Zündung am Anfang, Blitz beim Absprung bzw. Einschlag.
    const spark = pulse(t, 0.3, 0.3, 0.45);
    const hit = pulse(t, burst, 0.12, 0.22);
    streak.position.set(core[0], core[1], 0);
    put(streak.material, {
      uAlpha: 0.95 * spark + 0.85 * hit + (receiving ? 0.12 * ramp(t, 1.2, 3.8) * (1 - ramp(t, IMPACT_AT, IMPACT_AT + 0.3)) : 0),
      uReach: 0.08 + 0.55 * ramp(t, 0, 0.55) + 0.37 * ramp(t, burst - 0.1, burst + 0.15),
    });
    const ember = ramp(t, 0.05, 0.5) * (1 - ramp(t, 4.4, 5.4));
    put(flash.material, {
      uAlpha: 0.9 * spark + 1.1 * hit + ember * (receiving ? 0.12 + 0.07 * Math.sin(t * 4) : 0.14 + 0.5 * ramp(t, 2.6, burst)) * (t < burst ? 1 : 0),
    });
    flash.scale.setScalar(0.35 + 0.25 * ramp(t, 2.6, burst) + 0.9 * hit);

    // Der Impuls: am PC nach rechts aus dem Bild, am Mac von links herein.
    const centrePoint = [core[0], core[1], 0];
    const u = impulse.material.uniforms;
    if (receiving) {
      path(impulse, [-aspect * 1.2, core[1] + 0.34, 0], [-aspect * 0.45, core[1] - 0.42, 0.55], centrePoint);
      u.uU!.value = (t - ARRIVE_AT) / (IMPACT_AT - ARRIVE_AT);
      u.uAlpha!.value = t > ARRIVE_AT && t < IMPACT_AT + 0.45 ? 1 : 0;
    } else {
      path(impulse, centrePoint, [core[0] + aspect * 0.42, core[1] + 0.62, 0.55], [aspect * 1.3, core[1] + 0.06, 0]);
      u.uU!.value = (t - SEND_AT) / 0.55;
      u.uAlpha!.value = variant === "senden" && t > SEND_AT && t < SEND_AT + 1.2 ? 1 : 0;
    }
    put(impulse.material, { uLength: 0.55, uSize: 10 * pixels, uJitter: 0.09 });

    // Am Mac: Ströme von links, solange er wartet.
    (waiting.material.uniforms.uFrom!.value as Vector3).set(-aspect * 1.15, 0, 0);
    waiting.position.set(core[0], core[1], 0);
    put(waiting.material, {
      uTime: t,
      uSize: 3.8 * pixels,
      uReach: ramp(t, DECIDE_AT, 2.2),
      uAlpha: receiving ? 1.3 * ramp(t, DECIDE_AT, 1.8) * (1 - ramp(t, ARRIVE_AT + 0.3, IMPACT_AT + 0.1)) : 0,
    });

    // Aus Lichtbahnen entsteht das Team.
    trails.forEach((trail, i) => {
      const member = team[i];
      if (!member || open) return;
      const [x, y] = member.at;
      const side = i === 1 ? -1 : 1;
      path(trail, centrePoint, [(core[0] + x) / 2 - (y - core[1]) * 0.55 * side, (core[1] + y) / 2 + (x - core[0]) * 0.4 * side, 0.5], [x, y, 0]);
      const run = (t - trailStart(variant, i)) / TRAIL_SECONDS;
      (trail.material.uniforms.uColor!.value as Color).set(member.color);
      put(trail.material, { uU: run * (1.6 - 0.6 * Math.min(1, run)), uLength: 0.55, uSize: 5 * pixels, uJitter: 0.035, uAlpha: run > 0 && run < 1.7 ? 1 : 0 });
    });
    skipDark();
  };

  /** Was gerade unsichtbar ist, kostet auch keine Grafikzeit. */
  const skipDark = () =>
    group.traverse((object) => {
      const material = (object as Partial<Mesh<BufferGeometry, ShaderMaterial>>).material;
      const alpha = material?.uniforms.uAlpha;
      if (alpha && !object.children.length) object.visible = (alpha.value as number) > 0.002;
    });

  const dispose = () => {
    group.removeFromParent();
    group.traverse((object) => {
      const part = object as Partial<Mesh<BufferGeometry, ShaderMaterial>>;
      part.geometry?.dispose();
      part.material?.dispose();
    });
  };

  return { group, update, dispose };
}
