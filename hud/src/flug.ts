// Choreografie der Öffnungs-Sequenz: wo der Wächter fliegt, wie er sich hält und wo die Kamera steht.
// Reine Rechnung (nur Vektoren aus three), damit Tests sie prüfen können. Maße wie in der Kern-
// Ansicht: bei z = 0 ist das Bild 2 hoch, der Boden liegt bei FLOOR, die Halle führt nach -z.

import { Matrix4, Quaternion, Vector3 } from "three";
import { ARRIVE_AT, BUILT_AT, EXIT_AT, IGNITE_AT, INTRO_SECONDS, LAND_AT, MELT_AT, ramp, type Variant } from "./intro";

export const FOV = 30;
/** Abstand der Kern-Kamera: bei z = 0 ist das Bild genau 2 hoch. */
export const DISTANCE = 1 / Math.tan((FOV * Math.PI) / 360);
export const FLOOR = -0.78;
/** Säulenreihen: Abstand von der Mitte, erste Säule und Schritt nach hinten. */
export const PILLARS = { x: 2.7, z: -3, step: 3.1, count: 15 };
/** Messringe in der Halle, durch die er rollt. */
export const GATES = [-19, -22.4, -25.8].map((z, i) => ({ x: [0.35, 0, -0.3][i]!, y: [0.95, 1.05, 0.9][i]!, z, radius: 0.98 }));

type Key = readonly [t: number, ...values: number[]];

/** Weiche Bahn durch Stützpunkte (Hermite); davor und danach geht es gerade weiter. */
export function spline(keys: readonly Key[]) {
  const slope = (i: number, d: number) => {
    const a = keys[Math.max(0, i - 1)]!;
    const b = keys[Math.min(keys.length - 1, i + 1)]!;
    return (b[d]! - a[d]!) / (b[0] - a[0]);
  };
  return (t: number): number[] => {
    const size = keys[0]!.length;
    const last = keys.length - 1;
    let i = 0;
    while (i < last - 1 && t > keys[i + 1]![0]) i++;
    const out: number[] = [];
    for (let d = 1; d < size; d++) {
      const [a, b] = [keys[i]!, keys[i + 1]!];
      if (t <= keys[0]![0]) out.push(keys[0]![d]! + slope(0, d) * (t - keys[0]![0]));
      else if (t >= keys[last]![0]) out.push(keys[last]![d]! + slope(last, d) * (t - keys[last]![0]));
      else {
        const h = b[0] - a[0];
        const u = (t - a[0]) / h;
        const v = 1 - u;
        out.push(v * v * (1 + 2 * u) * a[d]! + u * u * (3 - 2 * u) * b[d]! + u * v * v * h * slope(i, d) - u * u * v * h * slope(i + 1, d));
      }
    }
    return out;
  };
}

/** Werte, die zwischen Marken weich wechseln und davor und danach stehen bleiben. */
export function track(...keys: (readonly [t: number, value: number])[]) {
  return (t: number): number => {
    let value = keys[0]![1];
    for (let i = 1; i < keys.length; i++) value += (keys[i]![1] - keys[i - 1]![1]) * ramp(t, keys[i - 1]![0], keys[i]![0]);
    return value;
  };
}

export type ShotName = "aufbau" | "gesicht" | "start" | "vorbei" | "jagd" | "abgang" | "warten" | "landung";
export interface Shot {
  name: ShotName;
  from: number;
  to: number;
}

const SENDING: Shot[] = [
  { name: "aufbau", from: 0, to: 2.62 },
  { name: "gesicht", from: 2.62, to: 3.22 },
  { name: "start", from: 3.22, to: 4.1 },
  { name: "vorbei", from: 4.1, to: 4.78 },
  { name: "jagd", from: 4.78, to: 6.08 },
  { name: "abgang", from: 6.08, to: INTRO_SECONDS },
];
const LANDING: Shot = { name: "landung", from: ARRIVE_AT, to: INTRO_SECONDS };

/** Einstellungen (Schnittfolge) je Variante, lückenlos von 0 bis zum Ende. */
export function shotsOf(variant: Variant | "offen"): Shot[] {
  if (variant === "senden") return SENDING;
  if (variant === "allein") return [...SENDING.slice(0, -1), { name: "abgang", from: 6.08, to: ARRIVE_AT }, LANDING];
  return [{ name: "warten", from: 0, to: ARRIVE_AT }, LANDING];
}
export const shotAt = (variant: Variant | "offen", t: number): Shot => shotsOf(variant).reduce((found, shot) => (t >= shot.from ? shot : found));

