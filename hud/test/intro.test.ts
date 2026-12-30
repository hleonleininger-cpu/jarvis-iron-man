// Öffnungs-Sequenz: Zeitachse, Flugbahn, Kamera und Leistungsregelung (ohne WebGL).
import { TEAM_SPOTS } from "../src/kern";
import { Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { attitudeAt, DISTANCE, figureAt, FLOOR, FOV, GATES, PILLARS, positionAt, present, shotAt, shotsOf, viewAt } from "../src/flug";
import { ARRIVE_AT, BUILT_AT, createGovernor, createMeter, createPlayhead, EXIT_AT, IGNITE_AT, INTRO_SECONDS, LAND_AT, MELT_AT, QUALITY, reveal, VARIANTS, wantedTime } from "../src/intro";

const steps = (from: number, to: number, by = 0.02) => Array.from({ length: Math.round((to - from) / by) + 1 }, (_, i) => from + i * by);

describe("Intro: Zeitachse", () => {
  it("landet in jeder Variante exakt nach 10 Sekunden, alles am Platz, Kamera der Kern-Ansicht", () => {
    expect(INTRO_SECONDS).toBe(10);
    for (const variant of VARIANTS) {
      const end = reveal(variant, INTRO_SECONDS);
      expect([end.core, end.orbits, end.stars, ...end.team, ...end.links]).toEqual(Array(3 + 2 * TEAM_SPOTS.length).fill(1));
      const view = viewAt(shotAt(variant, INTRO_SECONDS), INTRO_SECONDS);
      expect(view.at.distanceTo(new Vector3(0, 0, DISTANCE))).toBeCloseTo(0);
      expect(view.look.length()).toBeCloseTo(0);
      expect([view.fov, view.tilt]).toEqual([FOV, 0]);
    }
  });

  it("wächst nur, erst der Kern, dann die Agenten nacheinander", () => {
    for (const variant of VARIANTS) {
      let before = reveal(variant, 0);
      expect([before.core, ...before.team]).toEqual(Array(1 + TEAM_SPOTS.length).fill(0));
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

  it("die Einstellungen schließen lückenlos an", () => {
    for (const variant of VARIANTS) {
      const shots = shotsOf(variant);
      expect(shots[0]!.from).toBe(0);
      expect(shots.at(-1)!.to).toBe(INTRO_SECONDS);
      shots.slice(1).forEach((shot, i) => expect(shot.from).toBe(shots[i]!.to));
    }
  });

  it("er verlässt den PC, bevor er am Mac ankommt; allein folgt die Landung auf den Abgang", () => {
    expect(EXIT_AT).toBeLessThan(ARRIVE_AT);
    expect(ARRIVE_AT).toBeLessThan(LAND_AT);
    expect(reveal("allein", MELT_AT).core).toBe(0);
    expect(shotsOf("allein").map((shot) => shot.name)).toEqual(["aufbau", "gesicht", "start", "vorbei", "jagd", "abgang", "landung"]);
  });
});

describe("Intro: Takt", () => {
  /** Spielt mit 60 Bildern: `tone(real)` sagt, wann das Lied klang (Sekunden seit der Geste) oder null. */
  const play = (firstFrame: number, tone: (real: number) => number | null, frozen: [number, number] = [0, 0]) => {
    const playhead = createPlayhead();
    let [t, real] = [0, firstFrame];
    const seen: number[] = [];
    while (t < INTRO_SECONDS && real < 40) {
      const dt = 1 / 60;
      real += dt;
      if (real > frozen[0] && real < frozen[1]) continue; // verdeckt: kein Bild, also auch kein dt
      const heard = tone(real);
      const before = t;
      t = playhead(dt, wantedTime({ start: 0, zero: heard === null ? null : heard * 1000 }, real * 1000));
      expect(t).toBeGreaterThan(before); // nie zurück
      expect(t - before).toBeLessThan(dt * 1.31); // nie ein Sprung
      seen.push(t);
    }
    return { end: real, first: seen[0]! };
  };

  it("landet 10 s nach dem Tonbeginn, auch wenn der Ton 1 bis 3 s nach der Geste kommt", () => {
    for (const tone of [0, 1, 2, 3]) {
      const { end } = play(0.1, (real) => (real >= tone + 0.4 ? tone : null)); // die Meldung kommt später
      expect(Math.abs(end - (tone + INTRO_SECONDS))).toBeLessThan(0.35);
    }
  });

  it("ohne Lied läuft sie trotzdem, 10 s ab der Geste", () => {
    expect(play(0.1, () => null).end).toBeCloseTo(10, 0);
  });

  it("ein später Start (Kaltstart, langsame Grafik) beginnt vorn und zeigt den ganzen Flug", () => {
    for (const late of [1.6, 3, 5]) {
      const { end, first } = play(late, () => 1.5);
      expect(first).toBeLessThan(0.05);
      expect(end - late).toBeGreaterThan(INTRO_SECONDS / 1.31);
      expect(end).toBeLessThan(late + INTRO_SECONDS);
    }
  });

  it("solange das Fenster verdeckt ist, läuft nichts unsichtbar weiter", () => {
    const { end } = play(0.1, () => 0, [3, 6]);
    expect(end).toBeGreaterThan(11);
  });

  it("misst mittlere und schlechteste Bildrate und verdeckte Zeit", () => {
    const meter = createMeter();
    for (let i = 0; i < 120; i++) meter(1 / 60, 0);
    for (let i = 0; i < 20; i++) meter(1 / 20, 1);
    const { fps, worst, level, hidden } = meter(3, 1);
    expect(fps).toBeGreaterThan(40);
    expect(fps).toBeLessThan(60);
    expect(worst).toBeCloseTo(20, 0);
    expect([level, hidden]).toEqual([1, 3000]);
  });
});

describe("Intro: Sichtbarkeit", () => {
  it("die Figur ist auf beiden Bildschirmen vom ersten Bild an da, am Mac länger", () => {
    const seconds = (variant: "senden" | "allein") => steps(0, INTRO_SECONDS, 0.05).filter((t) => present(shotAt(variant, t).name, t)).length * 0.05;
    expect(present("aufbau", 0)).toBe(true);
    expect(seconds("senden")).toBeGreaterThan(6.5);
    expect(seconds("allein")).toBeGreaterThan(9);
  });

  it("der Vorbeiflug dauert über eine Sekunde und zeigt ihn groß genug", () => {
    const shot = shotsOf("senden").find((s) => s.name === "vorbei")!;
    expect(shot.to - shot.from).toBeGreaterThan(1.2);
    for (const t of steps(shot.from, 4.6)) {
      const view = viewAt(shot, t);
      const high = (1.5 / positionAt("vorbei", t).distanceTo(view.at)) / (2 * Math.tan((view.fov * Math.PI) / 360));
      expect(high).toBeGreaterThan(0.2); // Anteil der Bildhöhe
    }
  });

  it("bei reduzierter Bewegung steht er still im Bild und wird zum Kern", () => {
    for (const t of steps(0, 9.4, 0.2)) {
      const shot = shotAt("ruhig", t);
      expect(present(shot.name, t)).toBe(true);
      expect(positionAt(shot.name, t).length()).toBe(0);
      expect(viewAt(shot, t).at.distanceTo(new Vector3(0, 0, DISTANCE))).toBe(0);
    }
  });
});

describe("Intro: Flug", () => {
  it("bei 10,0 s ist alles fertig: nichts fliegt, leuchtet oder löst sich danach noch auf", () => {
    for (const variant of VARIANTS) {
      for (const t of steps(INTRO_SECONDS - 0.05, INTRO_SECONDS + 1, 0.05)) expect(present(shotAt(variant, t).name, t)).toBe(false);
      expect(Math.min(...reveal(variant, INTRO_SECONDS - 0.02).team)).toBeGreaterThan(0.99);
    }
  });

  it("steht vor der Zündung fast eine Sekunde still", () => {
    expect(IGNITE_AT - BUILT_AT).toBeCloseTo(0.9);
    for (const t of steps(BUILT_AT, IGNITE_AT - 0.3)) {
      const { name } = shotAt("senden", t);
      expect(positionAt(name, t).length()).toBeLessThan(0.01);
      expect(figureAt(name, t)).toMatchObject({ build: 1, thrust: 0, fly: 0 });
    }
  });

  it("fliegt ohne Sprünge, bleibt über dem Boden und zwischen den Säulen", () => {
    for (const shot of shotsOf("allein").filter((s) => s.from >= 3.4)) {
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
