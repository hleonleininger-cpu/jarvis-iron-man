import { describe, expect, it } from "vitest";
import type { ServerEvent } from "../src/api/sse";
import { initialState, reducer } from "../src/state";

describe("M6.8 Modus", () => {
  it("kommt aus Snapshot und Ereignis; ohne Angabe gilt normal", () => {
    expect(initialState.mode).toBe("normal");
    let state = reducer(initialState, {
      type: "server",
      event: { event: "snapshot", data: { mode: { name: "gym" } } } as ServerEvent,
      now: 1,
    });
    expect(state.mode).toBe("gym");
    state = reducer(state, { type: "server", event: { event: "mode", data: { name: "match" } } as ServerEvent, now: 2 });
    expect(state.mode).toBe("match");
    state = reducer(state, { type: "server", event: { event: "mode", data: { name: "normal" } } as ServerEvent, now: 3 });
    expect(state.mode).toBe("normal");
    state = reducer(state, { type: "server", event: { event: "snapshot", data: {} } as ServerEvent, now: 4 });
    expect(state.mode).toBe("normal");
  });
});

describe("M6.4 Neues Gespräch", () => {
  it("/neu vergisst die Sitzung und meldet es", () => {
    const state = reducer({ ...initialState, sessionId: "abc" }, { type: "new_session" });
    expect(state.sessionId).toBeNull();
    expect(state.messages.at(-1)).toEqual({ role: "info", text: "Neues Gespräch." });
  });
});
