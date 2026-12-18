import { describe, expect, it } from "vitest";
import { DEMO_LOOP_MS, DEMO_SCRIPT, demoLevel } from "../src/api/demo";
import { initialState, reducer, ringOf, type HudState, type Ring } from "../src/state";

/** Spielt das Demo-Skript bis zu einem Zeitpunkt ab und sagt, was der Kern zeigt. */
function ringAt(ms: number): Ring {
  let state: HudState = reducer(initialState, { type: "connection", connected: true });
  for (const step of DEMO_SCRIPT.filter((s) => s.at <= ms)) {
    state = reducer(state, { type: "server", event: { event: step.event, data: step.data }, now: step.at });
  }
  // Der Sprachclient meldet sich laufend; im Test genügt ein Herzschlag zum Zeitpunkt.
  state = reducer(state, { type: "server", event: { event: "heartbeat", data: {} }, now: ms });
  return ringOf(state, ms);
}

describe("Demo-Modus", () => {
  it("spielt alle sechs Kernzustände durch", () => {
    const seen = new Set<Ring>();
    for (let ms = 0; ms < DEMO_LOOP_MS; ms += 250) seen.add(ringAt(ms));
    for (const ring of ["idle", "listening", "thinking", "speaking", "executing", "error"] as const) {
      expect(seen.has(ring), ring).toBe(true);
    }
  });

  it("Pegel gibt es nur beim Hören und Sprechen", () => {
    expect(demoLevel(500)).toBeNull();
    expect(demoLevel(5000)).not.toBeNull();
    expect(demoLevel(20000)).not.toBeNull();
    expect(demoLevel(30000)).toBeNull();
  });
});
