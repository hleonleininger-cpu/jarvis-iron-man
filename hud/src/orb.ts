// Hilfen für die Gehirn-Ansicht (M3.11, M3.12), ohne three.js: rein und testbar.

import type { Ring } from "./state";

/** Alle Farbschemata. Die Schlüssel schickt der Core beim Sprachbefehl (befehle.COLORS). */
export const SCHEMES = {
  cyan: { label: "Cyan/Gold", main: 0x2fb8ff },
  rot: { label: "Rot/Pink", main: 0xff3b6b },
  blau: { label: "Blau", main: 0x3b6bff },
  eisblau: { label: "Eisblau", main: 0x9fd8ff },
  indigo: { label: "Indigo", main: 0x6a5cff },
  violett: { label: "Violett", main: 0xa855f7 },
  magenta: { label: "Magenta", main: 0xe83cff },
  pink: { label: "Pink", main: 0xff4fb8 },
  koralle: { label: "Koralle", main: 0xff7a66 },
  orange: { label: "Orange", main: 0xff8a2a },
  gold: { label: "Gold", main: 0xffc23c },
  gelb: { label: "Gelb", main: 0xffe838 },
  limette: { label: "Limette", main: 0xa6ff2e },
  gruen: { label: "Grün", main: 0x2ee66b },
  tuerkis: { label: "Türkis", main: 0x1fe0c0 },
  weiss: { label: "Weiß", main: 0xdfe8f5 },
  regenbogen: { label: "Regenbogen", main: 0xff4fd8 },
} as const;
export type Scheme = keyof typeof SCHEMES;

export function isScheme(value: unknown): value is Scheme {
  return typeof value === "string" && Object.hasOwn(SCHEMES, value);
}

/** Das nächste Schema in der Liste ("andere Farbe"). */
export function nextScheme(scheme: Scheme): Scheme {
  const names = Object.keys(SCHEMES) as Scheme[];
  return names[(names.indexOf(scheme) + 1) % names.length]!;
}

/** Zwei Farben mischen: `part` 0 = a, 1 = b. */
function mix(a: number, b: number, part: number): number {
  let result = 0;
  for (const shift of [16, 8, 0]) {
    const from = (a >> shift) & 0xff;
    result |= Math.round(from + (((b >> shift) & 0xff) - from) * part) << shift;
  }
  return result;
}

/** CSS-Variablen für die Seite. Cyan und Rot stehen fest in hud.css: leer. */
export function themeVars(scheme: Scheme): Record<string, string> {
  if (scheme === "cyan" || scheme === "rot") return {};
  const main = SCHEMES[scheme].main;
  const hex = (value: number) => `#${value.toString(16).padStart(6, "0")}`;
  const rgb = [16, 8, 0].map((shift) => (main >> shift) & 0xff).join(", ");
  const panel = [16, 8, 0].map((shift) => (mix(0x06080c, main, 0.14) >> shift) & 0xff).join(", ");
  return {
    "--rgb": rgb,
    "--cyan": hex(main),
    "--cyan-soft": `rgba(${rgb}, 0.16)`,
    "--line": `rgba(${rgb}, 0.36)`,
    "--bg": hex(mix(0x04060a, main, 0.04)),
    "--bg-panel": `rgba(${panel}, 0.72)`,
    "--text": hex(mix(main, 0xffffff, 0.86)),
    "--muted": hex(mix(main, 0x8a94a0, 0.7)),
  };
}

export const THEME_KEYS = Object.keys(themeVars("blau"));
export type View = "gehirn" | "voll";

/** Punkte gleichmäßig auf einer Kugel (Fibonacci-Gitter), Radius 1. */
export function fibonacciSphere(count: number): Float32Array {
  const points = new Float32Array(count * 3);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i += 1) {
    const y = count === 1 ? 0 : 1 - (i / (count - 1)) * 2;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const angle = golden * i;
    points[i * 3] = Math.cos(angle) * radius;
    points[i * 3 + 1] = y;
    points[i * 3 + 2] = Math.sin(angle) * radius;
  }
  return points;
}

const DECAY_MS = 500; // wie beim Balkenkranz: ohne neue Pegelmeldung fällt der Ausschlag in 0,5 s

/** Stärke 0..1 aus dem Pegel (0..7) des Sprachclients und dem Alter der Meldung. */
export function levelStrength(level: number | null, ageMs: number): number {
  if (level === null) return 0;
  return (Math.max(0, Math.min(7, level)) / 7) * Math.max(0, 1 - ageMs / DECAY_MS);
}

