// Der Wächter: eine eigene Figur aus schwarzem Obsidian und Platin, ganz aus Formeln. Kein Gesicht,
// nur eine senkrechte Lichtnaht; Glieder, die in Klingen auslaufen; Schwingen aus gestaffelten
// Lamellen; Antrieb aus einem Lichtspalt im Rücken. Körper sind Schalen über Querschnitten, die
// Platten liegen als eigene Teile darauf, mit schmaler Platinkante.

import { BufferAttribute, BufferGeometry, Group, Mesh, Vector3, type Material } from "three";
import { cloudPoints } from "./kern";
import type { Figure } from "./flug";

type Pair = readonly [number, number];
/** Querschnitt: Höhe, halbe Breite, halbe Tiefe, Versatz vor/zurück, Versatz seitlich. */
type Section = readonly [y: number, w: number, d: number, z?: number, x?: number];
type Surface = (u: number, v: number, target: Vector3) => Vector3;

// Umrisse, rechte Hälfte von vorn nach hinten; die linke wird gespiegelt.
const TORSO: Pair[] = [[0, 1], [0.42, 0.92], [0.86, 0.5], [1, 0], [0.82, -0.58], [0.4, -0.88], [0, -0.78]];
const LIMB: Pair[] = [[0, 1], [0.52, 0.6], [0.96, 0.08], [0.8, -0.5], [0.3, -0.95], [0, -1]];
const HELM: Pair[] = [[0, 1], [0.5, 0.66], [0.94, 0.12], [0.86, -0.4], [0.42, -0.9], [0, -1]];
const BLADE: Pair[] = [[0, 1], [1, 0], [0, -1]];

const STEPS = 240;
/** Geschlossener Umriss als Tabelle: ebene Flächen mit leicht gebrochenen Kanten. */
function outline(half: Pair[], soft: number): Float32Array {
  const loop = [...half, ...half.slice(1, -1).reverse().map(([x, z]): Pair => [-x, z])];
  const lengths = loop.map(([x, z], i) => Math.hypot(loop[(i + 1) % loop.length]![0] - x, loop[(i + 1) % loop.length]![1] - z));
  const total = lengths.reduce((a, b) => a + b, 0);
  const raw = Array.from({ length: STEPS }, (_, i) => {
    let rest = (i / STEPS) * total;
    let edge = 0;
    while (rest > lengths[edge]!) rest -= lengths[edge++]!;
    const [a, b] = [loop[edge]!, loop[(edge + 1) % loop.length]!];
    const k = rest / lengths[edge]!;
    return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k] as const;
  });
  const table = new Float32Array(STEPS * 2);
  for (let i = 0; i < STEPS; i++) {
    let [x, z] = [0, 0];
    for (let k = -soft; k <= soft; k++) {
      const [px, pz] = raw[(i + k + STEPS) % STEPS]!;
      x += px / (2 * soft + 1);
      z += pz / (2 * soft + 1);
    }
    table.set([x, z], i * 2);
  }
  return table;
}

/** Schale über Querschnitten: u läuft einmal herum (0 vorn, 0.25 außen, 0.5 hinten), v der Länge nach. */
function loft(half: Pair[], sections: readonly Section[], soft = 3): Surface {
  const table = outline(half, soft);
  const last = sections.length - 1;
  const at = (i: number, d: number) => sections[Math.min(last, Math.max(0, i))]![d] ?? 0;
  const along = (i: number, k: number, d: number) => {
    const [a, b, c, e] = [at(i - 1, d), at(i, d), at(i + 1, d), at(i + 2, d)];
    return b + 0.5 * k * (c - a + k * (2 * a - 5 * b + 4 * c - e + k * (3 * (b - c) + e - a)));
  };
  return (u, v, target) => {
    const f = Math.min(1, Math.max(0, v)) * last;
    const i = Math.min(last - 1, Math.floor(f));
    const turn = (((u % 1) + 1) % 1) * STEPS;
    const n = Math.floor(turn) % STEPS;
    const m = (n + 1) % STEPS;
    const k = turn - Math.floor(turn);
    const x = table[n * 2]! * (1 - k) + table[m * 2]! * k;
    const z = table[n * 2 + 1]! * (1 - k) + table[m * 2 + 1]! * k;
    return target.set(
      x * Math.max(0, along(i, f - i, 1)) + along(i, f - i, 4),
      along(i, f - i, 0),
      z * Math.max(0, along(i, f - i, 2)) + along(i, f - i, 3),
    );
  };
}

