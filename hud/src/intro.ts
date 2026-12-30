// Öffnungs-Sequenz der Kern-Ansicht: Zeitachse, ohne WebGL und testbar. Ein Wächter aus Obsidian und
// Platin setzt sich zusammen, zündet und fliegt. Am PC verschwindet er nach rechts und die Ansicht
// öffnet sich; am Mac läuft derselbe Flug, danach kommt er von links zurück, landet und wird zum Kern.
// Jeder Bildschirm zeigt für sich ein vollständiges Bild: ein Versatz von einigen Sekunden stört nicht.

import { TEAM_SPOTS } from "./kern";

/** senden: am PC, ohne Landung. allein: Mac und Browser. ruhig: bei reduzierter Bewegung, er steht nur. */
export type Variant = "senden" | "allein" | "ruhig";
export const VARIANTS: Variant[] = ["senden", "allein", "ruhig"];

/** So lang ist die Sequenz; so lange spielt auch das Lied voll (begruessung.ANIMATION_SECONDS). */
export const INTRO_SECONDS = 10;
/** Die Platten sitzen; bis zur Zündung ist es still. */
export const BUILT_AT = 2.0;
export const IGNITE_AT = 2.9;
/** Er ist rechts hinaus und kommt (nicht am PC) von links zurück. */
export const EXIT_AT = 6.8;
export const ARRIVE_AT = 6.9;
export const LAND_AT = 7.8;
/** Die Platten lösen sich in Licht auf. */
export const MELT_AT = 8.55;

/** Älter lohnt der Flug nicht mehr: Lied und Begrüßung sind vorbei. */
export const MAX_LATE_SECONDS = 15;
/** So lange nach dem ersten Bild überspringt nichts (Klick beim Fensterwechsel). */
export const SKIP_AFTER_SECONDS = 1.5;
/** Steht das Bild so lange (Fenster verdeckt), endet die Sequenz. */
export const STUCK_SECONDS = 25;

export interface Intro {
  id: number;
  variant: Variant;
  /** performance.now() zum Zeitpunkt der Geste (nicht erst, als dieses HUD davon erfuhr). */
  start: number;
  /** performance.now() beim Tonbeginn des Lieds, sobald bekannt. */
  zero: number | null;
  /** performance.now() beim ersten gezeichneten Bild. */
  staged: number | null;
}

/** Wo das Bild stehen sollte: seit dem Tonbeginn, sonst seit der Geste. */
export const wantedTime = (intro: Pick<Intro, "start" | "zero">, now: number) => (now - (intro.zero ?? intro.start)) / 1000;

const SLOWEST = 0.65;
const FASTEST = 1.3;
/**
 * Uhr des Bildes. Sie beginnt beim ersten gezeichneten Bild bei 0 und nähert sich dem Takt des Lieds
 * durch etwas schnelleres oder langsameres Tempo, nie durch einen Sprung: vom Flug fehlt nichts.
 * Steht das Bild (Fenster verdeckt), steht auch sie.
 */
export function createPlayhead() {
  let t = 0;
  return (dt: number, wanted: number): number => (t += dt * Math.min(FASTEST, Math.max(SLOWEST, 1 + (wanted - t) * 0.5)));
}

/** Bildraten für das lokale Protokoll. */
export interface Stats {
  fps: number;
  /** Schlechteste halbe Sekunde. */
  worst: number;
  level: number;
  /** So lange kam kein Bild (Fenster verdeckt oder Rechner überlastet), in Millisekunden. */
  hidden: number;
}
const GAP = 0.5;
export function createMeter() {
  let [frames, seconds, count, span, worst, hidden] = [0, 0, 0, 0, Infinity, 0];
  return (dt: number, level: number): Stats => {
    if (dt > GAP) hidden += dt * 1000;
    else {
      frames += 1;
      seconds += dt;
      count += 1;
      span += dt;
      if (span >= 0.5) {
        worst = Math.min(worst, count / span);
        count = span = 0;
      }
    }
    const fps = seconds > 0 ? frames / seconds : 0;
    return { fps, worst: Math.min(worst, fps), level, hidden };
  };
}

/** Warum die Sequenz endete oder ausfiel. */
export type Outcome =
  | "gespielt"
  | "uebersprungen"
  | "overlay"
  | "bewegung-reduziert"
  | "kein-webgl"
  | "nicht-gezeichnet"
  | "verdeckt"
  | "fehler"
  | "vorwaermen"
  | "zu-spaet";

/** Eine Zeile im lokalen Protokoll dieses Rechners. Keine Inhalte, geht nie hinaus. */
export interface IntroReport {
  seite: "mac" | "pc" | "browser";
  fassung: Variant;
  grund: Outcome;
  versatz_ms: number;
  dauer_ms: number;
  verdeckt_ms: number;
  fps: number;
  fps_min: number;
  /** 0 ist die beste Qualitätsstufe. */
  stufe: number;
  fehler: string;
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
  senden: [7.4, 8.8],
  allein: [MELT_AT + 0.4, 9.7],
  ruhig: [MELT_AT + 0.4, 9.7],
};
/** Wann die erste Lichtbahn zum Team abgeht; die weiteren folgen versetzt. */
const TEAM_FROM = 8.85;
export const TRAIL_SECONDS = 0.6;
export const trailStart = (i: number) => TEAM_FROM + i * 0.1;

/** Wie viel vom ruhigen Bild schon steht (je 0..1); am Ende der Sequenz alles. */
export function reveal(variant: Variant, t: number) {
  const [from, to] = CORE_FROM[variant];
  const born = (after: number, until: number) => TEAM_SPOTS.map((_, i) => ramp(t, trailStart(i) + after, trailStart(i) + until));
  return {
    core: ramp(t, from, to),
    orbits: ramp(t, from + 0.3, INTRO_SECONDS - 0.05),
    stars: ramp(t, from - 0.3, INTRO_SECONDS - 0.1),
    team: born(0.4, 0.85),
    links: born(0.35, 0.75),
  };
}

/** Feinheit der Flugbilder: Bildpunkte je Punkt, Kantenglättung, Leuchthof. 0 ist die beste. */
export const QUALITY = [
  { ratio: 1.5, samples: 4, bloom: 0.5 },
  { ratio: 1.2, samples: 4, bloom: 0.45 },
  { ratio: 0.9, samples: 0, bloom: 0.35 },
  { ratio: 0.55, samples: 0, bloom: 0.3 },
] as const;

/**
 * Regelt bei zu niedriger Bildrate selbst herunter, nie wieder hinauf (kein Pumpen). Bekommt den
 * Abstand jedes Bildes in Sekunden und sagt, welche Stufe gilt. Einzelne Aussetzer zählen nicht.
 */
export function createGovernor(start: number) {
  let level = start;
  let average = 1 / 60;
  let settle = 0;
  return (dt: number): number => {
    settle += 1;
    average += (Math.min(dt, 0.05) - average) * 0.12;
    if (settle > 20 && average > 1 / 42 && level < QUALITY.length - 1) {
      level += 1;
      settle = 0;
      average = 1 / 60;
    }
    return level;
  };
}
