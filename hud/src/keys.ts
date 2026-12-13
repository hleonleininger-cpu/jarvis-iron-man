// Tastennamen wie auf der Tastatur: auf dem Mac heißen Strg und Alt ⌃ und ⌥ (M2.14).

export const IS_MAC = typeof navigator !== "undefined" && /Macintosh|Mac OS/.test(navigator.userAgent);

/** "Strg+Alt+S" bleibt unter Windows so und wird auf dem Mac zu "⌃⌥S". */
export function keys(text: string, mac = IS_MAC): string {
  return mac ? text.replace(/Strg\+Alt\+/g, "⌃⌥").replace(/Strg\+/g, "⌃") : text;
}
