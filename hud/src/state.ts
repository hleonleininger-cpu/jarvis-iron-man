// Zustand des HUD als reine Funktion (Reducer): Ereignisse vom Core rein, Anzeige raus.
// Alles hier ist ohne Browser testbar.

import type { Peer, ServerEvent } from "./api/transport";

export const MAX_ACTIVITIES = 30;
export const MAX_MESSAGES = 200;
/** Ohne Meldung des Sprachclients so lange gilt sein Zustand als unbekannt (Absturz). */
export const VOICE_STALE_MS = 12_000;

export interface Activity {
  call: number;
  tool: string;
  risk: string;
  status: string; // "läuft" oder das Ergebnis wie im Audit: ok, error, blocked, denied, ...
  ms: number | null;
}

export interface ConfirmItem {
  id: string;
  tool: string;
  preview: string;
  question: string;
  risk: string;
}

export interface Message {
  role: "me" | "jarvis" | "info" | "error";
  text: string;
}

export interface HudState {
  connected: boolean;
  problem: string | null;
  /** Wessen Core das ist (ADR-055). */
  peer: Peer;
  voiceState: string | null;
  mic: boolean | null;
  voiceSeenAt: number | null;
  /** Letzter Pegel vom Sprachclient (M3.4): nur eine Stufe 0..7, nie Ton. */
  level: { value: number; source: "mic" | "speaker"; at: number } | null;
  /** Jarvis bedient gerade Maus und Tastatur (M4.7): Rahmen um das HUD. */
  inputActive: boolean;
  /** Vormachen-Aufnahme läuft (M4.14). */
  recording: boolean;
  /** Foto oder Scan läuft; `handWatch`: Kamera an für den Handstopp (ADR-041). */
  camera: boolean;
  handWatch: boolean;
  /** Hardware-Profil des Core (S/M/L), z. B. für die 3D-Ansicht (M3.10). */
  profile: string | null;
  /** Wie sich der Assistent nennt (M17.13). */
  assistant: string;
  mode: string;
  /** Ansicht per Sprache ("analysiere meinen Computer"): welche Kachel vorn steht, seit wann. */
  view: { name: string; at: number } | null;
  /** Wer aus dem Team gerade spricht (M14.5), null = JARVIS wie immer. */
  agent: string | null;
  /** Gemeldete Farben je Agent. */
  teamColors: Record<string, string>;
  thinking: boolean;
  activities: Activity[];
  confirms: ConfirmItem[];
  messages: Message[];
  sessionId: string | null;
  /** Welches Modell zuletzt geantwortet hat (ADR-035: Cloud oder lokal). */
  model: string | null;
  chatting: boolean;
  stoppedAt: number | null;
  stopFailed: boolean;
  /** Zeitpunkt der letzten Erinnerung (Timer, Wecker; M4.13), damit das HUD einen Ton spielt. */
  remindedAt: number | null;
  /** Zeitpunkt des letzten Fehlers (Werkzeug-Fehler, Chat-Fehler): der Kern zeigt kurz FEHLER. */
  errorAt: number | null;
}

export const initialState: HudState = {
  connected: false,
  problem: null,
  peer: "lokal",
  voiceState: null,
  mic: null,
  voiceSeenAt: null,
  level: null,
  inputActive: false,
  recording: false,
  camera: false,
  handWatch: false,
  profile: null,
  assistant: "Jarvis",
  mode: "normal",
  view: null,
  agent: null,
  teamColors: {},
  thinking: false,
  activities: [],
  confirms: [],
  messages: [],
  sessionId: null,
  model: null,
  chatting: false,
  stoppedAt: null,
  stopFailed: false,
  remindedAt: null,
  errorAt: null,
};

/** So lange zeigt der Kern nach einem Fehler seinen eigenen Zustand. */
export const ERROR_SHOWN_MS = 5000;

export type Action =
  | { type: "connection"; connected: boolean; problem?: string | undefined; peer?: Peer | undefined }
  | { type: "server"; event: ServerEvent; now: number }
  | { type: "chat_start"; message: string }
  | { type: "chat"; event: ServerEvent; now?: number }
  | { type: "chat_end" }
  | { type: "confirm_answered"; id: string }
  | { type: "confirm_failed"; id: string }
  | { type: "notice"; text: string }
  | { type: "new_session" }
  | { type: "stop_result"; ok: boolean; now: number };

