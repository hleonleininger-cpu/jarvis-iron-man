// Transportschicht des HUD (PLAN-M3 §4): eine Schnittstelle, zwei Umsetzungen.
// Block A: `fetch` gegen den Core (im Entwicklungsmodus über den Vite-Proxy).
// Block B: Tauri (`invoke`/`listen`), dort ruft der Rust-Teil den Core.

import type { HitRect } from "../floating";
import type { IntroReport, Variant } from "../intro";
import { SseParser, type ServerEvent } from "./sse";

export type { ServerEvent } from "./sse";

export type Listener = (event: ServerEvent) => void;

/** Welchen Core das HUD zeigt: den hier, den des PCs (ADR-055) oder ohne PC den Reise-Core
 *  hier (ADR-057). */
export type Peer = "lokal" | "pc" | "reise";

/** Nur in der Desktop-App: Overlay, Hinweise (z. B. belegtes Kürzel), Not-Aus per Kürzel/Tray. */
export interface DesktopHandlers {
  overlay: (on: boolean) => void;
  notice: (text: string) => void;
  stopResult: (ok: boolean) => void;
  /** Die Klatsch-Geste hat dieses HUD geöffnet, vor so vielen Millisekunden. */
  gesture?: (age: number) => void;
}

/** Antwort von POST /v1/startmusik; "aus" auch, wenn der Core die Route nicht (für uns) hat. */
export interface StartSong {
  status: string;
  text?: string;
}

export interface Transport {
  /** Dauerstrom /v1/events (Status, Rückfragen, Erinnerungen); verbindet sich selbst neu. */
  subscribe(onEvent: Listener, onConnection: (connected: boolean, problem?: string, peer?: Peer) => void): () => void;
  /** Eine Chat-Anfrage; Ereignisse wie bei /v1/chat. Endet mit `done` oder `error`. */
  chat(message: string, sessionId: string | null, onEvent: Listener, signal?: AbortSignal): Promise<void>;
  confirm(id: string, approve: boolean): Promise<boolean>;
  /** Not-Aus. false, wenn der Core nicht in `timeoutMs` antwortet. */
  stop(timeoutMs?: number): Promise<boolean>;
  /** Live-Kacheln (M3.6), rohe Antwort von GET /v1/tiles; wirft, wenn der Core nicht antwortet. */
  tiles(): Promise<unknown>;
  /** Nur in der Desktop-App: das feste Startlied über die eigene Route des Core (ADR-026).
   * null: keine Antwort, es könnte also schon laufen. */
  startSong?(): Promise<StartSong | null>;
  /** Nur in der Desktop-App: wo das sonst durchklickbare Overlay die Maus annimmt (M17.11). */
  overlayHit?(rects: HitRect[]): void;
  /** Nur im Prüfstand (`?demo=flug`): welche Fassung der Öffnungs-Sequenz läuft. */
  fassung?: Variant;
  /** Eine Zeile über die Öffnungs-Sequenz ins Protokoll dieses Rechners, nie zum Core. */
  report?(report: IntroReport): void;
  /** Nur in der Desktop-App vorhanden. */
  desktop?(handlers: DesktopHandlers): () => void;
}

const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 10_000;

function problemOf(status: number): string {
  if (status === 401) return "Der Core verlangt ein Zugangstoken; das HUD spricht nur mit localhost ohne Token.";
  if (status === 403) return "Der Core lehnt die Herkunft ab (CSRF-Schutz). Bitte über `npm run dev` öffnen.";
  return `Der Core antwortet mit Status ${status}.`;
}

async function readStream(response: Response, onEvent: Listener, signal?: AbortSignal): Promise<void> {
  const body = response.body;
  if (!body) return;
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  try {
    while (!signal?.aborted) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const event of parser.feed(decoder.decode(value, { stream: true }))) onEvent(event);
    }
  } finally {
    reader.releaseLock();
  }
}

export function createFetchTransport(base = "", fetcher: typeof fetch = fetch.bind(globalThis)): Transport {
  return {
    report(report) {
      console.info("Öffnungs-Sequenz", JSON.stringify(report));
    },

    subscribe(onEvent, onConnection) {
      const controller = new AbortController();
      let delay = RETRY_MIN_MS;
      const loop = async (): Promise<void> => {
        while (!controller.signal.aborted) {
          let problem = "Der Core ist nicht erreichbar.";
          try {
            const response = await fetcher(`${base}/v1/events`, { signal: controller.signal });
            if (response.ok) {
              onConnection(true);
              delay = RETRY_MIN_MS;
              await readStream(response, onEvent, controller.signal);
              problem = "Die Verbindung zum Core ist abgerissen.";
            } else {
              problem = problemOf(response.status);
            }
          } catch {
            // Netzfehler oder Abbruch; unten entscheidet das Signal
          }
          if (controller.signal.aborted) return;
          onConnection(false, problem);
          await new Promise((resolve) => setTimeout(resolve, delay));
          delay = Math.min(delay * 2, RETRY_MAX_MS);
        }
      };
      void loop();
      return () => controller.abort();
    },

    async chat(message, sessionId, onEvent, signal) {
      const body: Record<string, string> = { message };
      if (sessionId) body.session_id = sessionId;
      let response: Response;
      try {
        response = await fetcher(`${base}/v1/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          ...(signal ? { signal } : {}),
        });
      } catch {
        if (!signal?.aborted) onEvent({ event: "error", data: { message: "Der Core ist nicht erreichbar." } });
        return;
      }
      if (!response.ok) {
        onEvent({ event: "error", data: { message: problemOf(response.status) } });
        return;
      }
      try {
        await readStream(response, onEvent, signal);
      } catch {
        // Not-Aus bricht den Strom absichtlich ab; sonst ist die Verbindung abgerissen.
        if (!signal?.aborted) onEvent({ event: "error", data: { message: "Die Verbindung zum Core ist abgerissen." } });
      }
    },

    async confirm(id, approve) {
      try {
        const response = await fetcher(`${base}/v1/confirm/${encodeURIComponent(id)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ approve }),
        });
        return response.ok;
      } catch {
        return false;
      }
    },

    async tiles() {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 30_000);
      try {
        const response = await fetcher(`${base}/v1/tiles`, { signal: controller.signal });
        if (!response.ok) throw new Error(problemOf(response.status));
        return (await response.json()) as unknown;
      } finally {
        clearTimeout(timer);
      }
    },


    async stop(timeoutMs = 5000) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const response = await fetcher(`${base}/v1/stop`, { method: "POST", signal: controller.signal });
        return response.ok;
      } catch {
        return false;
      } finally {
        clearTimeout(timer);
      }
    },
  };
}