interface Look {
  /** Höhe über dem Körper und Wandstärke. */
  raise?: number;
  deep?: number;
  /** 0 Obsidian, 1 Platin. */
  platin?: number;
  bevel?: number;
}

/** Sammelt die Flächen eines starren Teils in einer Geometrie. */
class Part {
  private position: number[] = [];
  private normal: number[] = [];
  private look: number[] = []; // Platin, Leuchten, Matt
  private plate: number[] = []; // Mitte der Platte und ihr Zufallswert (-1: Körper darunter)
  private index: number[] = [];
  private plates = 0;
  constructor(private seed: number) {}

  /** Dreht jedes Dreieck so, dass es dahin zeigt, wohin seine Ecken zeigen. */
  private triangle(a: number, b: number, c: number) {
    const [pa, pb, pc] = [a, b, c].map((i) => new Vector3().fromArray(this.position, i * 3)) as [Vector3, Vector3, Vector3];
    const face = pb.sub(pa).cross(pc.sub(pa));
    const facing = [a, b, c].reduce((sum, i) => sum.add(new Vector3().fromArray(this.normal, i * 3)), new Vector3());
    if (face.dot(facing) >= 0) this.index.push(a, b, c);
    else this.index.push(a, c, b);
  }

  private grid(cols: number, rows: number, vertex: (i: number, j: number) => [Vector3, Vector3, number, number, number], flying: boolean) {
    const base = this.position.length / 3;
    const centre = new Vector3();
    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < cols; i++) {
        const [p, n, platin, glow, matt] = vertex(i, j);
        centre.add(p);
        this.position.push(p.x, p.y, p.z);
        this.normal.push(n.x, n.y, n.z);
        this.look.push(platin, glow, matt);
      }
    }
    centre.divideScalar(cols * rows);
    const seed = flying ? (this.seed + this.plates++ * 0.6180339887) % 1 : -1;
    for (let i = 0; i < cols * rows; i++) this.plate.push(centre.x, centre.y, centre.z, seed);
    for (let j = 0; j < rows - 1; j++) {
      for (let i = 0; i < cols - 1; i++) {
        const a = base + j * cols + i;
        this.triangle(a, a + cols, a + 1);
        this.triangle(a + 1, a + cols, a + cols + 1);
      }
    }
  }

  /** Der dunkle Körper unter den Platten. */
  body(surface: Surface, rows = 18, platin = 0) {
    const cols = 25;
    this.grid(cols, rows, (i, j) => {
      const [u, v] = [i / (cols - 1), j / (rows - 1)];
      return [surface(u, v, new Vector3()), normalOf(surface, u, v), platin, 0, platin ? 0 : 1];
    }, false);
    return this;
  }

  /** Eine Platte zwischen vier Ecken (u, v): vorn oben, außen oben, außen unten, vorn unten. */
  panel(surface: Surface, corners: readonly [Pair, Pair, Pair, Pair], { raise = 0.008, deep = 0.012, platin = 0, bevel = 0.0034 }: Look = {}) {
    const [a, b, c, d] = corners;
    const uv = (s: number, t: number): Pair => [
      (a[0] * (1 - s) + b[0] * s) * (1 - t) + (d[0] * (1 - s) + c[0] * s) * t,
      (a[1] * (1 - s) + b[1] * s) * (1 - t) + (d[1] * (1 - s) + c[1] * s) * t,
    ];
    const point = (s: number, t: number) => surface(...uv(s, t), new Vector3());
    const wide = Math.max(0.01, (point(0, 0.5).distanceTo(point(0.5, 0.5)) + point(0.5, 0.5).distanceTo(point(1, 0.5))));
    const tall = Math.max(0.01, (point(0.5, 0).distanceTo(point(0.5, 0.5)) + point(0.5, 0.5).distanceTo(point(0.5, 1))));
    const lanes = (length: number, inner: number) => {
      const edge = Math.min(0.25, bevel / length);
      return [0, 0, ...Array.from({ length: inner }, (_, i) => edge + ((1 - 2 * edge) * i) / (inner - 1)), 1, 1];
    };
    const S = lanes(wide, 10);
    const T = lanes(tall, 9);
    const level = (i: number, n: number) => Math.min(i, n - 1 - i, 2);
    this.grid(S.length, T.length, (i, j) => {
      const [s, t] = [S[i]!, T[j]!];
      const [u, v] = uv(s, t);
      const p = surface(u, v, new Vector3());
      const n = normalOf(surface, u, v);
      const [li, lj] = [level(i, S.length), level(j, T.length)];
      const low = Math.min(li, lj);
      const height = low === 0 ? raise - deep : low === 1 ? raise - bevel * 0.8 : raise;
      const middle = point(0.5, 0.5);
      const out = new Vector3();
      if (li < 2) out.add(point(s, t).sub(point(s < 0.5 ? s + 0.05 : s - 0.05, t)).normalize());
      if (lj < 2) out.add(point(s, t).sub(point(s, t < 0.5 ? t + 0.05 : t - 0.05)).normalize());
      if (low < 2 && out.lengthSq() < 0.01) out.subVectors(p, middle).normalize();
      const tipped = n.clone().multiplyScalar(low === 2 ? 1 : low === 1 ? 0.6 : 0.05).addScaledVector(out, low === 2 ? 0 : 0.8).normalize();
      return [p.addScaledVector(n, height), tipped, low === 2 ? platin : low === 1 ? 1 : 0.3, 0, 0];
    }, true);
    return this;
  }

  /** Dieselbe Platte links und rechts. */
  pair(surface: Surface, corners: readonly [Pair, Pair, Pair, Pair], look?: Look) {
    this.panel(surface, corners, look);
    const [a, b, c, d] = corners.map(([u, v]): Pair => [1 - u, v]) as [Pair, Pair, Pair, Pair];
    return this.panel(surface, [b, a, d, c], look);
  }

  /** Leuchtende Fuge entlang einer Linie auf der Fläche; `glow` über 1 ist die Gesichtsnaht. */
  seam(surface: Surface, line: readonly Pair[], width: number, glow = 1, raise = 0.0095) {
    const count = 22;
    const path = (k: number) => {
      const f = k * (line.length - 1);
      const i = Math.min(line.length - 2, Math.floor(f));
      const [a, b] = [line[i]!, line[i + 1]!];
      return [a[0] + (b[0] - a[0]) * (f - i), a[1] + (b[1] - a[1]) * (f - i)] as const;
    };
    const point = (k: number) => {
      const [u, v] = path(k);
      return surface(u, v, new Vector3()).addScaledVector(normalOf(surface, u, v), raise);
    };
    this.grid(2, count, (i, j) => {
      const k = j / (count - 1);
      const n = normalOf(surface, ...path(k));
      const run = point(Math.min(1, k + 0.02)).sub(point(Math.max(0, k - 0.02)));
      const across = run.cross(n).normalize();
      const taper = Math.pow(Math.sin(Math.PI * Math.min(0.985, Math.max(0.015, k))), 0.45);
      return [point(k).addScaledVector(across, (i ? 0.5 : -0.5) * width * taper), n, 0, glow, 0];
    }, false);
    return this;
  }

  build(): BufferGeometry {
    const geometry = new BufferGeometry();
    const put = (name: string, data: number[], size: number) => geometry.setAttribute(name, new BufferAttribute(new Float32Array(data), size));
    put("position", this.position, 3);
    put("normal", this.normal, 3);
    put("aLook", this.look, 3);
    put("aPlate", this.plate, 4);
    geometry.setIndex(this.index);
    return geometry;
  }
}

