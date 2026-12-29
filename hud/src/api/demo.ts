// Demo-Modus (`?demo` in der Adresse): ein erfundener Core, der die Zustände des Kerns der Reihe nach
// durchspielt. Er braucht keinen laufenden Core und kein Token und dient nur zum Vorführen und für
// Aufnahmen. Die Daten sind sichtbar als Demo gekennzeichnet (Meldung im Gespräch), nichts davon
// ist echt.

import type { Listener, Transport } from "./transport";

interface Step {
  at: number; // Millisekunden seit Beginn des Durchlaufs
  event: string;
  data: Record<string, unknown>;
}

export const DEMO_LOOP_MS = 40_000;

const voice = (at: number, state: string): Step => ({ at, event: "state", data: { state } });
const tool = (at: number, call: number, name: string, status: string, ms: number): Step[] => [
  { at, event: "tool_start", data: { call, tool: name, risk: "READ" } },
  { at: at + ms, event: "tool_end", data: { call, tool: name, risk: "READ", status, ms } },
];

/** Ein Durchlauf: bereit, zuhören, denken, ausführen, sprechen, Fehler, Rückfrage. */
export const DEMO_SCRIPT: Step[] = [
  voice(0, "BEREIT"),
  voice(3000, "HÖRT ZU"),
  voice(8000, "DENKT"),
  { at: 8000, event: "thinking", data: { active: true } },
  ...tool(10000, 1, "list_events", "ok", 2200),
  ...tool(12500, 2, "web_search", "ok", 2600),
  { at: 15500, event: "thinking", data: { active: false } },
  voice(16000, "SPRICHT"),
  voice(24000, "BEREIT"),
  ...tool(26000, 3, "send_mail", "error", 1200),
  voice(28000, "SPRICHT"),
  { at: 28000, event: "agent", data: { name: "Astra", farbe: "violett" } },
  { at: 32000, event: "agent", data: { name: "" } },
  voice(32000, "BEREIT"),
  { at: 33000, event: "confirm", data: { id: "demo-1", tool: "create_event", preview: "Neuer Termin: Mathe Lernen, morgen 16:00 (Demo)", question: "Soll ich den Termin eintragen?", risk: "WRITE_REVERSIBLE" } },
];

/** Pegel (0..7) zu einem Zeitpunkt des Durchlaufs: Hören und Sprechen schlagen sichtbar aus. */
export function demoLevel(ms: number): number | null {
  const t = ms % DEMO_LOOP_MS;
  if (t >= 3200 && t < 7800) return Math.round(3 + 3 * Math.abs(Math.sin(t / 170)));
  if (t >= 16200 && t < 23800) return Math.round(2 + 4 * Math.abs(Math.sin(t / 210)));
  return null;
}

const ANSWER = "Das ist die Demo: Ich höre zu, denke nach, führe Werkzeuge aus, spreche und melde Fehler. Nichts davon ist echt.";

export function createDemoTransport(): Transport {
  return {
    subscribe(onEvent: Listener, onConnection) {
      let stopped = false;
      const timers: ReturnType<typeof setTimeout>[] = [];
      const run = () => {
        if (stopped) return;
        for (const step of DEMO_SCRIPT) timers.push(setTimeout(() => onEvent({ event: step.event, data: step.data }), step.at));
        timers.push(setTimeout(run, DEMO_LOOP_MS));
      };
      const started = Date.now();
      const beat = setInterval(() => {
        const level = demoLevel(Date.now() - started);
        onEvent({ event: "heartbeat", data: {} });
        onEvent({ event: "mic", data: { on: true } });
        if (level !== null) onEvent({ event: "level", data: { level, source: "mic" } });
      }, 120);
      onConnection(true);
      onEvent({ event: "snapshot", data: { profile: { name: "M" }, mode: { name: "normal" } } });
      run();
      return () => {
        stopped = true;
        clearInterval(beat);
        for (const timer of timers) clearTimeout(timer);
      };
    },
    async chat(message, _sessionId, onEvent) {
      onEvent({ event: "delta", data: { text: `${ANSWER} (Demo, deine Frage war: ${message})` } });
      onEvent({ event: "done", data: { session_id: "demo" } });
    },
    async confirm() {
      return true;
    },
    async stop() {
      return true;
    },
    async tiles() {
      const soon = new Date(Date.now() + 90 * 60_000).toISOString();
      return {
        stand: new Date().toISOString(),
        aktuell: true,
        system: { ok: true, cpu: 23, ram: 58, akku: null, warnungen: [] },
        termine: { ok: true, eintraege: [{ titel: "Mathe Lernen (Demo)", start: soon, ganztaegig: false, ort: null }] },
        missionen: { ok: true, anzahl: 2, eintraege: [{ text: "Demo-Aufgabe prüfen", faellig: null, ueberfaellig: false, agent: null }, { text: "Demo-Clip schneiden", faellig: null, ueberfaellig: false, agent: "Astra" }] },
        fokus: { ok: false, grund: "Demo" },
      };
    },
  };
}
