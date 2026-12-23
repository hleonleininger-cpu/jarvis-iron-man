import { describe, expect, it } from "vitest";
import { VIEW_MS } from "../src/situation";
import { initialState, reducer, type HudState } from "../src/state";
import { agentScheme, inMeeting, TEAM } from "../src/team";

const after = (events: [string, Record<string, unknown>][], now = 1000): HudState =>
  events.reduce((state, [event, data]) => reducer(state, { type: "server", event: { event, data }, now }), initialState);

describe("Meeting-Ansicht (M14.5)", () => {
  it("merkt sich, wer spricht, und seine Farbe", () => {
    const state = after([["agent", { name: "Astra", farbe: "gold" }]]);
    expect(state.agent).toBe("Astra");
    expect(agentScheme("Astra", state.teamColors.Astra)).toBe("gold");
    expect(agentScheme("Astra", "zebra")).toBe("violett"); // Unbekanntes: Vorbelegung
    expect(after([["agent", { name: "Astra", farbe: "gold" }], ["agent", { name: "", farbe: "" }]]).agent).toBeNull();
  });
  it("bleibt offen, solange jemand spricht, und geht danach zu", () => {
    const open = after([["view", { name: "meeting" }]]);
    expect(inMeeting(open, 1000)).toBe(true);
    expect(inMeeting(open, 1000 + VIEW_MS)).toBe(false);
    const speaking = after([["view", { name: "meeting" }], ["agent", { name: "Qwen", farbe: "blau" }]]);
    expect(inMeeting(speaking, 1000 + 5 * VIEW_MS)).toBe(true);
    expect(inMeeting(after([["agent", { name: "Qwen", farbe: "blau" }]]), 1000)).toBe(false); // nur eine Antwort
  });
  it("hat vier Agenten in vier Farben", () => {
    expect(new Set(TEAM.map((agent) => agent.scheme)).size).toBe(4);
  });
});
