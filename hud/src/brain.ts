// Das Gehirn nach Masters Vorlage (M17.11): eine dichte Kugel aus kurzen, gewundenen Fäden mit
// dunklen Löchern, einzelne helle Verästelungen, kein Schein, kein Staub. Es steht fast still und
// bewegt sich nur, wenn JARVIS spricht. Die Geometrie ist fest und ohne WebGL testbar.

import type { OrbState } from "./orb";

const NODES = 2600;
const NEIGHBOURS = 4;
const REACH = 0.24; // längster Faden (Kugelradius 1)
const HOLES = 70;
const CURVE = 3; // Teilstücke je Faden
const FLOATS = 8; // je Teilstück: Anfang (3), Ende (3), Zufall, Art (0 Faden, 1 Strahl)
const BEAMS = 2;

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type Point = [number, number, number];

function inBall(rnd: () => number, inward: number): Point {
  const height = rnd() * 2 - 1;
  const turn = rnd() * Math.PI * 2;
  const radius = Math.pow(rnd(), inward);
  const flat = Math.sqrt(1 - height * height);
  return [radius * flat * Math.cos(turn), radius * height, radius * flat * Math.sin(turn)];
}

/** Die Teilstücke des Geflechts, je `FLOATS` Zahlen. Gleicher Startwert, gleiches Bild. */
export function brainWeb(seed = 7): Float32Array {
  const rnd = mulberry32(seed);
  const holes = Array.from({ length: HOLES }, () => ({ at: inBall(rnd, 0.4), size: 0.07 + 0.1 * rnd() }));
  const nodes: Point[] = [];
  while (nodes.length < NODES) {
    const [x, y, z] = inBall(rnd, 0.36); // außen dichter: die Kugel hat eine Haut
    if (holes.some((hole) => Math.hypot(x - hole.at[0], y - hole.at[1], z - hole.at[2]) < hole.size)) continue;
    // ein unebener Rand statt eines Zirkelkreises
    const bump = 1 + 0.07 * Math.sin(5.1 * x + 1.7) * Math.sin(4.3 * y) + 0.05 * Math.sin(6.7 * z + 3.1 * x);
    nodes.push([x * bump, y * bump, z * bump]);
  }
  const seen = new Set<number>();
  const data: number[] = [];
  const near: [number, number][] = [];
  nodes.forEach((a, i) => {
    near.length = 0;
    nodes.forEach((b, j) => {
      const d = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
      if (j !== i && d < REACH) near.push([d, j]);
    });
    near.sort((left, right) => left[0] - right[0]);
    for (const [d, j] of near.slice(0, NEIGHBOURS)) {
      const key = Math.min(i, j) * NODES + Math.max(i, j);
      if (seen.has(key)) continue;
      seen.add(key);
      const b = nodes[j]!;
      // gewunden statt gerade: eine Kurve über einen seitlich versetzten Punkt
      const bend = () => (rnd() - 0.5) * d * 1.3;
      const via: Point = [(a[0] + b[0]) / 2 + bend(), (a[1] + b[1]) / 2 + bend(), (a[2] + b[2]) / 2 + bend()];
      const on = (u: number): Point => [
        (1 - u) ** 2 * a[0] + 2 * (1 - u) * u * via[0] + u * u * b[0],
        (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * via[1] + u * u * b[1],
        (1 - u) ** 2 * a[2] + 2 * (1 - u) * u * via[2] + u * u * b[2],
      ];
      const own = rnd();
      for (let step = 0; step < CURVE; step++) data.push(...on(step / CURVE), ...on((step + 1) / CURVE), own, 0);
    }
  });
  for (let i = 0; i < BEAMS; i++) data.push(0, 0, 0, 0, 0, 0, i / BEAMS, 1);
  return Float32Array.from(data);
}

let shared: Float32Array | null = null;
/** Einmal gebaut für alle Gehirne (im Meeting sind es vier). */
const sharedWeb = () => (shared ??= brainWeb());

export interface Motion {
  /** Drehung in Radiant je Sekunde */
  spin: number;
  /** Anteil der hellen Fäden in der feuernden Ecke, 0..1 */
  fire: number;
  /** Helligkeit des Geflechts */
  glow: number;
  /** die zwei langen Strahlen, 0..1 */
  beams: number;
  /** wie stark die Kugel mit der Stimme wächst */
  pulse: number;
}

/** Ruhig in jedem Zustand, Bewegung nur beim Sprechen. */
export function brainMotion(state: OrbState): Motion {
  const still: Motion = { spin: 0.035, fire: 0.12, glow: 1, beams: 0, pulse: 0 };
  if (state === "speak") return { spin: 0.16, fire: 0.4, glow: 1.25, beams: 0, pulse: 0.05 };
  if (state === "normal" || state === "tool") return { ...still, fire: 0.4, glow: 1.1, beams: 1 };
  if (state === "wake" || state === "success") return { ...still, fire: 0.45, glow: 1.4 };
  if (state === "listen" || state === "easy") return { ...still, fire: 0.3, glow: 1.15 };
  if (state === "error") return { ...still, spin: 0, fire: 0, glow: 0.75 };
  return still;
}

const VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aFrom;
layout(location=1) in vec3 aTo;
layout(location=2) in vec2 aInfo;
uniform float uYaw, uTime, uScale, uWidth, uFire, uGlow, uBeams;
uniform vec3 uHot;
out float vSide;
out vec2 vLight;

vec3 turn(vec3 p) {
  float c = cos(uYaw), s = sin(uYaw);
  vec3 q = vec3(p.x * c + p.z * s, p.y, -p.x * s + p.z * c);
  return vec3(q.x, q.y * 0.95 - q.z * 0.31, q.y * 0.31 + q.z * 0.95);
}

vec2 project(vec3 p) {
  return p.xy * uScale * (3.6 / (3.6 - p.z));
}

void main() {
  float seed = aInfo.x;
  bool beam = aInfo.y > 0.5;
  vec3 hot = turn(uHot);
  vec3 from = beam ? hot + vec3(-1.15, seed - 0.25, 0.0) : turn(aFrom);
  vec3 to = beam ? hot : turn(aTo);
  vec2 a = project(from), b = project(to);
  vec2 along = normalize(b - a + vec2(1e-6, 0.0));
  vec2 side = vec2(-along.y, along.x);
  float end = float(gl_VertexID / 2);
  vSide = float(gl_VertexID % 2) * 2.0 - 1.0;
  float close = 1.0 - smoothstep(0.0, 0.55, distance((aFrom + aTo) * 0.5, uHot));
  float tick = floor(uTime * 5.0 + seed * 17.0);
  float lit = beam ? uBeams : step(1.0 - uFire * close, fract(seed * 91.7 + tick * 0.618));
  float depth = clamp(((from.z + to.z) * 0.5 + 1.1) / 2.2, 0.0, 1.0);
  float body = beam ? 0.0 : (0.07 + 0.34 * depth * depth) * (0.65 + 0.7 * fract(seed * 53.3)) * uGlow;
  vLight = vec2(body, lit * (beam ? 0.55 : 0.2 + 0.6 * depth));
  float width = uWidth * (beam ? 1.1 : 0.75 + 0.5 * depth + 0.3 * lit);
  gl_Position = vec4(mix(a, b, end) + side * vSide * width, 0.0, 1.0);
}`;

const FRAGMENT = `#version 300 es
precision highp float;
in float vSide;
in vec2 vLight;
uniform vec3 uColor;
out vec4 color;
void main() {
  float soft = 1.0 - vSide * vSide;
  vec3 hot = mix(uColor, vec3(1.0), 0.78);
  vec3 rgb = uColor * vLight.x + hot * vLight.y;
  float alpha = clamp(vLight.x + vLight.y, 0.0, 1.0);
  color = vec4(min(rgb, vec3(alpha)), alpha) * soft;
}`;

export interface Frame {
  /** Sekunden seit Start und seit dem letzten Bild */
  t: number;
  dt: number;
  motion: Motion;
  /** Stimme von JARVIS beim Sprechen, 0..1 */
  voice: number;
  /** '#rrggbb' */
  accent: string;
}

export class Brain {
  private yaw = 0;
  private now: Motion = brainMotion("idle");

  private constructor(
    private gl: WebGL2RenderingContext,
    private program: WebGLProgram,
    private vao: WebGLVertexArrayObject,
    private segments: number,
  ) {}

  /** null ohne WebGL2: dann zeigt das HUD den flachen Ring. */
  static create(canvas: HTMLCanvasElement, data = sharedWeb()): Brain | null {
    const gl = canvas.getContext("webgl2", { premultipliedAlpha: true, alpha: true, antialias: true });
    if (!gl) return null;
    const program = gl.createProgram();
    const vao = gl.createVertexArray();
    const buffer = gl.createBuffer();
    for (const [type, source] of [
      [gl.VERTEX_SHADER, VERTEX],
      [gl.FRAGMENT_SHADER, FRAGMENT],
    ] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        console.warn("[hud] Gehirn:", gl.getShaderInfoLog(shader));
        return null;
      }
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    [3, 3, 2].reduce((offset, size, index) => {
      gl.enableVertexAttribArray(index);
      gl.vertexAttribPointer(index, size, gl.FLOAT, false, FLOATS * 4, offset * 4);
      gl.vertexAttribDivisor(index, 1);
      return offset + size;
    }, 0);
    gl.bindVertexArray(null);
    return new Brain(gl, program, vao, data.length / FLOATS);
  }

  /** Ein Bild in die (quadratische) Zeichenfläche. */
  render({ t, dt, motion, voice, accent }: Frame) {
    const { gl, program, now } = this;
    const size = gl.drawingBufferWidth;
    if (size < 8 || gl.isContextLost()) return;
    const ease = 1 - Math.exp(-dt / 0.35);
    for (const key of Object.keys(now) as (keyof Motion)[]) now[key] += (motion[key] - now[key]) * ease;
    this.yaw += now.spin * dt;
    // die feuernde Ecke wandert langsam, zu Beginn rechts unten wie in der Vorlage
    const hot: Point = [0.55 * Math.cos(t * 0.11), -0.4 + 0.25 * Math.sin(t * 0.17), 0.55];
    const scale = 0.82 * (1 + now.pulse * voice);
    const color = [1, 3, 5].map((at) => parseInt(accent.slice(at, at + 2), 16) / 255) as Point;
    gl.viewport(0, 0, size, size);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(program);
    const set = (name: string, value: number) => gl.uniform1f(gl.getUniformLocation(program, name), value);
    set("uYaw", this.yaw);
    set("uTime", t);
    set("uScale", scale);
    set("uWidth", 3.6 / size);
    set("uFire", now.fire);
    set("uGlow", now.glow * (1 + 0.3 * voice));
    set("uBeams", now.beams * (0.6 + 0.4 * Math.sin(t * 3)));
    gl.uniform3f(gl.getUniformLocation(program, "uHot"), ...hot);
    gl.uniform3f(gl.getUniformLocation(program, "uColor"), ...color);
    gl.bindVertexArray(this.vao);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.segments);
    gl.bindVertexArray(null);
  }

  dispose() {
    this.gl.deleteProgram(this.program);
    this.gl.deleteVertexArray(this.vao);
  }
}
