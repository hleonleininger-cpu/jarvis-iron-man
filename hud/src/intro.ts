// Öffnungs-Sequenz der Kern-Ansicht: Zeitachse und Formeln, ohne WebGL und testbar. Am PC baut
// sich ein Hologramm auf und schickt einen Impuls nach rechts, am Mac kommt er von links an. Beide
// sprechen sich nicht ab, sie halten nur dieselben Zeitmarken ein.

/** senden: am PC. empfangen: am Mac mit verbundenem PC. allein: ohne Gegenstelle. */
export type Variant = "senden" | "empfangen" | "allein";
export const VARIANTS: Variant[] = ["senden", "empfangen", "allein"];

/** So lange nach dem Öffnen steht der Kern, in jeder Variante. */
export const INTRO_SECONDS = 6;
/** Am Mac: bis dahin darf sich der PC noch als verbunden melden. */
export const DECIDE_AT = 0.8;
/** Am PC: der Impuls springt ab. */
export const SEND_AT = 3.4;
/** Am Mac: der Impuls kommt von links ins Bild und schlägt in der Mitte ein. */
export const ARRIVE_AT = 3.8;
export const IMPACT_AT = 4.5;

export interface Intro {
  id: number;
  /** offen: am Mac noch nicht entschieden. */
  variant: Variant | "offen";
  /** performance.now() beim Öffnen. */
  start: number;
}

/** 0 vor `from`, 1 ab `to`, dazwischen weich. */
export function ramp(t: number, from: number, to: number): number {
  const p = Math.min(1, Math.max(0, (t - from) / (to - from)));
  return p * p * (3 - 2 * p);
}

/** Kurz hell: 0, dann 1 bei `at`, danach klingt es aus. */
export function pulse(t: number, at: number, rise: number, fall: number): number {
  return t < at ? ramp(t, at - rise, at) : Math.exp((at - t) / fall) * (1 - ramp(t, at + fall * 3, at + fall * 4));
}

const CORE_FROM: Record<Variant, [number, number]> = {
  senden: [3.75, 5.1],
  empfangen: [IMPACT_AT + 0.05, 5.5],
  allein: [3.6, 4.95],
};
/** Wann die erste Lichtbahn zum Team abgeht; die weiteren folgen versetzt. */
const TEAM_FROM: Record<Variant, number> = { senden: 4.45, empfangen: 4.86, allein: 4.3 };
export const TRAIL_SECONDS = 0.6;
export const trailStart = (variant: Variant, i: number) => TEAM_FROM[variant] + i * 0.13;

/** Wie viel vom ruhigen Bild schon steht (je 0..1); bei 6 Sekunden alles. */
export function reveal(variant: Variant, t: number) {
  const [from, to] = CORE_FROM[variant];
  const born = (after: number, until: number) => [0, 1, 2].map((i) => ramp(t, trailStart(variant, i) + after, trailStart(variant, i) + until));
  return {
    core: ramp(t, from, to),
    orbits: ramp(t, from + 0.3, INTRO_SECONDS - 0.1),
    stars: ramp(t, from - 0.6, INTRO_SECONDS - 0.2),
    team: born(0.4, 0.85),
    links: born(0.35, 0.75),
  };
}

/** Kamerafahrt: von weit und schräg heran; vor der Landung steht sie gerade. */
export function cameraAt(t: number) {
  const left = 1 - ramp(t, 0, INTRO_SECONDS - 0.4);
  return { distance: 1 + 0.85 * left, yaw: left && -0.5 * left, pitch: left && 0.22 * left };
}

/** Partikel des Hologramms; am Mac weniger (MacBook Air). */
export const swarmCount = (mac: boolean) => (mac ? 6500 : 11_000);