/** Grundunruhe je Zustand (0..1): denken wallt, zuhören/sprechen leicht, schlafen fast nicht. */
export function baseAmplitude(ring: Ring): number {
  switch (ring) {
    case "thinking":
      return 0.18;
    case "executing":
      return 0.14;
    case "error":
      return 0.2;
    case "listening":
    case "speaking":
    case "dictation":
      return 0.1;
    case "confirm":
      return 0.07;
    case "offline":
    case "sleep":
      return 0.015;
    default:
      return 0.045;
  }
}

/** Drehtempo je Zustand in Umdrehungen je Sekunde (grob). */
export function orbSpin(ring: Ring): number {
  switch (ring) {
    case "thinking":
      return 0.12;
    case "executing":
      return 0.09;
    case "error":
      return 0.02;
    case "listening":
    case "speaking":
      return 0.06;
    case "offline":
    case "sleep":
      return 0.005;
    default:
      return 0.025;
  }
}

/** Radius eines Punktes zur Zeit t (Sekunden): 1 plus eine Welle, die mit der Stärke wächst. */
export function pointRadius(x: number, y: number, z: number, t: number, amplitude: number): number {
  const wave = Math.sin(x * 3.1 + t * 1.7) + Math.sin(y * 2.6 - t * 1.3) + Math.sin(z * 3.7 + t * 0.9);
  return 1 + (amplitude * wave) / 3;
}

/** Punktfarbe je Farbschema und Zustand (0xRRGGBB). Rot/Pink ist der Standard. */
function palette(main: number): Record<Ring, number> {
  return {
    offline: mix(main, 0x555a60, 0.75),
    sleep: mix(main, 0x000000, 0.45),
    idle: main,
    listening: mix(main, 0xffffff, 0.35),
    thinking: mix(main, 0xffffff, 0.15),
    speaking: mix(main, 0xffffff, 0.22),
    executing: 0xffc24d,
    error: 0xff3b3b,
    confirm: 0xffa63c,
    dictation: 0xffa63c,
  };
}

const FIXED: Record<"rot" | "cyan", Record<Ring, number>> = {
  rot: {
    offline: 0x6b5a60,
    sleep: 0x8a3a52,
    idle: 0xff3b6b,
    listening: 0xff7aa8,
    thinking: 0xff2e4d,
    speaking: 0xff5c8a,
    executing: 0xffc24d,
    error: 0xffffff,
    confirm: 0xffa63c,
    dictation: 0xffa63c,
  },
  cyan: {
    offline: 0x5a6b78,
    sleep: 0x3a6d8a,
    idle: 0x2fb8ff,
    listening: 0x7df9ff,
    thinking: 0x4fd8ff,
    speaking: 0x3fd0ff,
    executing: 0xffc24d,
    error: 0xff3b3b,
    confirm: 0xffa63c,
    dictation: 0xffa63c,
  },
};

export const ORB_COLORS = Object.fromEntries(
  (Object.keys(SCHEMES) as Scheme[]).map((name) => [
    name,
    name === "rot" || name === "cyan" ? FIXED[name] : palette(SCHEMES[name].main),
  ]),
) as Record<Scheme, Record<Ring, number>>;

/** Akzente (Ringe, Funken): Gold wie bei Iron Man, bei gelben Schemata Weiß, damit sie sich abheben. */
export const ORB_ACCENT = Object.fromEntries(
  (Object.keys(SCHEMES) as Scheme[]).map((name) => [
    name,
    name === "rot" ? 0xffb347 : name === "gold" || name === "gelb" || name === "orange" ? 0xfff2d8 : 0xffc24d,
  ]),
) as Record<Scheme, number>;

/** Wie hell der Kern leuchtet (0..1): ruhig im Leerlauf, hell beim Arbeiten, stark beim Fehler. */
export function coreGlow(ring: Ring): number {
  switch (ring) {
    case "offline":
    case "sleep":
      return 0.12;
    case "idle":
      return 0.3;
    case "listening":
    case "speaking":
      return 0.55;
    case "thinking":
    case "executing":
      return 0.7;
    case "error":
      return 0.85;
    default:
      return 0.4;
  }
}

/** Gibt es nichts zu bedienen, reicht die Kugel: Rückfragen und Arbeit holen Panels vor. */
export function showFull(view: View): boolean {
  return view === "voll";
}
