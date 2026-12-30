// Startmusik der Kern-Ansicht. Keine Audiodatei und kein eigener Weg: das HUD schickt den festen
// Satz über den normalen Chat, also mit Spotify-Werkzeug, Policy und Rückfrage wie getippt.

import type { Peer } from "./api/transport";

export const START_SONG = "Spiele Back in Black von AC/DC";

/** Am Mac nennt der Satz den Mac: auch der PC-Core spielt dann nur dort, sonst gar nicht.
 *  null: von hier geht nichts hinaus (anderer Rechner zeigt den PC). */
export function startSong(mac: boolean, peer: Peer): string | null {
  if (mac) return `${START_SONG} am Mac`;
  return peer === "pc" ? null : START_SONG;
}
/** Später kommt nichts mehr: Musik "beim Öffnen", nicht irgendwann. */
export const START_WINDOW_MS = 60_000;
const KEY = "jarvis.hud.gestartet";

/** true genau beim ersten Laden seit dem Programmstart (sessionStorage übersteht das Neuladen,
 *  nicht das Beenden). Ohne Speicher lieber nie als mehrfach. */
export function claimStart(
  storage: Pick<Storage, "getItem" | "setItem"> | undefined = globalThis.sessionStorage,
  key = KEY,
): boolean {
  try {
    if (!storage || storage.getItem(key) !== null) return false;
    storage.setItem(key, "1");
    return true;
  } catch {
    return false;
  }
}
