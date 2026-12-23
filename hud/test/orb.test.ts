import { describe, expect, it } from "vitest";
import {
  baseAmplitude,
  coreGlow,
  fibonacciSphere,
  levelStrength,
  ORB_ACCENT,
  ORB_COLORS,
  orbSpin,
  pointRadius,
  showFull,
} from "../src/orb";
import type { Ring } from "../src/state";

const RINGS: Ring[] = ["offline", "sleep", "idle", "listening", "thinking", "speaking", "executing", "error", "confirm", "dictation"];

describe("Partikelkugel", () => {
  it("verteilt Punkte auf der Einheitskugel", () => {
    const points = fibonacciSphere(500);
    expect(points).toHaveLength(1500);
    for (let i = 0; i < 500; i += 1) {
      const length = Math.hypot(points[i * 3]!, points[i * 3 + 1]!, points[i * 3 + 2]!);
      expect(length).toBeCloseTo(1, 5);
    }
    // oben und unten ein Pol, nicht alle Punkte an einer Seite
    expect(points[1]).toBeCloseTo(1);
    expect(points[499 * 3 + 1]).toBeCloseTo(-1);
    expect(fibonacciSphere(1)).toHaveLength(3);
  });

  it("Pegel wird begrenzt und klingt nach einer halben Sekunde ab", () => {
    expect(levelStrength(null, 0)).toBe(0);
    expect(levelStrength(7, 0)).toBe(1);
    expect(levelStrength(99, 0)).toBe(1);
    expect(levelStrength(-3, 0)).toBe(0);
    expect(levelStrength(7, 250)).toBeCloseTo(0.5);
    expect(levelStrength(7, 600)).toBe(0);
  });

  it("denken wallt stärker als ruhen, schlafen fast gar nicht", () => {
    expect(baseAmplitude("thinking")).toBeGreaterThan(baseAmplitude("idle"));
    expect(baseAmplitude("idle")).toBeGreaterThan(baseAmplitude("sleep"));
    expect(orbSpin("thinking")).toBeGreaterThan(orbSpin("sleep"));
  });

  it("der Radius bleibt nahe 1 und hängt von der Stärke ab", () => {
    expect(pointRadius(0.3, 0.5, 0.8, 1, 0)).toBe(1);
    for (const amplitude of [0.05, 0.5]) {
      const radius = pointRadius(0.3, 0.5, 0.8, 1.7, amplitude);
      expect(Math.abs(radius - 1)).toBeLessThanOrEqual(amplitude + 1e-9);
    }
  });

  it("jedes Farbschema hat für jeden Zustand eine Farbe, Rückfragen bleiben orange", () => {
    for (const scheme of ["rot", "cyan"] as const) {
      for (const ring of RINGS) expect(ORB_COLORS[scheme][ring]).toBeGreaterThan(0);
      expect(ORB_COLORS[scheme].confirm).toBe(0xffa63c);
    }
    expect(ORB_COLORS.rot.idle).not.toBe(ORB_COLORS.cyan.idle);
  });

  it("der Kern leuchtet bei Arbeit und Fehler stärker als im Leerlauf", () => {
    expect(coreGlow("executing")).toBeGreaterThan(coreGlow("idle"));
    expect(coreGlow("error")).toBeGreaterThan(coreGlow("thinking"));
    expect(coreGlow("sleep")).toBeLessThan(coreGlow("idle"));
    expect(ORB_COLORS.cyan.executing).not.toBe(ORB_COLORS.cyan.idle);
    expect(ORB_ACCENT.cyan).toBeGreaterThan(0);
  });

  it("nur 'voll' zeigt alles", () => {
    expect(showFull("voll")).toBe(true);
    expect(showFull("gehirn")).toBe(false);
  });
});
