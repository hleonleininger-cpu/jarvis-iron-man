import { describe, expect, it } from "vitest";
import type { ServerEvent } from "../src/api/sse";
import { createSounds } from "../src/sound";
import { cameraOn, initialState, reducer, type HudState } from "../src/state";
import { parseTiles } from "../src/tiles";

describe("M4.10 Warnungen auf der System-Kachel", () => {
  it("übernimmt nur Texte und lässt Unbrauchbares weg", () => {
    const tiles = parseTiles({ system: { ok: true, cpu: 5, ram: 40, akku: null, warnungen: ["Laufwerk C:\\ ist fast voll (2 GB frei).", 3, ""] } });
    expect(tiles.system.ok && tiles.system.warnungen).toEqual(["Laufwerk C:\\ ist fast voll (2 GB frei)."]);
    const old = parseTiles({ system: { ok: true, cpu: 5, ram: 40, akku: null } }); // älterer Core
    expect(old.system.ok && old.system.warnungen).toEqual([]);
  });
});

describe("M4.13 Timer und Wecker", () => {
  it("eine Erinnerung merkt sich den Zeitpunkt (für den Ton) und zeigt den Text", () => {
    const state = reducer(initialState, {
      type: "server",
      event: { event: "reminder", data: { id: 1, text: "Nudeln", zeitpunkt: "2026-11-29T22:05" } } as ServerEvent,
      now: 1234,
    });
    expect(state.remindedAt).toBe(1234);
    expect(state.messages.at(-1)?.text).toBe("Erinnerung: Nudeln");
  });

  it("eine Systemwarnung wird nicht als Erinnerung beschriftet (M4.10)", () => {
    const state = reducer(initialState, {
      type: "server",
      event: { event: "reminder", data: { id: 2, text: "Warnung: Akku nur noch bei 9 %, bitte laden.", zeitpunkt: "2026-11-29T23:00" } } as ServerEvent,
      now: 1,
    });
    expect(state.messages.at(-1)?.text).toBe("Warnung: Akku nur noch bei 9 %, bitte laden.");
  });

  it("eine Routine ohne Zeitpunkt (M7) steht ohne Vorsatz da", () => {
    const state = reducer(initialState, {
      type: "server",
      event: { event: "reminder", data: { id: 0, text: "Abendrückblick: 2 offene Aufgaben.", zeitpunkt: "" } } as ServerEvent,
      now: 1,
    });
    expect(state.messages.at(-1)?.text).toBe("Abendrückblick: 2 offene Aufgaben.");
  });

  it("der Alarmton besteht aus mehreren Tönen", () => {
    let started = 0;
    const node = { connect: () => node, start: () => { started += 1; }, stop: () => {}, frequency: { value: 0 }, type: "sine", gain: { setValueAtTime: () => {}, linearRampToValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} } };
    const context = { currentTime: 0, destination: {}, state: "running", resume: async () => {}, createOscillator: () => node, createGain: () => node };
    createSounds(() => context as never).play("alarm", 0.5);
    expect(started).toBe(6);
  });
});

describe("M4.7 Maus und Tastatur", () => {
  it("Rahmen aus Snapshot und Ereignis, der Not-Aus nimmt ihn weg", () => {
    let state = reducer(initialState, {
      type: "server",
      event: { event: "snapshot", data: { input_active: { on: true } } } as ServerEvent,
      now: 1,
    });
    expect(state.inputActive).toBe(true);
    state = reducer(state, { type: "server", event: { event: "stop", data: { count: 1 } } as ServerEvent, now: 2 });
    expect(state.inputActive).toBe(false);
    state = reducer(state, { type: "server", event: { event: "input_active", data: { on: true } } as ServerEvent, now: 3 });
    expect(state.inputActive).toBe(true);
    state = reducer(state, { type: "server", event: { event: "input_active", data: { on: false } } as ServerEvent, now: 4 });
    expect(state.inputActive).toBe(false);
  });
});

describe("Kamera-Anzeige (ADR-041)", () => {
  const send = (state: HudState, event: string, data: Record<string, unknown>, now: number) =>
    reducer(state, { type: "server", event: { event, data } as ServerEvent, now });

  it("zeigt ein Foto und den Handstopp, auch aus dem Snapshot", () => {
    let state = send(initialState, "snapshot", { camera: { on: true } }, 1);
    expect(cameraOn(state, 1)).toBe(true);
    state = send(state, "camera", { on: false }, 2);
    expect(cameraOn(state, 2)).toBe(false);
    state = send(state, "hand_watch", { on: true }, 3);
    expect(cameraOn(state, 3)).toBe(true);
    state = send(state, "hand_watch", { on: false }, 4);
    expect(cameraOn(state, 4)).toBe(false);
  });

  it("bleibt nach einem Absturz des Sprachclients nicht stehen", () => {
    const state = send(initialState, "hand_watch", { on: true }, 1);
    expect(cameraOn(state, 10 * 60_000)).toBe(false);
  });
});

describe("M4.14 Vormachen", () => {
  it("Aufnahme-Anzeige aus Snapshot und Ereignis", () => {
    let state = reducer(initialState, {
      type: "server",
      event: { event: "snapshot", data: { recording: { on: true } } } as ServerEvent,
      now: 1,
    });
    expect(state.recording).toBe(true);
    state = reducer(state, { type: "server", event: { event: "recording", data: { on: false } } as ServerEvent, now: 2 });
    expect(state.recording).toBe(false);
  });
});