// ------------------------------------------------------------------------------------- Flugbahn

const T0 = IGNITE_AT;
const PATHS: Partial<Record<ShotName, (t: number) => number[]>> = {
  // Senkrecht hinauf: erst schwer, dann weg.
  start: (t) => {
    const s = Math.max(0, t - T0);
    return [0, -0.045 * ramp(t, T0 - 0.24, T0 - 0.04) * (1 - ramp(t, T0, T0 + 0.1)) + 1.2 * s * s + 26 * s ** 4, -0.35 * s];
  },
  // Aus der Tiefe heran und dicht an der Kamera vorbei.
  vorbei: spline([
    [4.0, 0.9, 2.3, -34],
    [4.25, -0.75, 1.0, -20],
    [4.5, -0.1, 0.32, -5.6],
    [4.6, -0.2, 0.3, 0.2],
    [4.75, -0.6, 0.7, 9],
  ]),
  // Durch die Säulenhalle, Kurven links und rechts, dann durch die Messringe.
  jagd: spline([
    [4.6, 0.9, 0.5, 3],
    [4.95, 1.25, 0.35, -5],
    [5.25, -1.2, 0.75, -12],
    [5.53, GATES[0]!.x, GATES[0]!.y, GATES[0]!.z],
    [5.68, GATES[1]!.x, GATES[1]!.y, GATES[1]!.z],
    [5.83, GATES[2]!.x, GATES[2]!.y, GATES[2]!.z],
    [6.15, 0.2, 1.9, -35],
  ]),
  // Aus dem Fluchtpunkt heraus, harte Kurve, nach rechts aus dem Bild.
  abgang: spline([
    [5.85, 0.0, 1.0, -30],
    [6.12, 0.08, 0.56, -13],
    [6.33, 0.14, 0.32, -4.4],
    [6.52, 0.72, 0.28, -1.2],
    [6.68, 2.1, 0.42, -0.5],
    [EXIT_AT, 4.2, 0.7, -0.6],
    [7.0, 9.4, 1.4, -1.2],
  ]),
};

const APPROACH = spline([
  [ARRIVE_AT - 0.1, -7.6, 1.15, -1.7],
  [ARRIVE_AT + 0.12, -3.3, 0.75, -1.0],
  [ARRIVE_AT + 0.34, -1.05, 0.52, -0.35],
  [ARRIVE_AT + 0.56, -0.16, 0.3, -0.02],
  [LAND_AT, 0, 0, 0],
]);
PATHS.landung = (t) => (t >= LAND_AT ? [0, 0, 0] : APPROACH(t));

const still = () => [0, 0, 0];

// Geglättet über einen kurzen Zeitraum: Beschleunigung und damit Schräglage ändern sich stetig.
const SMOOTH = [[-0.09, 0.1], [-0.045, 0.24], [0, 0.32], [0.045, 0.24], [0.09, 0.1]] as const;
const flown = new Set<ShotName>(["vorbei", "jagd", "abgang"]);

/** Mitte des Wächters in dieser Einstellung. */
export function positionAt(shot: ShotName, t: number, target = new Vector3()): Vector3 {
  const path = PATHS[shot] ?? still;
  if (!flown.has(shot)) return target.fromArray(path(t));
  let [x, y, z] = [0, 0, 0];
  for (const [shift, weight] of SMOOTH) {
    const point = path(t + shift);
    x += point[0]! * weight;
    y += point[1]! * weight;
    z += point[2]! * weight;
  }
  return target.set(x, y, z);
}

// Wie sehr er liegt (0 steht, 1 fliegt flach in Flugrichtung), dazu gewollte Rollen in Umdrehungen.
const PRONE: Partial<Record<ShotName, (t: number) => number>> = {
  vorbei: () => 1,
  jagd: () => 1,
  abgang: () => 1,
  landung: track([ARRIVE_AT + 0.16, 1], [LAND_AT - 0.22, 0]),
};
const ROLL: Partial<Record<ShotName, (t: number) => number>> = {
  vorbei: track([4.2, 0.12], [4.62, -0.14]),
  jagd: track([5.4, 0], [5.92, -1]),
};