function normalOf(surface: Surface, u: number, v: number): Vector3 {
  const e = 0.006;
  const low = Math.max(0, v - e);
  const high = Math.min(1, v + e);
  const du = surface(u + e, v, new Vector3()).sub(surface(u - e, v, new Vector3()));
  const dv = surface(u, high, new Vector3()).sub(surface(u, low, new Vector3()));
  const n = du.cross(dv);
  if (n.lengthSq() < 1e-14) return new Vector3(0, high >= 1 ? -1 : 1, 0);
  // Schalen laufen von oben nach unten oder umgekehrt: nach außen drehen
  const centre = surface(u + 0.5, v, new Vector3());
  return n.normalize().multiplyScalar(n.dot(surface(u, v, new Vector3()).sub(centre)) < 0 ? -1 : 1);
}

// ------------------------------------------------------------------------------------- Bauteile

function torso() {
  const s = loft(TORSO, [
    [-0.03, 0.07, 0.055, 0.0], [0.04, 0.074, 0.06, 0.003], [0.12, 0.104, 0.078, 0.01], [0.21, 0.146, 0.1, 0.016],
    [0.29, 0.172, 0.102, 0.008], [0.35, 0.15, 0.08, -0.008], [0.4, 0.08, 0.056, -0.016], [0.435, 0.046, 0.046, -0.014],
  ]);
  const part = new Part(0.11).body(s, 26);
  // Brust: drei gestaffelte Winkel, die zur Mitte hin fallen
  part.pair(s, [[0.012, 0.74], [0.215, 0.8], [0.25, 0.6], [0.012, 0.5]], { raise: 0.017, deep: 0.022 });
  part.pair(s, [[0.012, 0.485], [0.25, 0.585], [0.255, 0.47], [0.012, 0.36]], { raise: 0.012 });
  part.pair(s, [[0.012, 0.345], [0.25, 0.455], [0.245, 0.34], [0.012, 0.235]], { raise: 0.009 });
  part.pair(s, [[0.012, 0.222], [0.24, 0.325], [0.24, 0.2], [0.012, 0.105]], { raise: 0.007 });
  // Kragen
  part.pair(s, [[0.02, 0.9], [0.24, 0.95], [0.235, 0.83], [0.02, 0.77]], { raise: 0.011, platin: 0.5 });
  // Rücken, dazwischen der Lichtspalt des Antriebs
  part.pair(s, [[0.27, 0.8], [0.475, 0.84], [0.47, 0.56], [0.265, 0.6]], { raise: 0.016, deep: 0.02 });
  part.pair(s, [[0.265, 0.585], [0.47, 0.545], [0.472, 0.33], [0.265, 0.4]], { raise: 0.012 });
  part.pair(s, [[0.26, 0.385], [0.472, 0.315], [0.475, 0.12], [0.255, 0.2]], { raise: 0.008 });
  part.seam(s, [[0, 0.72], [0, 0.14]], 0.0048, 1, 0.004);
  part.seam(s, [[0.5, 0.86], [0.5, 0.3]], 0.016, 1.6, 0.006);
  return part.build();
}