const str = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);
const num = (value: unknown): number | null => (typeof value === "number" ? value : null);

function addMessage(messages: Message[], message: Message): Message[] {
  return [...messages, message].slice(-MAX_MESSAGES);
}

function confirmOf(data: Record<string, unknown>): ConfirmItem {
  return {
    id: str(data.id),
    tool: str(data.tool),
    preview: str(data.preview),
    question: str(data.question),
    risk: str(data.risk),
  };
}

function withConfirm(confirms: ConfirmItem[], item: ConfirmItem): ConfirmItem[] {
  if (!item.id || confirms.some((c) => c.id === item.id)) return confirms;
  return [...confirms, item];
}

function applyServer(state: HudState, { event, data }: ServerEvent, now: number): HudState {
  switch (event) {
    case "snapshot": {
      // Kommt bei jedem (Neu-)Verbinden und ersetzt den alten Stand: nach einem Abriss oder
      // Neustart des Core gelten alte Rückfragen, Werkzeuge und Denk-Zustände nicht mehr. Offene
      // Rückfragen schickt der Core direkt danach erneut; Werkzeug-Nummern beginnen neu.
      const voice = data.state as Record<string, unknown> | undefined;
      const mic = data.mic as Record<string, unknown> | undefined;
      const thinking = data.thinking as Record<string, unknown> | undefined;
      const input = data.input_active as Record<string, unknown> | undefined;
      const recording = data.recording as Record<string, unknown> | undefined;
      const camera = data.camera as Record<string, unknown> | undefined;
      const hand = data.hand_watch as Record<string, unknown> | undefined;
      const profile = data.profile as Record<string, unknown> | undefined;
      const mode = data.mode as Record<string, unknown> | undefined;
      const assistant = data.assistant as Record<string, unknown> | undefined;
      const model = data.model as Record<string, unknown> | undefined;
      return {
        ...state,
        model: model ? str(model.name) || null : state.model,
        voiceState: voice ? str(voice.state) || null : null,
        mic: mic && typeof mic.on === "boolean" ? mic.on : null,
        // Ein Snapshot sagt nichts darüber, ob der Sprachclient noch lebt: erst seine nächste
        // Meldung zählt.
        thinking: thinking?.active === true,
        inputActive: input?.on === true,
        recording: recording?.on === true,
        camera: camera?.on === true,
        handWatch: hand?.on === true,
        profile: profile ? str(profile.name) || null : state.profile,
        assistant: (assistant && str(assistant.name)) || "Jarvis",
        mode: mode ? str(mode.name) || "normal" : "normal",
        level: null,
        view: null,
        agent: null,
        confirms: [],
        activities: [],
      };
    }
    case "state":
      return { ...state, voiceState: str(data.state) || null, voiceSeenAt: now };
    case "mic":
      return { ...state, mic: data.on === true, voiceSeenAt: now };
    case "heartbeat":
      return { ...state, voiceSeenAt: now };
    case "level": {
      const value = num(data.level);
      if (value === null) return { ...state, voiceSeenAt: now };
      const source = data.source === "speaker" ? "speaker" : "mic";
      return { ...state, voiceSeenAt: now, level: { value: Math.max(0, Math.min(7, value)), source, at: now } };
    }
    case "input_active":
      return { ...state, inputActive: data.on === true };
    case "recording":
      return { ...state, recording: data.on === true };
    case "camera":
      return { ...state, camera: data.on === true };
    case "hand_watch":
      return { ...state, handWatch: data.on === true, voiceSeenAt: now };
    case "profile":
      return { ...state, profile: str(data.name) || null };
    case "assistant":
      return { ...state, assistant: str(data.name) || "Jarvis" };
    case "mode":
      return { ...state, mode: str(data.name) || "normal" };
    case "view": {
      const name = str(data.name);
      if (name.startsWith("farbe-")) return state; // Farbwunsch: das übernimmt App.tsx
      return { ...state, view: name && name !== "ruhe" ? { name, at: now } : null };
    }
    case "agent": {
      const name = str(data.name);
      if (!name) return { ...state, agent: null };
      return { ...state, agent: name, teamColors: { ...state.teamColors, [name]: str(data.farbe) } };
    }
    case "thinking":
      return { ...state, thinking: data.active === true };
    case "tool_start": {
      const activity: Activity = {
        call: num(data.call) ?? 0,
        tool: str(data.tool, "?"),
        risk: str(data.risk),
        status: "läuft",
        ms: null,
      };
      return { ...state, activities: [activity, ...state.activities].slice(0, MAX_ACTIVITIES) };
    }
    case "tool_end": {
      const call = num(data.call);
      const done = { status: str(data.status, "?"), ms: num(data.ms) };
      const failed = done.status === "error" || done.status === "timeout";
      const known = state.activities.some((a) => a.call === call);
      const activities = known
        ? state.activities.map((a) => (a.call === call ? { ...a, ...done } : a))
        : [{ call: call ?? 0, tool: str(data.tool, "?"), risk: str(data.risk), ...done }, ...state.activities];
      return { ...state, activities: activities.slice(0, MAX_ACTIVITIES), errorAt: failed ? now : state.errorAt };
    }
    case "model":
      return { ...state, model: str(data.name) || null };
    case "stop":
      return { ...state, stoppedAt: now, thinking: false, inputActive: false };
    case "confirm":
      return { ...state, confirms: withConfirm(state.confirms, confirmOf(data)) };
    case "confirm_done":
      return { ...state, confirms: state.confirms.filter((c) => c.id !== str(data.id)) };
    case "reminder": {
      // Systemwarnungen (M4.10) kommen auf demselben Weg und bringen "Warnung:" schon mit.
      const text = str(data.text);
      // Routinen (M7) haben keinen Zeitpunkt und stehen ebenfalls ohne Vorsatz da.
      const plain = text.startsWith("Warnung:") || str(data.zeitpunkt) === "";
      const shown = plain ? text : `Erinnerung: ${text}`;
      return { ...state, remindedAt: now, messages: addMessage(state.messages, { role: "info", text: shown }) };
    }
    default:
      return state; // unbekannte Ereignisse (neuere Core-Version) einfach übergehen
  }
}