const UP = new Vector3(0, 1, 0);
const matrix = new Matrix4();
const [ahead, side, belly, before, after, here] = Array.from({ length: 6 }, () => new Vector3()) as [Vector3, Vector3, Vector3, Vector3, Vector3, Vector3];
const flat = new Quaternion();

/** Haltung im Raum: Kopf voraus in Flugrichtung, in Kurven geneigt; stehend zur Kamera gewandt. */
export function attitudeAt(shot: ShotName, t: number, target = new Quaternion()): Quaternion {
  const prone = PRONE[shot]?.(t) ?? 0;
  if (prone === 0) return target.identity();
  const step = 0.05;
  positionAt(shot, t - step, before);
  positionAt(shot, t + step, after);
  positionAt(shot, t, here);
  ahead.subVectors(after, before).divideScalar(2 * step);
  const speed = ahead.length();
  ahead.normalize();
  side.crossVectors(ahead, UP).normalize();
  // Querbeschleunigung in Schräglage übersetzen
  const push = (after.dot(side) - 2 * here.dot(side) + before.dot(side)) / (step * step);
  const bank = Math.max(-1, Math.min(1, push / (6 + speed * 1.6)));
  belly.crossVectors(ahead, side); // zeigt nach unten
  side.crossVectors(ahead, belly);
  flat.setFromRotationMatrix(matrix.makeBasis(side, ahead, belly));
  const roll = bank + (ROLL[shot]?.(t) ?? 0) * Math.PI * 2;
  flat.multiply(new Quaternion().setFromAxisAngle(UP, roll));
  return target.identity().slerp(flat, prone);
}

/** Gelenke, Flügel und Licht zur Zeit t. */
export interface Figure {
  /** Platten: 0 im Dunkel verstreut, 1 am Platz. */
  build: number;
  /** Der dunkle Körper darunter entsteht von unten nach oben. */
  scan: number;
  /** Lichtnaht statt Gesicht, von oben nach unten. */
  seam: number;
  /** Licht in den Fugen. */
  power: number;
  /** Antrieb im Rücken. */
  thrust: number;
  /** Auflösung in Licht. */
  melt: number;
  /** Flughaltung und Bremshaltung der Glieder. */
  fly: number;
  brake: number;
  crouch: number;
  /** Flügel: geöffnet, und wie weit nach hinten gelegt. */
  spread: number;
  sweep: number;
}

const F = {
  build: track([1.45, 0], [BUILT_AT, 1]),
  scan: track([1.3, 0], [2.0, 1]),
  seam: track([2.72, 0], [3.12, 1]),
  power: track([2.35, 0], [3.1, 0.35], [T0 - 0.2, 0.35], [T0, 1]),
  thrust: track([T0 - 0.12, 0], [T0 + 0.03, 1]),
  fly: track([T0, 0], [T0 + 0.3, 1]),
  crouch: track([T0 - 0.26, 0], [T0 - 0.05, 1], [T0 + 0.02, 1], [T0 + 0.14, 0]),
  spread: track([BUILT_AT + 0.6, 0], [T0 - 0.02, 1]),
  sweep: track([T0, 0], [T0 + 0.28, 1]),
};
const L = {
  power: track([LAND_AT, 1], [LAND_AT + 0.3, 0.5]),
  thrust: track([ARRIVE_AT + 0.1, 1], [ARRIVE_AT + 0.3, 0.7], [ARRIVE_AT + 0.62, 1], [LAND_AT + 0.05, 0]),
  melt: track([MELT_AT, 0], [9.35, 1]),
  fly: track([ARRIVE_AT + 0.1, 1], [LAND_AT - 0.25, 0]),
  brake: track([ARRIVE_AT + 0.15, 0], [ARRIVE_AT + 0.5, 1], [LAND_AT - 0.12, 1], [LAND_AT + 0.35, 0]),
  crouch: track([LAND_AT - 0.08, 0], [LAND_AT + 0.06, 1], [LAND_AT + 0.42, 0]),
  spread: track([LAND_AT + 0.02, 1], [LAND_AT + 0.6, 0.62]),
  sweep: track([ARRIVE_AT + 0.08, 1], [ARRIVE_AT + 0.46, 0]),
};

