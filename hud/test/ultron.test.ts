import { beforeEach, describe, expect, it } from "vitest";
import { brainMotion, brainWeb } from "../src/brain";
import { headPoints } from "../src/head";
import { accentFor, orbStateOf } from "../src/orb";
import { DEFAULT_SETTINGS, loadSettings } from "../src/settings";

describe("Kugel wie Ultron: Zustände", () => {
  const nie = Number.POSITIVE_INFINITY;
  it("übersetzt den JARVIS-Zustand in den Zustand der Kugel", () => {
    expect(orbStateOf("idle", nie, nie)).toBe("idle");
    expect(orbStateOf("listening", nie, nie)).toBe("listen");
    expect(orbStateOf("dictation", nie, nie)).toBe("listen");
    expect(orbStateOf("thinking", nie, nie)).toBe("normal");
    expect(orbStateOf("executing", nie, nie)).toBe("tool");
    expect(orbStateOf("speaking", nie, nie)).toBe("speak");
    expect(orbStateOf("confirm", nie, nie)).toBe("easy");
    expect(orbStateOf("error", nie, nie)).toBe("error");
    expect(orbStateOf("sleep", nie, nie)).toBe("idle");
    expect(orbStateOf("offline", nie, nie)).toBe("idle");
  });
  it("blitzt beim Aufwachen und nach der Antwort kurz auf, Fehler gehen vor", () => {
    expect(orbStateOf("listening", 100, nie)).toBe("wake");
    expect(orbStateOf("listening", 900, nie)).toBe("listen");
    expect(orbStateOf("idle", nie, 500)).toBe("success");
    expect(orbStateOf("idle", nie, 2500)).toBe("idle");
    expect(orbStateOf("error", 100, 100)).toBe("error");
  });
  it("behält die Farben von JARVIS, Regenbogen wandert", () => {
    expect(accentFor("rot", "idle", 0)).toBe("#ff2a1f");
    expect(accentFor("gruen", "idle", 0)).toBe("#2ee66b");
    expect(accentFor("cyan", "confirm", 0)).toBe("#ffa63c");
    expect(accentFor("regenbogen", "idle", 0)).not.toBe(accentFor("regenbogen", "idle", 5));
    expect(accentFor("regenbogen", "confirm", 0)).toBe(accentFor("regenbogen", "confirm", 5));
  });
});

describe("Gehirn nach Masters Vorlage", () => {
  const web = brainWeb();
  const parts = Array.from({ length: web.length / 8 }, (_, i) => web.subarray(i * 8, i * 8 + 8));
  const fibres = parts.filter((p) => p[7] === 0);
  it("ist eine dichte Kugel aus kurzen Fäden, jedes Mal gleich", () => {
    expect(fibres.length).toBeGreaterThan(8000);
    expect(Math.max(...fibres.map((p) => Math.hypot(p[0]!, p[1]!, p[2]!)))).toBeLessThan(1.25);
    expect(Math.max(...fibres.map((p) => Math.hypot(p[3]! - p[0]!, p[4]! - p[1]!, p[5]! - p[2]!)))).toBeLessThan(0.3);
    const again = brainWeb(); // toEqual braucht hier unter Last mehrere Sekunden
    expect(again.length).toBe(web.length);
    expect(again.every((value, i) => value === web[i])).toBe(true);
    expect(parts.length - fibres.length).toBe(2); // die zwei Strahlen beim Denken
  });
  it("steht fast still und bewegt sich nur beim Sprechen", () => {
    for (const state of ["idle", "listen", "normal", "tool", "wake", "success", "easy"] as const) {
      expect(brainMotion(state).spin).toBeLessThan(0.05);
      expect(brainMotion(state).pulse).toBe(0);
    }
    expect(brainMotion("speak").spin).toBeGreaterThan(0.1);
    expect(brainMotion("speak").pulse).toBeGreaterThan(0);
  });
});

describe("Gesicht aus Lichtpunkten", () => {
  const points = headPoints();
  const rows = Array.from({ length: points.length / 3 }, (_, i) => ({ x: points[i * 3]!, y: points[i * 3 + 1]!, z: points[i * 3 + 2]! }));
  const breite = (von: number, bis: number) => Math.max(...rows.filter((p) => p.y >= von && p.y < bis).map((p) => Math.abs(p.x)));
  it("hat Kopf, schmaleren Hals und breite Schultern", () => {
    expect(rows.length).toBeGreaterThan(4000);
    expect(breite(0.2, 0.6)).toBeGreaterThan(breite(-0.55, -0.4)); // Kopf breiter als Hals
    expect(breite(-1.5, -1.0)).toBeGreaterThan(2 * breite(0.2, 0.6)); // Schultern breiter als Kopf
    expect(Math.max(...rows.map((p) => p.y))).toBeGreaterThan(1);
  });
  it("ist links und rechts gleich", () => {
    const mittel = rows.reduce((summe, p) => summe + p.x, 0) / rows.length;
    expect(Math.abs(mittel)).toBeLessThan(0.01);
  });
});

describe("Aussehen wählen", () => {
  beforeEach(() => localStorage.clear());
  it("Kugel ist Standard, Gesicht wird gemerkt, Unsinn zählt nicht", () => {
    expect(DEFAULT_SETTINGS.look).toBe("kugel");
    expect(DEFAULT_SETTINGS.scheme).toBe("rot");
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ look: "gesicht" }));
    expect(loadSettings().look).toBe("gesicht");
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ look: "wuerfel" }));
    expect(loadSettings().look).toBe("kugel");
  });
});
