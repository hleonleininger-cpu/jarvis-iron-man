// Öffnungs-Sequenz: Zeitachse, Flugbahn, Kamera und Leistungsregelung (ohne WebGL).
import { Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { attitudeAt, DISTANCE, figureAt, FLOOR, FOV, GATES, PILLARS, positionAt, present, shotAt, shotsOf, viewAt } from "../src/flug";
import { ARRIVE_AT, BUILT_AT, createGovernor, DECIDE_AT, EXIT_AT, IGNITE_AT, INTRO_SECONDS, LAND_AT, MELT_AT, QUALITY, reveal, VARIANTS } from "../src/intro";

const steps = (from: number, to: number, by = 0.02) => Array.from({ length: Math.round((to - from) / by) + 1 }, (_, i) => from + i * by);

describe("Intro: Zeitachse", () => {
  it("landet in jeder Variante exakt nach 10 Sekunden, alles am Platz, Kamera der Kern-Ansicht", () => {
    expect(INTRO_SECONDS).toBe(10);
    for (const variant of VARIANTS) {
      const end = reveal(variant, INTRO_SECONDS);
      expect([end.core, end.orbits, end.stars, ...end.team, ...end.links]).toEqual(Array(9).fill(1));
      const view = viewAt(shotAt(variant, INTRO_SECONDS), INTRO_SECONDS);
      expect(view.at.distanceTo(new Vector3(0, 0, DISTANCE))).toBeCloseTo(0);
      expect(view.look.length()).toBeCloseTo(0);
      expect([view.fov, view.tilt]).toEqual([FOV, 0]);
    }
  });

  it("wächst nur, erst der Kern, dann die Agenten nacheinander", () => {
    for (const variant of VARIANTS) {
      let before = reveal(variant, 0);
      expect([before.core, ...before.team]).toEqual([0, 0, 0, 0]);
      for (const t of steps(0, INTRO_SECONDS, 0.1)) {
        const now = reveal(variant, t);
        expect(now.core).toBeGreaterThanOrEqual(before.core);
        now.team.forEach((value, i) => {
          expect(value).toBeGreaterThanOrEqual(before.team[i]!);
          expect(value).toBeLessThanOrEqual(now.core);
          if (i) expect(value).toBeLessThanOrEqual(now.team[i - 1]!);
        });
        before = now;
      }
    }
  });

  it("die Einstellungen schließen lückenlos an; am Mac fällt die Wahl vor dem ersten Schnitt", () => {
    for (const variant of [...VARIANTS, "offen"] as const) {
      const shots = shotsOf(variant);
      expect(shots[0]!.from).toBe(0);
      expect(shots.at(-1)!.to).toBe(INTRO_SECONDS);
      shots.slice(1).forEach((shot, i) => expect(shot.from).toBe(shots[i]!.to));
      expect(shots[0]!.to).toBeGreaterThan(DECIDE_AT);
    }
  });

  it("er verlässt den PC, bevor er am Mac ankommt; allein folgt die Landung auf den Abgang", () => {
    expect(EXIT_AT).toBeLessThan(ARRIVE_AT);
    expect(ARRIVE_AT).toBeLessThan(LAND_AT);
    expect(reveal("empfangen", MELT_AT).core).toBe(0);
    expect(shotsOf("allein").map((shot) => shot.name)).toEqual(["aufbau", "gesicht", "start", "vorbei", "jagd", "abgang", "landung"]);
  });
});

describe("Intro: Flug", () => {
  it("bei 10,0 s ist alles fertig: nichts fliegt, leuchtet oder löst sich danach noch auf", () => {
    for (const variant of VARIANTS) {
      for (const t of steps(INTRO_SECONDS - 0.05, INTRO_SECONDS + 1, 0.05)) expect(present(shotAt(variant, t).name, t)).toBe(false);
      expect(Math.min(...reveal(variant, INTRO_SECONDS - 0.02).team)).toBeGreaterThan(0.99);
    }
  });

  it("steht vor der Zündung rund eine Sekunde still", () => {
    expect(IGNITE_AT - BUILT_AT).toBeCloseTo(1);
    for (const t of steps(BUILT_AT, IGNITE_AT - 0.3)) {
      const { name } = shotAt("senden", t);
      expect(positionAt(name, t).length()).toBeLessThan(0.01);
      expect(figureAt(name, t)).toMatchObject({ build: 1, thrust: 0, fly: 0 });
    }
  });

  it("fliegt ohne Sprünge, bleibt über dem Boden und zwischen den Säulen", () => {
    for (const shot of shotsOf("allein").filter((s) => s.from >= 3)) {
      let before = positionAt(shot.name, shot.from);
      for (const t of steps(shot.from, Math.min(shot.to, shot.name === "abgang" ? EXIT_AT : shot.to), 0.01)) {
        const now = positionAt(shot.name, t);
        expect(now.distanceTo(before)).toBeLessThan(1);
        expect(now.y).toBeGreaterThan(FLOOR + 0.6);
        if (now.z < PILLARS.z + 1) expect(Math.abs(now.x)).toBeLessThan(PILLARS.x - 0.8);
        before = now;
      }
    }
  });

  it("kommt der Kamera sehr nah, ohne durch sie hindurchzufliegen", () => {
    const shot = shotsOf("senden").find((s) => s.name === "vorbei")!;
    const near = Math.min(...steps(shot.from, shot.to, 0.002).map((t) => positionAt("vorbei", t).distanceTo(viewAt(shot, t).at)));
    expect(near).toBeGreaterThan(0.45);
    expect(near).toBeLessThan(0.9);
  });

  it("rollt durch die Mitte jedes Messrings", () => {
    for (const gate of GATES) {
      const at = steps(4.8, 6.1, 0.001).map((t) => positionAt("jagd", t)).find((point) => point.z <= gate.z)!;
      expect(Math.hypot(at.x - gate.x, at.y - gate.y)).toBeLessThan(gate.radius * 0.2);
    }
  });

  it("geht nach rechts ab, kommt von links und landet aufrecht in der Mitte", () => {
    const edge = (z: number) => ((DISTANCE - z) * 1.6) / DISTANCE;
    const out = positionAt("abgang", EXIT_AT + 0.1);
    expect(out.x).toBeGreaterThan(edge(out.z) + 0.8);
    const entry = positionAt("landung", ARRIVE_AT);
    expect(entry.x).toBeLessThan(-edge(entry.z));
    for (const t of [LAND_AT, 8.5, 9.3]) {
      expect(positionAt("landung", t).length()).toBe(0);
      expect(attitudeAt("landung", t).angleTo(attitudeAt("aufbau", 0))).toBeCloseTo(0);
    }
    expect(figureAt("landung", INTRO_SECONDS)).toMatchObject({ melt: 1, thrust: 0 });
  });
});

describe("Intro: Leistung", () => {
  const run = (dt: number, frames: number, start = 0) => {
    const govern = createGovernor(start);
    let level = start;
    for (let i = 0; i < frames; i++) level = govern(dt);
    return level;
  };

  it("bleibt bei flüssigem Bild, regelt bei Ruckeln stufenweise herunter und hat ein Ende", () => {
    expect(run(1 / 60, 600)).toBe(0);
    expect(run(1 / 25, 40)).toBeGreaterThan(0);
    expect(run(1 / 10, 2000)).toBe(QUALITY.length - 1);
  });

  it("ein einzelner Aussetzer ändert nichts", () => {
    const govern = createGovernor(0);
    for (let i = 0; i < 60; i++) govern(1 / 60);
    expect(govern(0.5)).toBe(0);
    for (let i = 0; i < 60; i++) expect(govern(1 / 60)).toBe(0);
  });
});