function applyChat(state: HudState, { event, data }: ServerEvent, now: number | undefined): HudState {
  switch (event) {
    case "delta": {
      const text = str(data.text);
      const last = state.messages.at(-1);
      if (last?.role === "jarvis") {
        const messages = [...state.messages.slice(0, -1), { ...last, text: last.text + text }];
        return { ...state, messages };
      }
      return { ...state, messages: addMessage(state.messages, { role: "jarvis", text }) };
    }
    case "notice":
      return { ...state, messages: addMessage(state.messages, { role: "info", text: str(data.message) }) };
    case "progress":
      return {
        ...state,
        messages: addMessage(state.messages, { role: "info", text: `${str(data.kind)}: ${str(data.text)}` }),
      };
    case "error":
      return {
        ...state,
        messages: addMessage(state.messages, { role: "error", text: str(data.message) }),
        errorAt: now ?? state.errorAt,
      };
    case "confirm":
      return { ...state, confirms: withConfirm(state.confirms, confirmOf(data)) };
    case "done": {
      const id = str(data.session_id) || null;
      const forgotten = state.sessionId !== null && data.neu === true;
      const messages = forgotten
        ? addMessage(state.messages, {
            role: "info",
            text: "Ich kannte das bisherige Gespräch nicht mehr (z. B. nach einem Neustart).",
          })
        : state.messages;
      return { ...state, sessionId: id, messages, model: str(data.model) || state.model };
    }
    default:
      return state; // "tool" zeigt die Aktivitätsliste schon über den Status-Strom
  }
}

