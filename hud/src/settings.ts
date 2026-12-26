// Einstellungen des HUD, nur in diesem Browser bzw. dieser App gespeichert. Speicher kann fehlen
// oder gesperrt sein; dann gelten die Standardwerte.

import type { ThreeD } from "./hologram";
import { isScheme, type Scheme, type View } from "./orb";

export type Look = "kugel" | "gesicht";

export interface Settings {
  boot: boolean; // Startanimation
  sound: boolean; // Töne
  volume: number; // 0..1
  threeD: ThreeD; // 3D-Ansicht (M3.10): "auto" = ab Profil M
  scheme: Scheme; // Farbschema (M3.12), auch per Sprache
  view: View; // Ansicht (M3.13): nur die Kugel ("gehirn") oder alles ("voll")
  look: Look; // Aussehen (M17.11): Staubkugel oder Gesicht
  mac: boolean; // Mac-Ansicht (B2): nur Gehirn, Status, Rückfragen und Not-Aus; Standard aus
}

export const DEFAULT_SETTINGS: Settings = {
  boot: true,
  sound: true,
  volume: 0.4,
  threeD: "auto",
  scheme: "rot",
  view: "gehirn",
  look: "kugel",
  mac: false,
};
const KEY = "jarvis.hud.settings";

export function loadSettings(storage: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): Settings {
  try {
    const raw: unknown = JSON.parse(storage?.getItem(KEY) ?? "null");
    if (typeof raw !== "object" || raw === null) return DEFAULT_SETTINGS;
    const value = raw as Partial<Record<keyof Settings, unknown>>;
    const threeD = value.threeD === "an" || value.threeD === "aus" || value.threeD === "auto" ? value.threeD : DEFAULT_SETTINGS.threeD;
    const scheme = isScheme(value.scheme) ? value.scheme : DEFAULT_SETTINGS.scheme;
    const view = value.view === "gehirn" || value.view === "voll" ? value.view : DEFAULT_SETTINGS.view;
    const look = value.look === "kugel" || value.look === "gesicht" ? value.look : DEFAULT_SETTINGS.look;
    return {
      look,
      threeD,
      scheme,
      view,
      mac: value.mac === true,
      boot: typeof value.boot === "boolean" ? value.boot : DEFAULT_SETTINGS.boot,
      sound: typeof value.sound === "boolean" ? value.sound : DEFAULT_SETTINGS.sound,
      volume:
        typeof value.volume === "number" && value.volume >= 0 && value.volume <= 1
          ? value.volume
          : DEFAULT_SETTINGS.volume,
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export function saveSettings(settings: Settings, storage: Pick<Storage, "setItem"> | undefined = globalThis.localStorage): void {
  try {
    storage?.setItem(KEY, JSON.stringify(settings));
  } catch {
    // gesperrter Speicher: Einstellung gilt nur bis zum Schließen
  }
}
