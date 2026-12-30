// Die Tastenkürzel, wie sie in den Einstellungen stehen (Vorgaben von HUD und Sprachclient).
import { IS_MAC, keys } from "./keys";

export interface Shortcut {
  key: string;
  text: string;
}

const ALL: { key: string; text: string; pcOnly?: boolean }[] = [
  { key: "Strg+Alt+J", text: "JARVIS zuhören lassen, weckt aus dem Schlaf (nach „Gute Nacht“)" },
  { key: "Strg+Alt+O", text: "Kleine schwebende Kugel an/aus (mit der Maus verschiebbar)" },
  { key: "Strg+Alt+N", text: "Not-Aus: bricht alles ab" },
  { key: "Strg+Alt+X", text: "Sprechen und laufende Anfrage beenden" },
  { key: "Strg+Alt+S", text: "Mikrofon ganz schließen oder wieder öffnen" },
  { key: "Strg+Alt+D", text: "Diktiermodus an/aus" },
  { key: "Strg+Alt+R", text: "Vormachen (Aufnahme) an/aus, nur am PC", pcOnly: true },
];

export function shortcutList(mac = IS_MAC): Shortcut[] {
  return ALL.filter((row) => !(mac && row.pcOnly)).map(({ key, text }) => ({ key: keys(key, mac), text }));
}
