// Alles, was es nur während der Öffnungs-Sequenz gibt: der Wächter, die dunkle Säulenhalle mit
// spiegelndem Boden, Messringe, Schweif, Leuchthof und Schlussbild. Eigenes Bild aus Formeln, keine
// Dateien. Danach gibt dispose() den Grafikspeicher frei. Wer wo fliegt, steht in flug.ts.

import {
  AdditiveBlending,
  BackSide,
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  DoubleSide,
  DynamicDrawUsage,
  FogExp2,
  Group,
  HalfFloatType,
  InstancedMesh,
  LineSegments,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  NormalBlending,
  PlaneGeometry,
  PerspectiveCamera,
  PMREMGenerator,
  Points,
  Quaternion,
  RingGeometry,
  Scene,
  ShaderMaterial,
  TorusGeometry,
  Vector2,
  Vector3,
  WebGLRenderer,
  WebGLRenderTarget,
  type IUniform,
  type Object3D,
  type Texture,
} from "three";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { ShaderPass } from "three/examples/jsm/postprocessing/ShaderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { attitudeAt, figureAt, FLOOR, GATES, PILLARS, positionAt, present, shotAt, viewAt, type ShotName } from "./flug";
import {
  BUILT_AT,
  createGovernor,
  EXIT_AT,
  IGNITE_AT,
  LAND_AT,
  MELT_AT,
  pulse,
  QUALITY,
  ramp,
  TRAIL_SECONDS,
  trailStart,
  type Variant,
} from "./intro";
import { cloudPoints, CORE_RADIUS, CORE_SPOT, TEAM_SPOTS } from "./kern";
import { createGuardian, NOZZLE } from "./waechter";

const TAU = Math.PI * 2;
const CYAN = "#5fd4ff";
const ICE = "#b9dcf5";
const DEEP = "#6f9cc4";
/** Die Figur ist 1,68 Einheiten lang gebaut; so steht sie mit den Spitzen knapp über dem Boden. */
const SIZE = 0.915;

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
  float a = fract(atan(vAt.y, vAt.x + 1e-6) / ${TAU.toFixed(6)} - uTurn);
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
  float scan = pow(max(fract(a - uScan), 0.0), 9.0);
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
  ];

