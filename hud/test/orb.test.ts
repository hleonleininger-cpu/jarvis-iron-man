import { describe, expect, it } from "vitest";
import { levelStrength, ORB_COLORS, showFull } from "../src/orb";
import type { Ring } from "../src/state";

const RINGS: Ring[] = ["offline", "sleep", "idle", "listening", "thinking", "speaking", "executing", "error", "confirm", "dictation"];

describe("Kugel: Farben und Pegel", () => {
  it("Pegel wird begrenzt und klingt nach einer halben Sekunde ab", () => {
    expect(levelStrength(null, 0)).toBe(0);
    expect(levelStrength(7, 0)).toBe(1);
    expect(levelStrength(99, 0)).toBe(1);
    expect(levelStrength(-3, 0)).toBe(0);
    expect(levelStrength(7, 250)).toBeCloseTo(0.5);
    expect(levelStrength(7, 600)).toBe(0);
  });

  it("jedes Farbschema hat für jeden Zustand eine Farbe, Rückfragen bleiben orange", () => {
    for (const scheme of ["rot", "cyan"] as const) {
      for (const ring of RINGS) expect(ORB_COLORS[scheme][ring]).toBeGreaterThan(0);
      expect(ORB_COLORS[scheme].confirm).toBe(0xffa63c);
      expect(ORB_COLORS[scheme].executing).not.toBe(ORB_COLORS[scheme].idle);
    }
    expect(ORB_COLORS.rot.idle).not.toBe(ORB_COLORS.cyan.idle);
  });

  it("nur 'voll' zeigt alles", () => {
    expect(showFull("voll")).toBe(true);
    expect(showFull("gehirn")).toBe(false);
  });
});