function hips() {
  const s = loft(TORSO, [[0.075, 0.07, 0.055], [0.03, 0.088, 0.066], [-0.03, 0.106, 0.074, -0.003], [-0.085, 0.074, 0.062], [-0.13, 0.02, 0.03]]);
  const part = new Part(0.37).body(s, 16);
  part.pair(s, [[0.012, 0.24], [0.2, 0.13], [0.16, 0.42], [0.012, 0.84]], { raise: 0.01 });
  part.pair(s, [[0.215, 0.12], [0.47, 0.16], [0.47, 0.62], [0.19, 0.44]], { raise: 0.01 });
  // Schöße: schmale Klingen über den Hüften
  for (const [x, z, long, lean] of [[0.104, 0.012, 0.3, 0.05], [0.094, -0.044, 0.36, 0.035], [0.045, -0.078, 0.3, 0.012], [0.03, 0.082, 0.25, -0.03]] as const) {
    for (const way of [1, -1]) {
      const blade = loft(BLADE, [
        [0.03, 0.012, 0.02, z, way * x], [-0.03, 0.013, 0.036, z, way * (x + 0.012)], [-long * 0.55, 0.009, 0.032, z - lean * 0.6, way * (x + 0.024)],
        [-long, 0.001, 0.002, z - lean * 1.7, way * (x + 0.02)],
      ], 3);
      part.panel(blade, [[0.02, 0], [0.48, 0], [0.48, 1], [0.02, 1]], { raise: 0.001, deep: 0.004, bevel: 0.004 });
      part.panel(blade, [[0.52, 0], [0.98, 0], [0.98, 1], [0.52, 1]], { raise: 0.001, deep: 0.004, bevel: 0.004 });
    }
  }
  return part.build();
}

