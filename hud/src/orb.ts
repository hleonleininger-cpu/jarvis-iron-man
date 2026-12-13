// Hilfen für die Gehirn-Ansicht (M3.11, M3.12), ohne three.js: rein und testbar.

import type { Ring } from "./state";

export type Scheme = "rot" | "cyan";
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
export const ORB_COLORS: Record<Scheme, Record<Ring, number>> = {
  rot: {
    offline: 0x6b5a60,
    sleep: 0x8a3a52,
    idle: 0xff3b6b,
    listening: 0xff7aa8,
    thinking: 0xff2e4d,
    speaking: 0xff5c8a,
    confirm: 0xffa63c,
    dictation: 0xffa63c,
  },
  cyan: {
    offline: 0x5a6b78,
    sleep: 0x3a6d8a,
    idle: 0x3fd0ff,
    listening: 0x4dffb0,
    thinking: 0x3fd0ff,
    speaking: 0x3fd0ff,
    confirm: 0xffa63c,
    dictation: 0xffa63c,
  },
};

/** Gibt es nichts zu bedienen, reicht die Kugel: Rückfragen und Arbeit holen Panels vor. */
export function showFull(view: View): boolean {
  return view === "voll";
}
