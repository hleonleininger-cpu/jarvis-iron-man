// Öffnungs-Sequenz der Kern-Ansicht: Zeitachse, ohne WebGL und testbar. Am PC setzt sich ein Wächter
// aus Obsidian und Platin zusammen, zündet und fliegt nach rechts hinaus; am Mac kommt er von links,
// landet und wird zum Kern. PC und Mac sprechen sich nicht ab, sie halten nur dieselben Zeitmarken ein.

/** senden: am PC. empfangen: am Mac mit verbundenem PC. allein: ohne Gegenstelle (Flug und Landung). */
export type Variant = "senden" | "empfangen" | "allein";
export const VARIANTS: Variant[] = ["senden", "empfangen", "allein"];

/** So lange nach der Geste ist er gelandet und der Kern steht, in jeder Variante. Der Dialog baut darauf. */
export const INTRO_SECONDS = 10;
/** Am Mac: bis dahin darf sich der PC noch als verbunden melden. */
export const DECIDE_AT = 0.8;
/** Die Platten sitzen; bis zur Zündung ist es still. */
export const BUILT_AT = 2.5;
export const IGNITE_AT = 3.5;
/** Am PC ist er rechts hinaus, am Mac kommt er von links ins Bild. */
export const EXIT_AT = 6.8;
export const ARRIVE_AT = 6.9;
export const LAND_AT = 7.8;
/** Die Platten lösen sich in Licht auf. */
export const MELT_AT = 8.35;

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
  senden: [7.5, 8.9],
  empfangen: [MELT_AT + 0.4, 9.7],
  allein: [MELT_AT + 0.4, 9.7],
};
/** Wann die erste Lichtbahn zum Team abgeht; die weiteren folgen versetzt. */
const TEAM_FROM = 8.85;
export const TRAIL_SECONDS = 0.6;
export const trailStart = (i: number) => TEAM_FROM + i * 0.13;

/** Wie viel vom ruhigen Bild schon steht (je 0..1); am Ende der Sequenz alles. */
export function reveal(variant: Variant, t: number) {
  const [from, to] = CORE_FROM[variant];
  const born = (after: number, until: number) => [0, 1, 2].map((i) => ramp(t, trailStart(i) + after, trailStart(i) + until));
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