function head() {
  const neck = loft(TORSO, [[-0.05, 0.05, 0.05, -0.014], [-0.01, 0.036, 0.038, -0.008], [0.035, 0.034, 0.038, 0]]);
  // Glatter, hoher Helm, nach hinten gezogen
  const s = loft(HELM, [
    [-0.012, 0.01, 0.014, 0.062], [0.026, 0.034, 0.05, 0.032], [0.075, 0.05, 0.078, 0.01], [0.13, 0.054, 0.094, -0.01],
    [0.185, 0.046, 0.094, -0.034], [0.235, 0.028, 0.074, -0.07], [0.285, 0.005, 0.024, -0.124],
  ], 2);
  // Kamm: eine schmale Klinge vom Scheitel nach hinten
  const crest = loft(BLADE, [[0.09, 0.005, 0.012, -0.094], [0.17, 0.009, 0.036, -0.118], [0.25, 0.01, 0.052, -0.146], [0.35, 0.001, 0.003, -0.226]], 2);
  const part = new Part(0.53).body(neck, 8).body(s, 22);
  part.pair(s, [[0.011, 0.985], [0.17, 0.985], [0.2, 0.12], [0.012, 0.05]], { raise: 0.008, deep: 0.014 }); // Gesichtsschild
  part.pair(s, [[0.185, 0.985], [0.33, 0.985], [0.31, 0.3], [0.212, 0.2]], { raise: 0.006 });
  part.pair(s, [[0.345, 0.985], [0.485, 0.985], [0.485, 0.34], [0.325, 0.3]], { raise: 0.008 });
  part.panel(crest, [[0.02, 0], [0.48, 0], [0.48, 1], [0.02, 1]], { raise: 0.001, deep: 0.004 });
  part.panel(crest, [[0.52, 0], [0.98, 0], [0.98, 1], [0.52, 1]], { raise: 0.001, deep: 0.004 });
  part.seam(s, [[0, 0.88], [0, 0.09]], 0.0072, 2, 0.0105);
  return part.build();
}

function upperArm() {
  const s = loft(LIMB, [[0.02, 0.03, 0.034], [-0.04, 0.043, 0.046], [-0.12, 0.04, 0.045], [-0.2, 0.031, 0.036], [-0.265, 0.025, 0.03]]);
  const cap = loft(HELM, [
    [0.062, 0.014, 0.02, 0, -0.022], [0.045, 0.05, 0.056, 0, -0.006], [0.0, 0.069, 0.074, 0, 0.01], [-0.06, 0.066, 0.07, 0, 0.018],
    [-0.125, 0.05, 0.054, -0.003, 0.02], [-0.18, 0.03, 0.03, -0.01, 0.022],
  ]);
  const part = new Part(0.71).body(s, 14);
  // Schulter: drei Schuppen, die übereinandergreifen
  part.panel(cap, [[0.5, 0.02], [0.0, 0.02], [0.03, 0.42], [0.47, 0.42]], { raise: 0.012, deep: 0.02 });
  part.panel(cap, [[0.47, 0.36], [0.03, 0.36], [0.07, 0.66], [0.43, 0.66]], { raise: 0.005, deep: 0.014 });
  part.panel(cap, [[0.43, 0.6], [0.07, 0.6], [0.16, 1], [0.34, 1]], { raise: -0.002, deep: 0.01, platin: 0.9 });
  part.panel(s, [[0.24, 0.45], [-0.24, 0.45], [-0.2, 0.93], [0.2, 0.93]], { raise: 0.007 });
  part.panel(s, [[0.74, 0.5], [0.26, 0.5], [0.3, 0.93], [0.7, 0.93]], { raise: 0.007 });
  return part.build();
}