export function figureAt(shot: ShotName, t: number): Figure {
  if (shot === "landung") {
    return {
      build: 1, scan: 1, seam: 1, power: L.power(t), thrust: L.thrust(t), melt: L.melt(t), fly: L.fly(t),
      brake: L.brake(t), crouch: L.crouch(t), spread: L.spread(t), sweep: L.sweep(t),
    };
  }
  return {
    build: F.build(t), scan: F.scan(t), seam: F.seam(t), power: F.power(t), thrust: F.thrust(t), melt: 0, fly: F.fly(t),
    brake: 0, crouch: F.crouch(t), spread: F.spread(t), sweep: F.sweep(t),
  };
}

/** Ist der Wächter in dieser Einstellung überhaupt im Bild? */
export const present = (shot: ShotName, t: number) =>
  shot === "warten" || (shot === "aufbau" && t < 1.3) ? false : shot === "abgang" ? t < EXIT_AT + 0.25 : shot === "landung" ? t < 9.4 : true;

// --------------------------------------------------------------------------------------- Kamera

export interface View {
  at: Vector3;
  look: Vector3;
  fov: number;
  /** Neigung um die Blickachse. */
  tilt: number;
}

const p = new Vector3();
const mix = (a: number, b: number, k: number) => a + (b - a) * k;

export function viewAt(shot: Shot, t: number): View {
  const u = Math.min(1, Math.max(0, (t - shot.from) / (shot.to - shot.from)));
  const view: View = { at: new Vector3(0, 0, DISTANCE), look: new Vector3(), fov: FOV, tilt: 0 };
  switch (shot.name) {
    case "aufbau": {
      // Heran und halb um ihn herum, tief über dem Boden
      const left = 1 - ramp(t, -0.6, 3.1);
      const reach = DISTANCE * (1.02 + 0.8 * left);
      const yaw = -0.24 - 0.55 * left;
      view.at.set(reach * Math.sin(yaw), -0.3 + 0.55 * left, reach * Math.cos(yaw));
      view.look.set(0, 0.04, 0);
      break;
    }
    case "gesicht":
      view.at.set(mix(0.42, 0.3, u), mix(0.62, 0.68, u), mix(1.0, 0.92, u));
      view.look.set(mix(0.05, 0.03, u), 0.66, -0.02);
      view.fov = 26;
      break;
    case "start": {
      // Tief vor ihm, der Blick folgt ihm träge nach oben
      const rise = positionAt("start", t - 0.05, p).y;
      view.at.set(0.62 - 0.1 * u, -0.66, 2.75 + 0.2 * u);
      view.look.set(0, 0.16 + Math.min(4.5, rise * 0.72), 0);
      view.fov = 40;
      break;
    }
    case "vorbei": {
      // Steht in der Halle; er kommt heran und reißt den Blick mit
      positionAt("vorbei", Math.min(t, 4.54), p);
      view.at.set(0.42, 0.02, -1.2);
      view.look.set(p.x * 0.7, p.y * 0.85 + 0.02, Math.min(p.z, -4));
      view.fov = 44;
      view.tilt = -0.1 + 0.16 * u;
      break;
    }
    case "jagd": {
      // Dicht dahinter, mit Verzug: er zieht in den Kurven voraus
      positionAt("jagd", t - 0.085, view.at);
      const near = ramp(t, 4.78, 5.2);
      view.at.set(view.at.x * 0.78, view.at.y + 0.66, view.at.z + mix(0.5, 0.74, near));
      positionAt("jagd", t + 0.02, view.look);
      view.look.y += 0.14;
      view.fov = 52;
      const drift = positionAt("jagd", t + 0.05, p).x - positionAt("jagd", t - 0.05, p).x;
      view.tilt = -drift * 0.28;
      break;
    }
    case "abgang": {
      const back = 1 - ramp(t, 6.75, 7.9);
      view.at.set(0, -0.32 * back, DISTANCE);
      view.look.set(0, 0.1 * back, 0);
      break;
    }
    case "warten": {
      const left = 1 - ramp(t, 0, ARRIVE_AT + 0.6);
      view.at.set(0.5 * left, -0.42 + 0.3 * (1 - left), DISTANCE * (1.42 + 0.75 * left));
      view.look.set(0, 0.16 + 0.14 * left, -1);
      break;
    }
    case "landung": {
      const back = 1 - ramp(t, LAND_AT + 0.1, 9.5);
      view.at.set(0, -0.3 * back, DISTANCE * (1 + 0.42 * back));
      view.look.set(0, 0.16 * back, 0);
      break;
    }
  }
  return view;
}
