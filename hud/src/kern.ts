// Kern-Ansicht: JARVIS als leuchtender Kern, das Team als Punktwolken darum. Hier steht alles,
// was ohne WebGL testbar ist: Plätze, Punkte und wer gerade leuchtet.

import { ringOf, type HudState } from "./state";

/** Platz im Bild, je -1..1 (links/unten bis rechts/oben). */
export interface Spot {
  name: string;
  x: number;
  y: number;
}

export const CORE_SPOT = { x: 0, y: 0.12 };

/** Feste Plätze: so stehen die Namen ruhig, gedreht wird nur in den Wolken und Umlaufbahnen. */
export const TEAM_SPOTS: Spot[] = [
  { name: "Astra", x: -0.6, y: 0.42 },
  { name: "Neon", x: 0.62, y: 0.36 },
  { name: "Qwen", x: 0.56, y: -0.24 },
  { name: "Athena", x: -0.56, y: -0.24 }, // vorerst nur im Bild, im Core gibt es sie nicht
];

/** Halbmesser einer Wolke und des Kerns, in halben Bildhöhen. */
export const CLOUD_RADIUS = 0.17;
export const CORE_RADIUS = 0.2;

function random(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Punktwolke in der Einheitskugel, zur Mitte hin dichter (je Punkt x, y, z). */
export function cloudPoints(seed: number, count: number): Float32Array {
  const rnd = random(seed);
  const points = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const height = rnd() * 2 - 1;
    const turn = rnd() * Math.PI * 2;
    const radius = Math.pow(rnd(), 0.75);
    const flat = Math.sqrt(1 - height * height) * radius;
    points.set([flat * Math.cos(turn), height * radius, flat * Math.sin(turn)], i * 3);
  }
  return points;
}

export interface Lit {
  jarvis: boolean;
  /** Wer aus dem Team gerade dran ist, sonst null. */
  agent: string | null;
}

/** Nur echte Meldungen: wer laut Core spricht, und ob JARVIS gerade zuhört, denkt, handelt oder spricht. */
export function litOf(state: HudState, now: number): Lit {
  const ring = ringOf(state, now);
  if (ring === "offline") return { jarvis: false, agent: null };
  const agent = TEAM_SPOTS.find((spot) => spot.name === state.agent)?.name ?? null;
  const busy = ring === "listening" || ring === "dictation" || ring === "thinking" || ring === "executing" || ring === "speaking";
  return { jarvis: agent === null && (busy || state.agent !== null), agent };
}