function foreArm() {
  const s = loft(LIMB, [
    [0.02, 0.026, 0.03], [-0.04, 0.038, 0.044], [-0.11, 0.037, 0.043], [-0.19, 0.026, 0.031], [-0.25, 0.02, 0.026],
    [-0.31, 0.018, 0.03], [-0.38, 0.01, 0.022, 0.006], [-0.45, 0.001, 0.003, 0.014],
  ]);
  const part = new Part(0.29).body(s, 20);
  part.panel(s, [[0.235, 0.08], [0.012, 0.03], [0.012, 0.52], [0.235, 0.58]], { raise: 0.01 });
  part.panel(s, [[-0.012, 0.03], [-0.235, 0.08], [-0.235, 0.58], [-0.012, 0.52]], { raise: 0.01 });
  part.panel(s, [[0.74, 0.06], [0.26, 0.06], [0.28, 0.6], [0.72, 0.6]], { raise: 0.01 });
  part.panel(s, [[0.22, 0.61], [-0.22, 0.61], [-0.1, 1], [0.1, 1]], { raise: 0.004, deep: 0.008 });
  part.panel(s, [[0.72, 0.62], [0.28, 0.62], [0.4, 1], [0.6, 1]], { raise: 0.004, deep: 0.008, platin: 0.8 });
  part.seam(s, [[0, 0.07], [0, 0.48]], 0.0036, 1, 0.006);
  // Klinge am Ellenbogen
  const fin = loft(BLADE, [[0.1, 0.001, 0.003, -0.085], [0.04, 0.006, 0.02, -0.062], [-0.05, 0.009, 0.024, -0.046], [-0.15, 0.002, 0.006, -0.034]], 3);
  part.panel(fin, [[0.02, 0], [0.48, 0], [0.48, 1], [0.02, 1]], { raise: 0.001, deep: 0.004, bevel: 0.004 });
  part.panel(fin, [[0.52, 0], [0.98, 0], [0.98, 1], [0.52, 1]], { raise: 0.001, deep: 0.004, bevel: 0.004 });
  return part.build();
}

function thigh() {
  const s = loft(LIMB, [[0.03, 0.045, 0.055], [-0.05, 0.064, 0.072], [-0.15, 0.058, 0.068, 0.004], [-0.27, 0.042, 0.05, 0.002], [-0.38, 0.031, 0.038]]);
  const part = new Part(0.83).body(s, 18);
  part.panel(s, [[0.24, 0.2], [0.012, 0.3], [0.012, 0.9], [0.22, 0.82]], { raise: 0.01 });
  part.panel(s, [[-0.012, 0.3], [-0.24, 0.2], [-0.22, 0.82], [-0.012, 0.9]], { raise: 0.01 });
  part.panel(s, [[0.74, 0.22], [0.26, 0.22], [0.24, 0.82], [0.76, 0.82]], { raise: 0.009 });
  return part.build();
}

function shin() {
  const s = loft(LIMB, [
    [0.03, 0.029, 0.036, 0.004], [-0.04, 0.037, 0.044, 0.002], [-0.12, 0.041, 0.052, -0.012], [-0.22, 0.029, 0.037, -0.006], [-0.31, 0.02, 0.026],
    [-0.36, 0.021, 0.036, 0.012], [-0.41, 0.013, 0.026, 0.034], [-0.455, 0.001, 0.003, 0.056],
  ]);
  const part = new Part(0.47).body(s, 22);
  part.panel(s, [[0.13, 0.0], [-0.13, 0.0], [-0.035, 0.34], [0.035, 0.34]], { raise: 0.017, deep: 0.022 }); // Knie
  part.panel(s, [[0.24, 0.16], [0.012, 0.29], [0.012, 0.62], [0.24, 0.6]], { raise: 0.009 });
  part.panel(s, [[-0.012, 0.29], [-0.24, 0.16], [-0.24, 0.6], [-0.012, 0.62]], { raise: 0.009 });
  part.panel(s, [[0.74, 0.14], [0.26, 0.14], [0.28, 0.6], [0.72, 0.6]], { raise: 0.012 });
  part.panel(s, [[0.3, 0.63], [-0.3, 0.63], [-0.2, 1], [0.2, 1]], { raise: 0.005, deep: 0.009 });
  part.seam(s, [[0, 0.32], [0, 0.6]], 0.0036, 1, 0.005);
  return part.build();
}

