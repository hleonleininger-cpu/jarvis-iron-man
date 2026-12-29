// Hilfen für die Gehirn-Ansicht (M3.11, M3.12, M17.11), ohne WebGL: rein und testbar.

import type { Ring } from "./state";

/** Alle Farbschemata. Die Schlüssel schickt der Core beim Sprachbefehl (befehle.COLORS). */
export const SCHEMES = {
  cyan: { label: "Cyan/Gold", main: 0x2fb8ff },
  rot: { label: "Rot (Ultron)", main: 0xff2a1f },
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
export type View = "gehirn" | "voll" | "kern";

/** "nur die Kugel" oder alles. */
export function showFull(view: View): boolean {
  return view === "voll";
}

const DECAY_MS = 500; // wie beim Balkenkranz: ohne neue Pegelmeldung fällt der Ausschlag in 0,5 s

/** Stärke 0..1 aus dem Pegel (0..7) des Sprachclients und dem Alter der Meldung. */
export function levelStrength(level: number | null, ageMs: number): number {
  if (level === null) return 0;
  return (Math.max(0, Math.min(7, level)) / 7) * Math.max(0, 1 - ageMs / DECAY_MS);
}

/** Farbe je Farbschema und Zustand (0xRRGGBB). */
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
    offline: 0x6b5a58,
    sleep: 0x8a2a24,
    idle: 0xff2a1f,
    listening: 0xff6a52,
    thinking: 0xff2a1f,
    speaking: 0xff4436,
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

export type OrbState = "idle" | "wake" | "listen" | "easy" | "normal" | "tool" | "speak" | "success" | "error";

export const WAKE_MS = 700; // kurzes Aufblitzen nach dem Weckwort
export const DONE_MS = 1800; // und nach einer fertigen Antwort

/** Welchen Zustand die Kugel zeigt. `sinceWake`/`sinceDone`: Millisekunden seit dem Ereignis, sonst Infinity. */
export function orbStateOf(ring: Ring, sinceWake: number, sinceDone: number): OrbState {
  if (ring === "error") return "error";
  if (sinceWake < WAKE_MS) return "wake";
  if (ring === "thinking") return "normal";
  if (ring === "executing") return "tool";
  if (ring === "speaking") return "speak";
  if (ring === "confirm") return "easy";
  if (sinceDone < DONE_MS) return "success";
  return ring === "listening" || ring === "dictation" ? "listen" : "idle";
}

const KEEPS_COLOR: ReadonlySet<Ring> = new Set(["error", "confirm", "dictation", "offline"]);

/** Akzentfarbe (#rrggbb) für Kugel und Gesicht. Regenbogen wandert in gut 20 s einmal durch alle Farben. */
export function accentFor(scheme: Scheme, ring: Ring, seconds: number): string {
  let color: number = ORB_COLORS[scheme][ring];
  if (scheme === "regenbogen" && !KEEPS_COLOR.has(ring)) {
    const hue = (seconds * 0.045) % 1;
    const channel = (n: number) => {
      const k = (n + hue * 12) % 12;
      return Math.round(255 * (0.62 - 0.361 * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
    };
    color = (channel(0) << 16) | (channel(8) << 8) | channel(4);
  }
  return `#${color.toString(16).padStart(6, "0")}`;
}