export function reducer(state: HudState, action: Action): HudState {
  switch (action.type) {
    case "connection":
    {
      const peer = action.peer ?? "lokal";
      const problem = action.problem ?? null;
      // Ist ein PC eingetragen, steht "getrennt" immer vorne: nie mit ihm verwechseln.
      const lead = peer === "pc" ? "Getrennt vom PC." : peer === "reise" ? "Getrennt, Reisemodus." : null;
      const shown = lead ? `${lead}${problem ? ` ${problem}` : ""}` : problem;
      return { ...state, peer, connected: action.connected, problem: action.connected ? null : shown };
    }
    case "server":
      return applyServer(state, action.event, action.now);
    case "chat_start":
      return { ...state, chatting: true, messages: addMessage(state.messages, { role: "me", text: action.message }) };
    case "chat":
      return applyChat(state, action.event, action.now);
    case "chat_end":
      return { ...state, chatting: false };
    case "confirm_answered":
      return { ...state, confirms: state.confirms.filter((c) => c.id !== action.id) };
    case "notice":
      return { ...state, messages: addMessage(state.messages, { role: "info", text: action.text }) };
    case "new_session":
      return { ...state, sessionId: null, messages: addMessage(state.messages, { role: "info", text: "Neues Gespräch." }) };
    case "confirm_failed":
      return {
        ...state,
        messages: addMessage(state.messages, {
          role: "error",
          text: "Die Antwort auf die Rückfrage kam nicht beim Core an (abgelaufen oder keine Verbindung).",
        }),
      };
    case "stop_result":
      return action.ok
        ? { ...state, stoppedAt: action.now, stopFailed: false }
        : { ...state, stopFailed: true };
  }
}

/** Ist der Sprachclient in den letzten Sekunden zu hören gewesen? */
export function voiceAlive(state: HudState, now: number): boolean {
  return state.voiceSeenAt !== null && now - state.voiceSeenAt < VOICE_STALE_MS;
}

export type Ring =
  | "offline"
  | "sleep"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking"
  | "executing"
  | "error"
  | "confirm"
  | "dictation";

/** Fehler (kurz nach dem Vorfall) oder laufende Werkzeuge; sonst nichts Besonderes. */
function busyRing(state: HudState, now: number): Ring | null {
  if (state.errorAt !== null && now - state.errorAt < ERROR_SHOWN_MS) return "error";
  return state.activities.some((a) => a.status === "läuft") ? "executing" : null;
}

/** Was der große Ring zeigt. Der Sprachclient hat Vorrang, solange er lebt; sonst der Core. */
export function ringOf(state: HudState, now: number): Ring {
  if (!state.connected) return "offline";
  if (voiceAlive(state, now)) {
    switch (state.voiceState) {
      case "SCHLAF":
        return "sleep";
      case "HÖRT ZU":
        return "listening";
      case "DENKT":
        return busyRing(state, now) ?? "thinking";
      case "SPRICHT":
        return "speaking";
      case "WARTET AUF JA/NEIN":
        return "confirm";
      case "DIKTAT":
        return "dictation";
    }
  }
  if (state.confirms.length > 0) return "confirm";
  const busy = busyRing(state, now);
  if (busy) return busy;
  return state.thinking ? "thinking" : "idle";
}

export const RING_LABELS: Record<Ring, string> = {
  offline: "KEINE VERBINDUNG",
  sleep: "SCHLAF",
  idle: "BEREIT",
  listening: "HÖRT ZU",
  thinking: "DENKT",
  speaking: "SPRICHT",
  executing: "FÜHRT AUS",
  error: "FEHLER",
  confirm: "WARTET AUF JA/NEIN",
  dictation: "DIKTAT",
};

/** Mikrofon-Anzeige: an, aus oder unbekannt (Sprachclient läuft nicht oder ist abgestürzt). */
/** Den Handstopp meldet der Sprachclient: ist er abgestürzt, ist auch seine Kamera aus. */
export function cameraOn(state: HudState, now: number): boolean {
  return state.camera || (state.handWatch && voiceAlive(state, now));
}

export function micOf(state: HudState, now: number): "an" | "aus" | "unbekannt" {
  if (!voiceAlive(state, now) || state.mic === null) return "unbekannt";
  return state.mic ? "an" : "aus";
}