/** Eine Lamelle der Schwinge: lange, leicht geschwungene Klinge entlang +y. */
function lamella(length: number, width: number, seed: number) {
  const s = loft(BLADE, [
    [0, width * 0.3, 0.007], [0.1 * length, width * 0.72, 0.011, 0, 0], [0.38 * length, width, 0.01, 0.004, -0.006 * length],
    [0.72 * length, width * 0.8, 0.007, 0, 0.012 * length], [0.92 * length, width * 0.36, 0.004, -0.012, 0.05 * length], [length, 0.0008, 0.0008, -0.022, 0.082 * length],
  ], 3);
  const part = new Part(seed);
  part.panel(s, [[0.23, 0], [-0.23, 0], [-0.23, 1], [0.23, 1]], { raise: 0.001, deep: 0.003, bevel: 0.006, platin: 0.38 });
  part.panel(s, [[0.73, 0], [0.27, 0], [0.27, 1], [0.73, 1]], { raise: 0.001, deep: 0.003, bevel: 0.006, platin: 0.38 });
  part.seam(s, [[0, 0.1], [0, 0.62]], 0.0042, 1, 0.003);
  part.seam(s, [[0.5, 0.1], [0.5, 0.62]], 0.0042, 1, 0.003);
  return part.build();
}

const LONG = [1.02, 1.0, 0.95, 0.87, 0.77, 0.65, 0.52];
const COVERTS = [0.46, 0.43, 0.38, 0.32];

