// Startmusik der Kern-Ansicht. Keine Audiodatei und kein eigener Weg: das HUD schickt den festen
// Satz über den normalen Chat, also mit Spotify-Werkzeug, Policy und Rückfrage wie getippt.

export const START_SONG = "Spiele Back in Black von AC/DC";
/** Später kommt nichts mehr: Musik "beim Öffnen", nicht irgendwann. */
export const START_WINDOW_MS = 60_000;
const KEY = "jarvis.hud.gestartet";

/** true genau beim ersten Laden seit dem Programmstart (sessionStorage übersteht das Neuladen,
 *  nicht das Beenden). Ohne Speicher lieber nie als mehrfach. */
export function claimStart(storage: Pick<Storage, "getItem" | "setItem"> | undefined = globalThis.sessionStorage): boolean {
  try {
    if (!storage || storage.getItem(KEY) !== null) return false;
    storage.setItem(KEY, "1");
    return true;
  } catch {
    return false;
  }
}
