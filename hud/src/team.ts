// Agenten-Team (M14.5): wer dabei ist und in welcher Farbe. Die Farbe kommt mit der Meldung des
// Core ([team.astra] farbe); bis dahin gilt die Vorbelegung wie in agent/rollen.py.

import { isScheme, type Scheme } from "./orb";
import { VIEW_MS } from "./situation";
import type { HudState } from "./state";

export const TEAM: { name: string; scheme: Scheme }[] = [
  { name: "Jarvis", scheme: "rot" },
  { name: "Astra", scheme: "violett" },
  { name: "Neon", scheme: "gruen" },
  { name: "Qwen", scheme: "blau" },
];

/** Steht nur in der Kern-Ansicht und spricht nicht im Meeting (Masters Wunsch, 30.12.). */
const SHOWN_ONLY: typeof TEAM = [{ name: "Athena", scheme: "gold" }];

/** Farbe des Agenten: die gemeldete, sonst die Vorbelegung. */
export function agentScheme(name: string, reported: string | undefined): Scheme {
  return isScheme(reported) ? reported : ([...TEAM, ...SHOWN_ONLY].find((agent) => agent.name === name)?.scheme ?? "rot");
}

/** Die Meeting-Ansicht bleibt, solange jemand aus dem Team spricht. */
export function inMeeting(state: HudState, now: number): boolean {
  return state.view?.name === "meeting" && (state.agent !== null || now - state.view.at < VIEW_MS);
}