/** Punkt am Rücken, an dem Schweif und Antrieb ansetzen (im Oberkörper). */
export const NOZZLE = new Vector3(0, 0.2, -0.12);
/** Eigenmaß der Figur: von der Fußspitze bis zum Scheitel gut 1,55. */
export function createGuardian(material: Material) {
  const root = new Group();
  const geometries: BufferGeometry[] = [];
  const share = (geometry: BufferGeometry) => (geometries.push(geometry), geometry);
  const joint = (parent: Group, geometry: BufferGeometry | null, x: number, y: number, z: number, mirrored = false) => {
    const group = new Group();
    group.position.set(x, y, z);
    if (mirrored) group.scale.x = -1;
    if (geometry) {
      const mesh = new Mesh(geometry, material);
      mesh.frustumCulled = false;
      group.add(mesh);
    }
    parent.add(group);
    return group;
  };
  const hip = joint(root, share(hips()), 0, 0.05, 0);
  const chest = joint(root, share(torso()), 0, 0.12, 0);
  const skull = joint(chest, share(head()), 0, 0.435, 0);
  const [armGeometry, foreGeometry, thighGeometry, shinGeometry] = [share(upperArm()), share(foreArm()), share(thigh()), share(shin())];
  const longs = LONG.map((length, i) => share(lamella(length, 0.066 - i * 0.003, i * 0.13)));
  const shorts = COVERTS.map((length, i) => share(lamella(length, 0.05, 0.5 + i * 0.11)));
  const sides = [false, true].map((left) => {
    // Alles rechts gebaut; links steckt dieselbe Geometrie in einer gespiegelten Gruppe.
    const upper = joint(chest, null, 0, 0, 0, left);
    const lower = joint(hip, null, 0, 0, 0, left);
    const arm = joint(upper, armGeometry, 0.186, 0.318, -0.008);
    const fore = joint(arm, foreGeometry, 0, -0.27, 0);
    const leg = joint(lower, thighGeometry, 0.066, -0.05, 0);
    const calf = joint(leg, shinGeometry, 0, -0.385, 0);
    const hub = joint(upper, null, 0.055, 0.255, -0.105);
    const blades = longs.map((geometry, i) => joint(hub, geometry, 0, 0, -0.012 - i * 0.0085));
    const covers = shorts.map((geometry, i) => joint(hub, geometry, 0, 0, 0.012 - i * 0.007));
    return { arm, fore, leg, calf, hub, blades, covers };
  });

  const pose = (f: Figure, t: number) => {
    const { fly, brake, crouch, spread, sweep } = f;
    const breath = Math.sin(t * 1.9) * (1 - fly);
    const tremble = fly * Math.sin(t * 41) * 0.012;
    hip.position.y = 0.05 - 0.012 * crouch;
    hip.rotation.x = 0.1 * fly - 0.28 * crouch - 0.16 * brake;
    chest.rotation.x = 0.012 * breath + 0.2 * crouch - 0.14 * fly - 0.1 * brake;
    skull.rotation.x = -0.12 * crouch - 0.62 * fly + 0.2 * brake * (1 - crouch) - 0.015 * breath;
    sides.forEach(({ arm, fore, leg, calf, hub, blades, covers }, s) => {
      arm.rotation.set(-0.06 - 0.12 * crouch + 0.42 * fly - 0.22 * brake, 0.18, 0.17 + 0.02 * breath + 0.12 * crouch + 0.16 * fly + 0.5 * brake + tremble);
      fore.rotation.set(-0.24 - 0.35 * crouch + 0.12 * fly - 0.3 * brake, 0, -0.04 - 0.06 * fly);
      leg.rotation.set((s ? -0.02 : 0.05) - 0.5 * crouch + 0.1 * fly - (s ? 0.62 : 0.2) * brake, 0.1 * (1 - fly), 0.055 - 0.035 * fly + 0.05 * brake);
      calf.rotation.x = 0.02 + 0.92 * crouch + 0.04 * fly + (s ? 0.85 : 0.38) * brake;
      // Schwinge: gefaltet hinter dem Rücken, offen als Fächer, im Flug als Pfeil nach hinten
      hub.rotation.set(0.08 * (1 - spread) - 0.1 * brake, -0.12 - 0.2 * spread * (1 - sweep) + 0.32 * brake + tremble, 0);
      blades.forEach((blade, i) => {
        const k = i / (blades.length - 1);
        const folded = 2.93 - 0.06 * k;
        const open = 0.52 + 1.62 * k - 0.24 * brake;
        const dart = 1.72 + 0.98 * k;
        const wide = open + (dart - open) * sweep;
        blade.rotation.z = -(folded + (wide - folded) * easeFan(spread, k));
        blade.scale.setScalar(0.72 + 0.28 * spread);
      });
      covers.forEach((cover, i) => {
        const k = i / (covers.length - 1);
        const open = 0.78 + 1.3 * k - 0.24 * brake;
        const dart = 1.85 + 0.7 * k;
        const folded = 2.8 - 0.1 * k;
        cover.rotation.z = -(folded + (open + (dart - open) * sweep - folded) * easeFan(spread, k));
      });
    });
  };

  /** Punkte auf der stehenden Figur, für das Hologramm davor und das Licht danach. */
  const sample = (count: number): Float32Array => {
    root.updateMatrixWorld(true);
    const meshes: Mesh<BufferGeometry>[] = [];
    root.traverse((object) => object instanceof Mesh && meshes.push(object as Mesh<BufferGeometry>));
    const total = meshes.reduce((sum, mesh) => sum + mesh.geometry.getAttribute("position").count, 0);
    const random = cloudPoints(97, count);
    const out = new Float32Array(count * 3);
    const [a, b] = [new Vector3(), new Vector3()];
    for (let i = 0; i < count; i++) {
      let pick = Math.floor(((i + 0.5) / count) * total);
      let mesh = meshes[0]!;
      for (mesh of meshes) {
        const size = mesh.geometry.getAttribute("position").count;
        if (pick < size) break;
        pick -= size;
      }
      const position = mesh.geometry.getAttribute("position");
      a.fromBufferAttribute(position, pick);
      b.fromBufferAttribute(position, Math.min(position.count - 1, pick + 1));
      if (a.distanceTo(b) < 0.08) a.lerp(b, random[i * 3]! * 0.5 + 0.5);
      a.applyMatrix4(mesh.matrixWorld).toArray(out, i * 3);
    }
    return out;
  };

  const dispose = () => geometries.forEach((geometry) => geometry.dispose());
  return { root, chest, pose, sample, dispose };
}

/** Der Fächer öffnet sich von außen nach innen. */
function easeFan(spread: number, k: number): number {
  const p = Math.min(1, Math.max(0, spread * 1.45 - 0.45 * k));
  return p * p * (3 - 2 * p);
}