function dial(spec: DialSpec) {
  const extent = spec.r + 0.09;
  // Nur der schmale Kreisring wird gerastert, nicht das ganze Quadrat (schont die Grafik).
  const inner = Math.max(0.01, spec.r - 0.09 - (spec.tickLen ?? 0) * 2.4);
  const material = glowing(PLANE_VERTEX, DIAL_FRAGMENT, {
    uColor: new Color(spec.color ?? ICE),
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
  vec3 p = mix(mix(uFrom, uVia, t), mix(uVia, uTo, t), t) + aOff * uJitter * sqrt(max(aAge, 0.0));
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  float live = step(0.0, u) * step(u, 1.0);
  vAlpha = pow(max(1.0 - aAge, 0.0), 2.2) * live;
  gl_PointSize = uSize * (0.35 + 3.0 * pow(max(1.0 - aAge, 0.0), 6.0) + 0.5 * fract(aAge * 91.0)) * clamp(3.7 / -mv.z, 0.3, 3.0);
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

const FLASH_FRAGMENT = `
uniform float uAlpha;
varying vec2 vAt;
void main() {
  float d = length(vAt);
  float a = (exp(-d * d * 60.0) + 0.45 * exp(-d * 6.0)) * smoothstep(1.0, 0.6, d) * uAlpha;
  gl_FragColor = vec4(mix(vec3(0.25, 0.7, 1.0), vec3(1.0), exp(-d * d * 30.0)), a);
}`;

// Glühen hinter der Figur: davor steht sie als klarer Umriss.
const AURA_FRAGMENT = `
uniform float uAlpha;
varying vec2 vAt;
void main() {
  float d = length(vAt);
  float a = (0.75 * exp(-d * d * 5.0) + 0.25 * exp(-d * d * 22.0)) * smoothstep(1.0, 0.55, d);
  gl_FragColor = vec4(mix(vec3(0.05, 0.2, 0.46), vec3(0.2, 0.5, 0.85), exp(-d * d * 14.0)) * a, uAlpha);
}`;

// ------------------------------------------------------------------------------------ Material

const PLATE_VERTEX_HEAD = `
attribute vec3 aLook;
attribute vec4 aPlate;
uniform float uBuild, uMelt;
varying vec3 vLook;
varying vec2 vPlate; // Fortschritt der Auflösung, Höhe im Raum
varying vec3 vSpot;
mat3 plateTurn = mat3(1.0);
vec3 plateMove = vec3(0.0);
float plateSize = 1.0;
mat3 spin(vec3 axis, float a) {
  float c = cos(a), s = sin(a), k = 1.0 - c;
  return mat3(c + axis.x * axis.x * k, axis.y * axis.x * k + axis.z * s, axis.z * axis.x * k - axis.y * s,
    axis.x * axis.y * k - axis.z * s, c + axis.y * axis.y * k, axis.z * axis.y * k + axis.x * s,
    axis.x * axis.z * k + axis.y * s, axis.y * axis.z * k - axis.x * s, c + axis.z * axis.z * k);
}
void placePlate() {
  float seed = aPlate.w;
  if (seed < 0.0) return;
  vec3 wild = normalize(vec3(sin(seed * 91.7), 0.55 * sin(seed * 57.3 + 1.0), cos(seed * 91.7)));
  // Heran: aus der Tiefe, eine nach der anderen, am Ende hart gebremst
  float k = clamp((uBuild * 1.75 - seed * 0.75), 0.0, 1.0);
  float left = pow(max(1.0 - k, 0.0), 3.2);
  plateMove = wild * vec3(7.0, 4.0, 6.0) * left + vec3(0.0, 0.0, 0.06) * sin(k * 3.14159);
  plateTurn = spin(wild.zxy, left * 9.0);
  plateSize = smoothstep(0.0, 0.12, k);
  // Fort: heben sich ab, drehen sich, werden schmal und zu Licht
  float m = clamp(uMelt * 1.7 - seed * 0.7, 0.0, 1.0);
  plateMove += (wild * 0.22 + normalize(aPlate.xyz + vec3(0.001)) * 0.1) * m;
  plateTurn = plateTurn * spin(wild, m * 1.9);
  plateSize *= 1.0 - 0.35 * m * m;
  vPlate.x = m;
}`;

/** Obsidian, Platin und Licht in einem Material; welche Fläche was ist, steht in den Ecken. */
function armour() {
  const uniforms = { uBuild: { value: 0 }, uMelt: { value: 0 }, uScan: { value: 0 }, uSeam: { value: 0 }, uPower: { value: 0 }, uBrim: { value: 0.75 } };
  const material = new MeshStandardMaterial({ color: 0xffffff, metalness: 1, roughness: 0.2 });
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>\n${PLATE_VERTEX_HEAD}`)
      .replace("#include <beginnormal_vertex>", "vLook = aLook; vSpot = position; vPlate = vec2(0.0); placePlate();\nvec3 objectNormal = plateTurn * normal;")
      .replace("#include <begin_vertex>", "vec3 transformed = aPlate.w < 0.0 ? position : aPlate.xyz + plateTurn * (position - aPlate.xyz) * plateSize + plateMove;")
      .replace("#include <project_vertex>", "#include <project_vertex>\nvPlate.y = (modelMatrix * vec4(transformed, 1.0)).y;");
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
uniform float uScan, uSeam, uPower, uMelt, uBrim;
varying vec3 vLook;
varying vec2 vPlate;
varying vec3 vSpot;`,
      )
      .replace(
        "#include <metalnessmap_fragment>",
        `#include <metalnessmap_fragment>
float high = clamp((abs(vPlate.y - ${FLOOR.toFixed(2)})) / 1.7, 0.0, 1.0);
float scan = uScan * 1.1 - high;
if (uScan < 1.0 && scan < 0.0) discard;
if (uMelt > 0.0 && vLook.z + step(0.5, vLook.y) > 0.5 && uMelt * 1.25 > high + 0.12) discard;
// Zerfall: unregelmäßige Zellen brechen aus, ihre Ränder glühen
float cells = 0.5 + 0.25 * (sin(vSpot.x * 83.0 + 2.0 * sin(vSpot.y * 47.0)) + sin(vSpot.y * 61.0 + 2.0 * sin(vSpot.z * 71.0 + vSpot.x * 39.0)));
float crumble = cells - vPlate.x * 1.15 + 0.06;
if (vPlate.x > 0.0 && crumble < 0.0) discard;
float platin = smoothstep(0.25, 0.75, vLook.x);
diffuseColor.rgb = mix(vec3(0.05, 0.058, 0.076), vec3(0.62, 0.63, 0.65), platin);
diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.006, 0.0065, 0.008), vLook.z);
roughnessFactor = mix(mix(0.13, 0.3, platin), 0.45, vLook.z);`,
      )
      .replace(
        "#include <emissivemap_fragment>",
        `float body = step(0.5, vLook.y) * (1.0 - step(1.8, vLook.y)) * uPower * vLook.y;
float face = step(1.8, vLook.y) * smoothstep(0.0, 0.12, uSeam * 1.15 - (0.895 - high) * 5.4);
totalEmissiveRadiance += vec3(0.72, 0.9, 1.0) * (body * 2.8 + face * 3.4);
// Kantenlicht aus jeder Richtung: der Umriss hebt sich immer vom Dunkel ab
float brim = pow(max(1.0 - clamp(abs(dot(normalize(vViewPosition), normal)), 0.0, 1.0), 0.0), 2.6);
totalEmissiveRadiance += vec3(0.3, 0.6, 1.0) * brim * uBrim * (1.0 - 0.7 * vLook.z);
totalEmissiveRadiance += vec3(0.55, 0.82, 1.0) * (uScan < 1.0 ? exp(-scan * 90.0) * 0.9 : 0.0);
totalEmissiveRadiance += vec3(0.5, 0.8, 1.0) * smoothstep(0.0, 0.1, vPlate.x) * (exp(-crumble * 26.0) * 3.2 + 0.12 * vPlate.x);`,
      )
      // Nur Lichtnähte strahlen: Spiegelungen bleiben unter der Schwelle des Leuchthofs
      .replace(
        "#include <lights_fragment_end>",
        `#include <lights_fragment_end>
reflectedLight.directSpecular = min(reflectedLight.directSpecular, vec3(0.8));
reflectedLight.indirectSpecular = min(reflectedLight.indirectSpecular, vec3(0.9));`,
      );
  };
  return { material, uniforms };
}

/** Lichtstudio für die Spiegelungen: wenige große, schmale Leuchten in schwarzer Umgebung. */
function studio(renderer: WebGLRenderer) {
  const scene = new Scene();
  const box = new BoxGeometry(1, 1, 1);
  const materials: MeshBasicMaterial[] = [];
  const lamp = (color: string, power: number, at: [number, number, number], size: [number, number, number], back = false) => {
    const material = new MeshBasicMaterial({ color: new Color(color).multiplyScalar(power), side: back ? BackSide : DoubleSide });
    materials.push(material);
    const mesh = new Mesh(box, material);
    mesh.position.set(...at);
    mesh.scale.set(...size);
    scene.add(mesh);
  };
  lamp("#0a1420", 0.35, [0, 0, 0], [30, 30, 30], true);
  lamp("#eaf4ff", 6, [0, 9, 1], [3.2, 0.1, 13]); // Oberlicht, längs der Halle
  lamp("#bcdcff", 7, [-9, 2, -3], [0.1, 9, 1.1]); // kalte Kante links
  lamp("#e6eef6", 4.5, [9, 3, 2.5], [0.1, 8, 0.8]); // neutrale Kante rechts
  lamp("#cfe6ff", 2, [3.4, 1.5, 10], [0.7, 7, 0.1]); // schmaler Streifen von vorn
  lamp("#9cc8f0", 5, [-5, 4, -10], [6, 0.5, 0.1]);
  lamp("#5f8fc0", 0.8, [0, -9, 0], [12, 0.1, 12]);
  const generator = new PMREMGenerator(renderer);
  const target = generator.fromScene(scene, 0.012);
  generator.dispose();
  box.dispose();
  materials.forEach((material) => material.dispose());
  return target;
}

// --------------------------------------------------------------------------------------- Halle

// Säulen reichen gespiegelt unter den Boden: so entsteht ihr Spiegelbild ohne zweites Zeichnen.
const SEAM_VERTEX = `
varying vec3 vAt;
varying float vFar;
void main() {
  vec4 world = modelMatrix * instanceMatrix * vec4(position, 1.0);
  vAt = world.xyz;
  vec4 mv = viewMatrix * world;
  vFar = -mv.z;
  gl_Position = projectionMatrix * mv;
}`;
const SEAM_FRAGMENT = `
uniform float uLevel, uFront, uGlow, uPass;
float square(float x) { return x * x; }
varying vec3 vAt;
varying float vFar;
void main() {
  float deep = -vAt.z;
  float lit = smoothstep(0.0, 3.0, uFront - deep);
  float edge = exp(-square((deep - uFront + 1.0) * 0.45));
  float near = exp(-square((vAt.z - uPass) * 0.22));
  float high = abs(vAt.y - (${FLOOR.toFixed(2)}));
  float body = smoothstep(5.4, 1.5, high) * (0.55 + 0.45 * smoothstep(0.0, 0.5, high));
  float power = uLevel * lit * body * (0.75 + uGlow * near) + edge * body * uLevel;
  gl_FragColor = vec4(vec3(0.62, 0.84, 1.0) * power * 1.5 * exp(-vFar * 0.03) * smoothstep(1.2, 5.0, vFar), 1.0);
}`;

function hall(sky: Texture) {
  const group = new Group();
  const total = PILLARS.count * 2;
  const slab = new InstancedMesh(new BoxGeometry(0.62, 13, 0.95), new MeshStandardMaterial({ color: 0x030406, metalness: 1, roughness: 0.42, envMap: sky, envMapIntensity: 0.28 }), total);
  const seamMaterial = new ShaderMaterial({
    vertexShader: SEAM_VERTEX,
    fragmentShader: SEAM_FRAGMENT,
    uniforms: { uLevel: { value: 0 }, uFront: { value: 0 }, uGlow: { value: 0 }, uPass: { value: 0 } },
  });
  const seam = new InstancedMesh(new BoxGeometry(0.022, 11, 0.03), seamMaterial, total);
  const matrix = new Matrix4();
  for (let i = 0; i < total; i++) {
    const way = i % 2 ? 1 : -1;
    const z = PILLARS.z - Math.floor(i / 2) * PILLARS.step;
    slab.setMatrixAt(i, matrix.makeTranslation(way * (PILLARS.x + 0.31), FLOOR, z));
    seam.setMatrixAt(i, matrix.makeTranslation(way * (PILLARS.x - 0.002), FLOOR, z + 0.3));
  }
  slab.frustumCulled = seam.frustumCulled = false;
  group.add(slab, seam);
  return { group, seam: seamMaterial };
}

// Schwarzer, spiegelnder Boden mit feiner Messteilung; Druckwellen laufen als Lichtkante darüber.
const FLOOR_VERTEX = `
varying vec3 vAt;
void main() {
  vec4 world = modelMatrix * vec4(position, 1.0);
  vAt = world.xyz;
  gl_Position = projectionMatrix * viewMatrix * world;
}`;
const FLOOR_FRAGMENT = `
uniform float uLines, uPool;
uniform vec4 uWave; // Mitte x, z, Halbmesser, Stärke
varying vec3 vAt;
float hair(float d, float px) { return 1.0 - smoothstep(px * 0.4, px * 1.5, d); }
void main() {
  vec3 eye = normalize(cameraPosition - vAt);
  float fresnel = pow(max(1.0 - clamp(eye.y, 0.0, 1.0), 0.0), 4.0);
  float far = length(cameraPosition - vAt);
  float r = length(vAt.xz);
  float px = fwidth(r) + 1e-5;
  float turn = atan(vAt.z, vAt.x + 1e-6) / ${TAU.toFixed(6)};
  float line = 0.0;
  for (int i = 0; i < 4; i++) line += hair(abs(r - (0.62 + 0.52 * float(i))), px) * (0.9 - 0.17 * float(i));
  float ticks = hair(abs(fract(turn * 180.0) - 0.5) / 180.0 * ${TAU.toFixed(6)} * r, px) * step(1.14, r) * step(r, 1.2);
  vec3 light = vec3(0.6, 0.82, 1.0) * (line * 0.8 + ticks * 0.7) * 0.26 * uLines;
  // Mittellinie der Halle
  light += vec3(0.6, 0.82, 1.0) * hair(abs(vAt.x), fwidth(vAt.x) + 1e-5) * step(vAt.z, -2.18) * 0.16 * uLines * exp(-far * 0.05);
  light += vec3(0.018, 0.034, 0.056) * exp(-r * r * 0.7) * uPool;
  float d = length(vAt.xz - uWave.xy) - uWave.z;
  float front = exp(-abs(d) * 16.0) + 0.12 * exp(min(d, 0.0) * 2.2) * step(d, 0.0);
  light += vec3(0.62, 0.86, 1.0) * front * uWave.w;
  float mirror = mix(0.2, 0.72, fresnel);
  gl_FragColor = vec4(light, 1.0 - mirror);
}`;

function ground() {
  const material = new ShaderMaterial({
    vertexShader: FLOOR_VERTEX,
    fragmentShader: FLOOR_FRAGMENT,
    uniforms: { uLines: { value: 0 }, uPool: { value: 0 }, uWave: { value: [0, 0, 0, 0] } },
    transparent: true,
    premultipliedAlpha: true,
    blending: NormalBlending,
    depthWrite: false,
  });
  const mesh = new Mesh(new PlaneGeometry(90, 110), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(0, FLOOR, -35);
  mesh.renderOrder = 1; // nach allem Festen, vor allem Leuchtenden
  return mesh;
}

// ------------------------------------------------------------------------------- Licht und Luft

// Feiner Lichtstaub: Kugel aus Breitenkreisen, dann die Gestalt des Wächters, am Ende der Kern.
const SWARM_VERTEX = `
uniform float uGather, uForm, uCollapse, uTime, uSize;
attribute vec3 aDeep, aShell, aFigure, aCore;
attribute float aSeed;
varying float vAlpha;
float ease(float x) { x = clamp(x, 0.0, 1.0); return x * x * (3.0 - 2.0 * x); }
vec3 turn(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
void main() {
  float early = fract(aSeed * 7.31);
  float g = 1.0 - pow(max(1.0 - clamp(uGather * 1.7 - early * 0.7, 0.0, 1.0), 0.0), 3.0);
  float f = ease(uForm * 1.5 - fract(aSeed * 11.7) * 0.5);
  float k = ease(uCollapse * 1.6 - (0.5 - aFigure.y * 0.35) * 0.4 - fract(aSeed * 5.3) * 0.2);
  vec3 p = mix(aDeep, turn(aShell, uTime * 0.8), g);
  p = mix(p, aFigure, f);
  // Auf dem Weg in den Kern ein Wirbel statt gerader Linien
  float mid = k * (1.0 - k) * 4.0;
  vec3 drift = vec3(sin(aSeed * 40.0), 0.7 * cos(aSeed * 73.0), sin(aSeed * 91.0 + 1.0)) * 0.24;
  vec3 home = aCore + vec3(0.0, ${CORE_SPOT.y.toFixed(2)}, 0.0);
  p = mix(p + drift * uCollapse * (1.0 - k), home, k);
  p = turn(p, mid * 1.5);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  float big = step(0.985, aSeed);
  vAlpha = (0.25 + 0.75 * fract(aSeed * 13.0) + 1.5 * big) * (0.2 + 0.8 * g) * (0.8 + 0.2 * sin(uTime * 4.0 + aSeed * 60.0));
  gl_PointSize = uSize * (0.7 + 0.5 * fract(aSeed * 5.0) + 0.9 * big) * clamp(3.7 / -mv.z, 0.4, 2.5);
  gl_Position = projectionMatrix * mv;
}`;
const SWARM_FRAGMENT = `
uniform float uAlpha;
varying float vAlpha;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  gl_FragColor = vec4(vec3(0.62, 0.86, 1.0) * 1.25, smoothstep(1.0, 0.2, d) * vAlpha * uAlpha);
}`;

function swarm(count: number, figure: Float32Array) {
  const deep = new Float32Array(count * 3);
  const shell = new Float32Array(count * 3);
  const spread = cloudPoints(37, count);
  for (let i = 0; i < count; i++) {
    const u = (i * 0.7548776662) % 1;
    const v = (i * 0.569840291) % 1;
    const out = 2 + 5 * v;
    deep.set([out * Math.cos(u * TAU) + spread[i * 3]!, spread[i * 3 + 1]! * 2.2, out * Math.sin(u * TAU) - 2], i * 3);
    // Kugel aus dünnen Breiten- und Längenkreisen: vermessen, nicht wolkig
    const lines = i % 3;
    const lat = lines ? (Math.round(v * 16) / 16 - 0.5) * Math.PI * 0.97 : (v - 0.5) * Math.PI;
    const lon = lines ? u * TAU : (Math.round(u * 12) / 12) * TAU;
    shell.set([0.6 * Math.cos(lat) * Math.cos(lon), 0.6 * Math.sin(lat) + CORE_SPOT.y, 0.6 * Math.cos(lat) * Math.sin(lon)], i * 3);
  }
  const seeds = Float32Array.from({ length: count }, (_, i) => (i * 0.6180339887) % 1);
  const material = glowing(SWARM_VERTEX, SWARM_FRAGMENT, { uGather: 0, uForm: 0, uCollapse: 0, uTime: 0, uSize: 2, uAlpha: 0 });
  material.depthTest = true;
  return points(
    {
      position: [new Float32Array(count * 3), 3],
      aDeep: [deep, 3],
      aShell: [shell, 3],
      aFigure: [figure, 3],
      aCore: [cloudPoints(21, count).map((value) => value * CORE_RADIUS), 3],
      aSeed: [seeds, 1],
    },
    material,
  );
}

// Schwebeteilchen, die bei Tempo zu Strichen werden.
const DUST_VERTEX = `
uniform vec3 uEye, uStreak;
attribute float aEnd;
varying float vAlpha;
void main() {
  vec3 box = vec3(7.0, 5.0, 16.0);
  vec3 p = mod(position * box - uEye + box * 0.5, box) - box * 0.5 + uEye;
  p += uStreak * aEnd;
  vec4 mv = viewMatrix * vec4(p, 1.0);
  vAlpha = smoothstep(0.25, 1.2, -mv.z) * smoothstep(8.0, 3.0, -mv.z) * step(${FLOOR.toFixed(2)}, p.y) * (1.0 - 0.8 * aEnd);
  gl_Position = projectionMatrix * mv;
}`;
const DUST_FRAGMENT = `
uniform float uAlpha;
varying float vAlpha;
void main() { gl_FragColor = vec4(vec3(0.6, 0.8, 1.0), vAlpha * uAlpha); }`;

function dust(count: number) {
  const seeds = cloudPoints(71, count);
  const position = new Float32Array(count * 6);
  const ends = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    for (const end of [0, 1]) {
      position.set([seeds[i * 3]!, seeds[i * 3 + 1]!, seeds[i * 3 + 2]!], (i * 2 + end) * 3);
      ends[i * 2 + end] = end;
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(position, 3));
  geometry.setAttribute("aEnd", new BufferAttribute(ends, 1));
  const material = glowing(DUST_VERTEX, DUST_FRAGMENT, { uEye: new Vector3(), uStreak: new Vector3(), uAlpha: 0 });
  material.depthTest = true;
  const found = new LineSegments(geometry, material);
  found.frustumCulled = false;
  return found;
}

// Schweif: ein Band, das der Bahn folgt und sich immer zur Kamera dreht.
const RIBBON_VERTEX = `
attribute vec2 aAt; // quer -1..1, Alter 0..1
varying vec2 vAt;
varying float vFar;
void main() {
  vAt = aAt;
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vFar = -mv.z;
  gl_Position = projectionMatrix * mv;
}`;
const RIBBON_FRAGMENT = `
uniform float uAlpha, uTime;
varying vec2 vAt;
varying float vFar;
void main() {
  float x = abs(vAt.x);
  float age = vAt.y;
  float core = exp(-x * x * mix(260.0, 60.0, age));
  float veil = exp(-x * x * 9.0) * 0.16 * (0.75 + 0.25 * sin(vAt.x * 26.0 + age * 9.0)) * (1.0 - age);
  float edge = smoothstep(1.0, 0.7, x) * smoothstep(0.0, 0.015, age);
  float fade = pow(max(1.0 - age, 0.0), 1.6);
  vec3 rgb = mix(vec3(0.2, 0.52, 1.0), vec3(0.85, 0.95, 1.0), core * fade);
  gl_FragColor = vec4(rgb * (core * 3.2 + veil) * fade, edge * uAlpha * smoothstep(0.1, 0.9, vFar));
}`;
const RIBBON = 90;

function ribbon() {
  const geometry = new BufferGeometry();
  const position = new BufferAttribute(new Float32Array(RIBBON * 6), 3);
  position.setUsage(DynamicDrawUsage);
  geometry.setAttribute("position", position);
  geometry.setAttribute("aAt", new BufferAttribute(Float32Array.from({ length: RIBBON * 4 }, (_, i) => (i % 2 ? Math.floor(i / 4) / (RIBBON - 1) : i % 4 ? 1 : -1)), 2));
  geometry.setIndex(Array.from({ length: RIBBON - 1 }, (_, i) => [0, 1, 2, 1, 3, 2].map((k) => i * 2 + k)).flat());
  const material = glowing(RIBBON_VERTEX, RIBBON_FRAGMENT, { uAlpha: 0, uTime: 0 });
  material.depthTest = true;
  const mesh = new Mesh(geometry, material);
  mesh.frustumCulled = false;
  const [tangent, eye, side] = [new Vector3(), new Vector3(), new Vector3()];
  const spots = Array.from({ length: RIBBON }, () => new Vector3());
  const lay = (at: (age: number, target: Vector3) => void, seconds: number, width: number, camera: Vector3) => {
    // Vorn dicht, hinten weit: die Krümmung sitzt nahe an der Figur
    spots.forEach((spot, i) => at(Math.pow(i / (RIBBON - 1), 1.5) * seconds, spot));
    spots.forEach((spot, i) => {
      tangent.subVectors(spots[Math.max(0, i - 1)]!, spots[Math.min(RIBBON - 1, i + 1)]!);
      side.crossVectors(tangent, eye.subVectors(camera, spot));
      if (side.lengthSq() < 1e-10) side.set(0, 0, 0);
      else side.normalize().multiplyScalar(width * (0.25 + 0.75 * Math.sqrt(i / (RIBBON - 1))));
      position.setXYZ(i * 2, spot.x - side.x, spot.y - side.y, spot.z - side.z);
      position.setXYZ(i * 2 + 1, spot.x + side.x, spot.y + side.y, spot.z + side.z);
    });
    position.needsUpdate = true;
  };
  return { mesh, material, lay };
}

// Strahl aus dem Lichtspalt im Rücken: zwei gekreuzte Flächen, vorn weißglühend, hinten blau.
const PLUME_FRAGMENT = `
uniform float uAlpha, uTime;
varying vec2 vAt;
void main() {
  float down = 0.5 - vAt.y * 0.5;
  float wide = mix(0.1, 0.6, pow(max(down, 0.0), 0.7));
  float x = vAt.x / wide;
  float flutter = 0.9 + 0.1 * sin(down * 40.0 - uTime * 90.0);
  float a = exp(-x * x * 3.0) * pow(max(1.0 - down, 0.0), 2.4) * smoothstep(0.0, 0.03, down) * flutter;
  float heart = exp(-x * x * 16.0) * pow(max(1.0 - down, 0.0), 5.0);
  gl_FragColor = vec4(vec3(0.3, 0.62, 1.0) * a * 1.3 + vec3(0.9, 0.97, 1.0) * heart * 5.0, uAlpha);
}`;

// ----------------------------------------------------------------------------------- Schlussbild

// Ungültige Werte (NaN) werden schwarz, zu große begrenzt: ein einzelner Bildpunkt darf nie das ganze
// Bild anstecken. Der Vergleich ist bei NaN falsch.
const CLEAN = `
vec3 clean(vec3 c) {
  return vec3(c.r > 0.0 ? min(c.r, 12.0) : 0.0, c.g > 0.0 ? min(c.g, 12.0) : 0.0, c.b > 0.0 ? min(c.b, 12.0) : 0.0);
}`;

/** Was in den Leuchthof darf (wie in three.js, nur geprüft). */
const BRIGHT_FRAGMENT = `
uniform sampler2D tDiffuse;
uniform float luminosityThreshold, smoothWidth;
varying vec2 vUv;
${CLEAN}
void main() {
  vec3 c = clean(texture2D(tDiffuse, vUv).rgb);
  float bright = smoothstep(luminosityThreshold, luminosityThreshold + smoothWidth, dot(c, vec3(0.2126, 0.7152, 0.0722)));
  gl_FragColor = vec4(c * bright, bright);
}`;

// Verzerrung der Druckwelle, Zug bei Tempo, Randabfall, Filmkurve und Korn in einem Durchgang.
const FINAL = {
  uniforms: {
    tDiffuse: { value: null },
    uAspect: { value: 1.6 },
    uWave: { value: [0, 0, 0, 0] }, // Mitte, Halbmesser, Stärke (Bildmaß)
    uFocus: { value: [0.5, 0.5] },
    uZoom: { value: 0 },
    uDrag: { value: [0, 0] },
    uFade: { value: 1 },
    uTime: { value: 0 },
    uLine: { value: [0, 0] },
  },
  vertexShader: `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`,
  fragmentShader: `
uniform sampler2D tDiffuse;
uniform float uAspect, uZoom, uFade, uTime;
uniform vec4 uWave;
uniform vec2 uFocus, uDrag, uLine;
varying vec2 vUv;
${CLEAN}
float square(float x) { return x * x; }
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
  vec2 uv = vUv;
  vec2 d = (uv - uWave.xy) * vec2(uAspect, 1.0);
  float r = length(d);
  float ring = exp(-square((r - uWave.z) * 17.0)) * uWave.w;
  uv -= d / max(r, 0.001) * ring * 0.045;
  float grain = hash(gl_FragCoord.xy + fract(uTime) * 61.0);
  vec2 pull = (uFocus - uv) * uZoom * smoothstep(0.08, 0.6, length((uv - uFocus) * vec2(uAspect, 1.0))) + uDrag;
  vec3 c = vec3(0.0);
  if (dot(pull, pull) > 1e-7) {
    for (int i = 0; i < 14; i++) c += clean(texture2D(tDiffuse, uv + pull * (float(i) + grain) / 14.0).rgb);
    c /= 14.0;
  } else c = clean(texture2D(tDiffuse, uv).rgb);
  c += vec3(0.1, 0.17, 0.26) * ring * ring * 0.1;
  // Der erste Strich: eine senkrechte Lichtlinie im Dunkel
  vec2 l = (vUv - vec2(0.5, 0.53)) * vec2(uAspect, 1.0);
  float along = 1.0 - smoothstep(uLine.y * 0.4, uLine.y + 0.001, abs(l.y));
  c += (vec3(1.0) * exp(-abs(l.x) * 900.0) * 2.0 + vec3(0.25, 0.5, 0.85) * exp(-abs(l.x) * 34.0) * 0.12) * along * uLine.x;
  c *= 1.0 - 0.5 * smoothstep(0.35, 1.15, length((vUv - 0.5) * vec2(1.25, 1.0)) * 1.35);
  c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
  c = mix(1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, c * 12.92, step(c, vec3(0.0031308)));
  c += (grain - 0.5) * 0.018;
  gl_FragColor = vec4(mix(vec3(2.0, 4.0, 10.0) / 255.0, max(c, vec3(2.0, 4.0, 10.0) / 255.0), uFade), 1.0);
}`,
};

// ---------------------------------------------------------------------------------------- Bühne

export interface IntroFrame {
  t: number;
  variant: Variant;
  /** Abstand zum letzten Bild in Sekunden, für die Leistungsregelung. */
  dt: number;
  width: number;
  height: number;
  /** Bildpunkte je Punkt der Kern-Ansicht. */
  ratio: number;
  pixels: number;
  team: { at: [number, number]; color: string }[];
}

export function createIntroWorld(renderer: WebGLRenderer, camera: PerspectiveCamera, mac: boolean) {
  const scene = new Scene();
  scene.fog = new FogExp2(0x010205, 0.036);
  scene.background = new Color(0x010205);
  const sky = studio(renderer);
  scene.environment = sky.texture;

  const { material: skin, uniforms: plates } = armour();
  const guardian = createGuardian(skin);
  guardian.root.scale.setScalar(SIZE);
  guardian.pose({ ...figureAt("landung", LAND_AT + 0.45) }, 0);
  const holo = swarm(mac ? 7000 : 11_000, guardian.sample(mac ? 7000 : 11_000));

  // Das Spiegelbild im Boden teilt sich Geometrie und Material mit der Figur.
  const twin = guardian.root.clone();
  const mirror = new Group();
  mirror.scale.y = -1;
  mirror.position.y = 2 * FLOOR;
  mirror.add(twin);
  const pairs: [Object3D, Object3D][] = [];
  const link = (a: Object3D, b: Object3D) => {
    pairs.push([a, b]);
    a.children.forEach((child, i) => link(child, b.children[i]!));
  };
  link(guardian.root, twin);

  const { group: pillars, seam } = hall(sky.texture);
  const floor = ground();
  const halo = new Group();
  const dials = DIALS.map((spec) => ({ spec, mesh: dial(spec) }));
  halo.add(...dials.map((d) => d.mesh));
  const steel = new MeshStandardMaterial({ color: 0xb9bcc0, metalness: 1, roughness: 0.22 });
  const gates = GATES.map((gate, i) => {
    const frame = new Group();
    frame.position.set(gate.x, gate.y, gate.z);
    frame.rotation.set(0.05 * (i - 1), 0.12 * (1 - i), 0);
    const rim = new Mesh(new TorusGeometry(gate.radius, 0.014, 6, 128), steel);
    const scale = dial({ r: gate.radius * 0.93, ticks: 180, tickLen: 0.03, width: 0.006, alpha: 1.6, spin: 0.2 - 0.2 * i, from: 0, tilt: [0, 0], color: ICE });
    const outer = dial({ r: gate.radius * 1.12, width: 0.008, segments: 6, fill: 0.7, alpha: 1.1, spin: 0, from: 0, tilt: [0, 0], color: ICE });
    frame.add(rim, scale, outer);
    return { frame, scale, outer };
  });
  for (const { mesh } of dials) mesh.material.depthTest = true;
  for (const { scale, outer } of gates) scale.material.depthTest = outer.material.depthTest = true;
  const air = dust(mac ? 260 : 420);
  const tail = ribbon();
  const plume = new Group();
  const jet = [0, Math.PI / 2].map((turn) => {
    const mesh = plane(0.34, 1.25, PLUME_FRAGMENT, { uAlpha: 0, uTime: 0 });
    mesh.material.depthTest = true;
    mesh.position.y = -0.5;
    mesh.rotation.y = turn;
    return mesh;
  });
  plume.add(...jet);
  plume.position.copy(NOZZLE);
  guardian.chest.add(plume);
  // Zwei Kanten von hinten, sie wandern mit der Kamera: die Silhouette bleibt immer lesbar.
  const rims = [new DirectionalLight(0xa9d4ff, 3.2), new DirectionalLight(0xffffff, 1.8), new DirectionalLight(0xcfe4ff, 1.1)];
  for (const rim of rims) scene.add(rim, rim.target);
  const aura = plane(1, 1, AURA_FRAGMENT, { uAlpha: 0 });
  aura.material.depthTest = true;
  aura.renderOrder = 1.5; // hinter allem Leuchtenden, die Figur davor verdeckt es
  scene.add(aura, guardian.root, mirror, pillars, floor, halo, ...gates.map((g) => g.frame), air, holo, tail.mesh);
  for (const object of [halo, air, holo, tail.mesh, ...jet, ...gates.flatMap((g) => [g.scale, g.outer])]) object.renderOrder = 2;
  for (const { mesh } of dials) mesh.renderOrder = 2;

  // Zum Team und zum Kern gehören eigene Lichtbahnen; sie liegen in der Kern-Ansicht.
  const overlay = new Group();
  const trails = TEAM_SPOTS.map(() => comet(260, CYAN));
  const flash = plane(1.8, 1.8, FLASH_FRAGMENT, { uAlpha: 0 });
  overlay.add(...trails, flash);

  const govern = createGovernor(mac ? 1 : 0);
  let level = -1;
  let size = "";
  let composer: EffectComposer | null = null;
  let final: ShaderPass | null = null;
  let bloom: UnrealBloomPass | null = null;
  const drop = () => {
    composer?.passes.forEach((pass) => pass.dispose());
    composer?.dispose();
    composer = null;
  };
  const setup = (width: number, height: number, ratio: number) => {
    drop();
    const quality = QUALITY[level]!;
    const fine = Math.min(ratio, quality.ratio);
    const [w, h] = [Math.max(2, Math.round(width * fine)), Math.max(2, Math.round(height * fine))];
    composer = new EffectComposer(renderer, new WebGLRenderTarget(w, h, { type: HalfFloatType, samples: quality.samples }));
    composer.setPixelRatio(1);
    composer.addPass(new RenderPass(scene, camera));
    composer.addPass((bloom = new UnrealBloomPass(new Vector2(w, h), 0.5, 0.62, 1)));
    bloom.materialHighPassFilter.fragmentShader = BRIGHT_FRAGMENT;
    composer.addPass((final = new ShaderPass(FINAL)));
    composer.setSize(w, h);
    bloom.setSize(w * quality.bloom * 2, h * quality.bloom * 2);
  };

  const [position, focus, tip, before] = [new Vector3(), new Vector3(), new Vector3(), new Vector3()];
  const [right, up, back, axis] = [new Vector3(), new Vector3(), new Vector3(), new Vector3()];
  const attitude = new Quaternion();
  const anchorAt = (shot: ShotName, t: number, x: number, y: number, z: number, target: Vector3) =>
    target.set(x, y, z).multiplyScalar(SIZE).applyQuaternion(attitudeAt(shot, t, attitude)).add(positionAt(shot, t, position));

  const render = ({ t, variant, dt, width, height, ratio, pixels, team }: IntroFrame) => {
    const wanted = govern(dt);
    if (wanted !== level || size !== `${width}x${height}`) {
      level = wanted;
      size = `${width}x${height}`;
      setup(width, height, ratio);
    }
    const aspect = width / height;
    const shot = shotAt(variant, t);
    const { name } = shot;
    const landing = name === "landung";
    const calm = name === "ruhe";
    const flying = name === "vorbei" || name === "jagd" || name === "abgang";
    const f = figureAt(name, t);

    // Kamera
    const view = viewAt(shot, t);
    camera.fov = view.fov;
    camera.near = 0.05;
    camera.far = 90;
    camera.position.copy(view.at);
    camera.lookAt(view.look);
    camera.rotateZ(view.tilt);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    camera.matrixWorld.extractBasis(right, up, back);

    // Figur
    const seen = present(name, t);
    guardian.root.visible = mirror.visible = seen;
    positionAt(name, t, guardian.root.position);
    attitudeAt(name, t, guardian.root.quaternion);
    guardian.pose(f, t);
    plates.uBuild.value = f.build;
    plates.uMelt.value = f.melt;
    plates.uScan.value = f.scan;
    plates.uSeam.value = f.seam;
    plates.uPower.value = f.power * (1 - 0.6 * f.melt);
    for (const [a, b] of pairs) {
      b.position.copy(a.position);
      b.quaternion.copy(a.quaternion);
      b.scale.copy(a.scale);
    }
    // Längs in den Strahl geblickt stapelt sich sein Licht zu einem Fleck: dann dimmen
    const along = Math.abs(axis.setFromMatrixColumn(plume.matrixWorld, 1).normalize().dot(back));
    for (const mesh of jet) {
      put(mesh.material, { uAlpha: f.thrust * (landing ? 0.8 : 1) * (1 - 0.88 * along ** 3), uTime: t });
      mesh.visible = f.thrust > 0.01;
    }
    plume.scale.set(1, 0.6 + 0.4 * f.fly, 1);

    // Zwei Kanten hinter der Figur und ein weiches Licht von vorn oben, aus Sicht der Kamera
    rims.forEach((rim, i) => {
      rim.target.position.copy(guardian.root.position);
      rim.position.copy(guardian.root.position).addScaledVector(right, [-3, 3.2, -2.2][i]!).addScaledVector(up, [2.6, 1, 2.4][i]!).addScaledVector(back, [-2.6, -2.2, 3][i]!);
    });
    const dawn = ramp(t, -0.4, 0.9);
    scene.environmentIntensity = name === "aufbau" ? 0.7 + 0.6 * dawn : 1.3;
    aura.visible = seen;
    aura.position.copy(guardian.root.position).addScaledVector(back, flying ? -1.4 : -0.9);
    aura.quaternion.copy(camera.quaternion);
    aura.scale.setScalar(flying ? 5.2 : 4.4);
    put(aura.material, { uAlpha: (name === "aufbau" ? 0.45 + 0.55 * dawn : name === "gesicht" ? 0.8 : 1) * (1 - ramp(t, MELT_AT + 0.2, 9.45)) });

    // Halle: die Lichtlinien der Säulen zünden nacheinander in die Tiefe
    const wake = name === "aufbau" ? 0.35 + 0.35 * ramp(t, 0, 1.6) : name === "gesicht" ? 0.55 : name === "start" ? 0.7 + 0.3 * ramp(t, IGNITE_AT, IGNITE_AT + 0.2) : 1;
    const gone = variant === "senden" ? 1 - ramp(t, 7.0, 8.3) : 1 - ramp(t, MELT_AT + 0.2, 9.5);
    put(seam, {
      uLevel: wake * gone * (name === "abgang" || landing || calm ? 0.6 : flying ? 0.5 : 0.8),
      uFront: name === "aufbau" ? 8 + 50 * ramp(t, 0, 2.4) : 80,
      uGlow: name === "jagd" ? 0.12 : 0,
      uPass: guardian.root.position.z,
    });

    // Boden und Druckwelle
    const burst = landing ? LAND_AT : IGNITE_AT;
    const age = t - burst;
    const live = age > 0 && age < 1.1 && !flying && !calm;
    const run = live ? 1 - (1 - age / 1.1) ** 2.4 : 0;
    put(floor.material, {
      uLines: (0.4 + 0.6 * ramp(t, 0, 1.6)) * (flying ? 0.7 : 1) * gone,
      uPool: (landing || calm ? 1.2 : name === "start" || name === "aufbau" ? 1.4 * dawn : 0) * gone,
    });
    floor.material.uniforms.uWave!.value = [0, 0, run * 6.5, live ? (1 - run) ** 1.4 : 0];

    // Messringe: Hologramm, dann Nimbus hinter der Figur; die Zündung sprengt sie auseinander
    const portal = landing || calm; // hier steht der Nimbus schon
    const lock = portal ? 1 : ramp(t, 1.2, BUILT_AT);
    halo.visible = portal ? t < 9.2 : !flying && t < IGNITE_AT + 0.5;
    halo.position.set(0, CORE_SPOT.y, -0.42 * lock); // erst um das Hologramm, dann hinter der Figur
    dials.forEach(({ spec, mesh }, i) => {
      const at = (spec.from - 0.55) * 0.6 - 0.25;
      const drawn = portal ? 1 : ramp(t, at, at + 0.6);
      const blown = portal ? 0.5 * ramp(t, MELT_AT, 9.2) : ramp(t, IGNITE_AT, IGNITE_AT + 0.45);
      mesh.rotation.set(spec.tilt[0] * (1 - lock), spec.tilt[1] * (1 - lock), 0);
      mesh.scale.setScalar((0.85 + 0.15 * drawn) * (1 + blown * (0.6 + i * 0.12)) * (portal ? 1 : 1 - 0.04 * ramp(t, IGNITE_AT - 0.3, IGNITE_AT - 0.05) * (1 - blown)));
      put(mesh.material, {
        uSweep: drawn * 1.001,
        uTurn: spec.spin * t * (1 + 2 * (1 - lock)) + i * 0.17,
        uScan: -t * (0.35 + 0.05 * i) * (i % 2 ? 1 : -1) * (1 - 0.8 * lock),
        uAlpha: spec.alpha * (1 - 0.62 * lock) * (portal ? 1 - ramp(t, MELT_AT, 9.1) : 1 - blown) * (name === "gesicht" ? 0.5 : 1) * 0.8,
      });
    });

    // Lichtstaub
    const early = !landing;
    holo.visible = early ? name === "aufbau" : t > MELT_AT - 0.05 && t < 9.8;
    put(holo.material, {
      uGather: early ? ramp(t, -0.5, 0.6) : 1,
      uForm: early ? ramp(t, 0.2, 1.0) : 1,
      uCollapse: early ? 0 : ramp(t, MELT_AT + 0.1, 9.55),
      uTime: t,
      uSize: 1.9 * pixels * Math.min(1, QUALITY[level]!.ratio / ratio + 0.2),
      uAlpha: early ? (0.5 + 0.5 * ramp(t, 0, 0.3)) * (1 - ramp(t, 1.1, 1.8)) * 0.8 : ramp(t, MELT_AT, MELT_AT + 0.35) * (1 - ramp(t, 9.25, 9.75)) * (0.85 - 0.6 * ramp(t, 8.7, 9.3)),
    });

    gates.forEach(({ frame, scale, outer }, i) => {
      frame.visible = name === "jagd";
      const hit = pulse(t, 5.53 + i * 0.15, 0.3, 0.2);
      put(scale.material, { uSweep: 1.001, uTurn: t * 0.1 * (i % 2 ? 1 : -1), uAlpha: 0.5 + 0.3 * hit });
      put(outer.material, { uSweep: 1.001, uTurn: -t * 0.2, uAlpha: 0.28 + 0.2 * hit });
    });

    // Schweif und Spitzen der Schwingen
    const lit = (landing ? (0.35 + 0.65 * f.fly) * (1 - ramp(t, LAND_AT - 0.1, LAND_AT + 0.4)) : name === "abgang" ? 1 - ramp(t, EXIT_AT + 0.05, 7.7) : f.thrust) * (name === "aufbau" || name === "gesicht" || calm ? 0 : 1);
    // Nach dem Abgang bleibt der Schweif stehen und verglüht
    const head = name === "abgang" ? Math.min(t, EXIT_AT + 0.12) : t;
    const seconds = name === "jagd" ? 0.42 : name === "start" ? 1 : name === "abgang" ? 0.4 : 0.6;
    tail.mesh.visible = lit > 0.01;
    put(tail.material, { uAlpha: lit * (name === "jagd" ? 0.55 : 1), uTime: t });
    if (tail.mesh.visible) tail.lay((back, target) => anchorAt(name, name === "start" ? Math.max(IGNITE_AT + 0.04, head - back) : head - back, 0, NOZZLE.y - 0.35, NOZZLE.z, target), seconds, name === "jagd" ? 0.12 : 0.2, camera.position);

    // Luft: Teilchen ziehen sich mit dem Tempo der Kamera
    const pace = shot.from + 0.02 < t ? before.copy(viewAt(shot, t - 0.02).at).sub(view.at) : before.set(0, 0, 0);
    (air.material.uniforms.uEye!.value as Vector3).copy(view.at);
    (air.material.uniforms.uStreak!.value as Vector3).copy(pace).multiplyScalar(0.9).add(tip.set(0, 0.006, 0));
    put(air.material, { uAlpha: (name === "jagd" ? 0.55 : 0.3) * gone });

    // Schlussbild
    const u = final!.uniforms as Record<string, IUniform>;
    focus.copy(guardian.root.position).project(camera);
    const centre = [focus.x * 0.5 + 0.5, focus.y * 0.5 + 0.5];
    u.uAspect!.value = aspect;
    u.uFocus!.value = name === "jagd" ? centre : [0.5, 0.5];
    const rush = name === "vorbei" ? pulse(t, 4.72, 0.12, 0.12) : 0;
    u.uZoom!.value = name === "jagd" ? 0.045 : 0.06 * rush;
    u.uDrag!.value = name === "abgang" ? [0.009 * pulse(t, EXIT_AT - 0.06, 0.1, 0.1), 0] : [0, 0];
    u.uWave!.value = [0.5, landing ? 0.2 : 0.3, live ? run * 1.5 : 0, live ? (1 - run) * (landing ? 0.12 : 1) : 0];
    u.uTime!.value = t;
    u.uLine!.value = [calm ? 0 : 1 - ramp(t, 0.1, 0.7), 0.42];
    u.uFade!.value = variant === "senden" ? 1 - ramp(t, 7.4, 8.7) : (calm ? ramp(t, -0.2, 0.9) : 1) * (1 - ramp(t, MELT_AT + 0.45, 9.75));
    bloom!.strength = 0.5 + 0.25 * pulse(t, burst, 0.05, 0.25) * (calm || flying ? 0 : 1);
    composer!.render(dt);

    // Lichtbahnen vom Kern zum Team, ein weiches Aufleuchten, wenn der Kern steht
    flash.position.set(0, CORE_SPOT.y, 0);
    const born = variant === "senden" ? 8.1 : 9.2;
    put(flash.material, { uAlpha: (calm ? 0 : 0.7) * ramp(t, born - 0.6, born) * (1 - ramp(t, born, born + 0.6)) });
    trails.forEach((trail, i) => {
      const member = team[i];
      if (!member) return;
      const [x, y] = member.at;
      const way = i === 1 ? -1 : 1;
      path(trail, [0, CORE_SPOT.y, 0], [x / 2 - (y - CORE_SPOT.y) * 0.55 * way, (CORE_SPOT.y + y) / 2 + x * 0.4 * way, 0.5], [x, y, 0]);
      const gone = (t - trailStart(i)) / TRAIL_SECONDS;
      (trail.material.uniforms.uColor!.value as Color).set(member.color);
      trail.visible = !calm && gone > 0 && gone < 1.7;
      put(trail.material, { uU: gone * (1.6 - 0.6 * Math.min(1, gone)), uLength: 0.55, uSize: 2.3 * pixels, uJitter: 0.007, uAlpha: 1 });
    });
  };

  /** Übersetzt alle Programme, ohne das Bild anzuhalten: das erste Bild kommt dann ohne Ruck. */
  const ready = async () => {
    level = 0;
    setup(64, 36, 1);
    renderer.setRenderTarget(composer!.readBuffer); // wie später: gleiches Ziel, gleiche Programme
    const flight = renderer.compileAsync(scene, camera);
    renderer.setRenderTarget(null);
    await Promise.all([flight, renderer.compileAsync(overlay, camera)]);
    level = -1; // Größe und Stufe stehen erst mit dem ersten Bild fest
  };

  const dispose = () => {
    drop();
    overlay.removeFromParent();
    for (const top of [scene, overlay]) {
      top.traverse((object) => {
        const part = object as Partial<Mesh<BufferGeometry, ShaderMaterial>>;
        part.geometry?.dispose();
        part.material?.dispose();
        if (object instanceof InstancedMesh) object.dispose();
      });
    }
    guardian.dispose();
    sky.dispose();
  };

  return { overlay, render, ready, dispose, level: () => Math.max(0, level) };
}

/** Meldet auch, was three.js sonst nur auf die Konsole schreibt: ein nicht übersetztes Programm wirft
 *  keinen Fehler, es bliebe nur unsichtbar. */
export function watchShaders(renderer: WebGLRenderer, onError: (text: string) => void) {
  renderer.debug.onShaderError = (gl, program) => onError(`Shader: ${gl.getProgramInfoLog(program) ?? "unbekannt"}`);
}

const pause = () => new Promise((resolve) => setTimeout(resolve, 120));

/**
 * Im Leerlauf nach dem Programmstart: die Sequenz einmal winzig und unsichtbar zeichnen. Der Treiber
 * merkt sich die übersetzten Programme, der Speicher wird gleich wieder frei. Bricht ab, sobald
 * `needed` nein sagt. Ergebnis: Fehlertext oder leer.
 */
export async function warmIntro(mac: boolean, needed: () => boolean): Promise<string> {
  let problem = "";
  const canvas = document.createElement("canvas");
  let renderer: WebGLRenderer | null = null;
  let world: ReturnType<typeof createIntroWorld> | null = null;
  try {
    renderer = new WebGLRenderer({ canvas, antialias: true, alpha: false });
    watchShaders(renderer, (text) => (problem ||= text));
    const camera = new PerspectiveCamera(30, 1.6, 0.1, 30);
    world = createIntroWorld(renderer, camera, mac);
    await world.ready();
    for (const t of [0.5, 2.4, 3.2, 4.4, 5.5, 6.5, 7.6, 9]) {
      if (!needed()) break;
      world.render({ t, variant: "allein", dt: 1 / 60, width: 64, height: 40, ratio: 1, pixels: 1, team: [] });
      await pause();
    }
  } catch (error) {
    problem ||= String(error);
  } finally {
    world?.dispose();
    renderer?.dispose();
    renderer?.forceContextLoss();
  }
  return problem;
}
