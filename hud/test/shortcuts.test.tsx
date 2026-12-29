import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import { SettingsMenu } from "../src/components/SettingsMenu";
import { DEFAULT_SETTINGS } from "../src/settings";
import { shortcutList } from "../src/shortcuts";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("Tastenkürzel in den Einstellungen", () => {
  it("nennt Aufwecken, Kugel und Not-Aus; am Mac mit ⌃⌥, ohne das nur am PC geltende Vormachen", () => {
    const pc = shortcutList(false).map((row) => `${row.key} ${row.text}`);
    expect(pc.some((line) => line.startsWith("Strg+Alt+J") && /weckt/.test(line))).toBe(true);
    expect(pc.some((line) => line.startsWith("Strg+Alt+O") && /Kugel/.test(line))).toBe(true);
    expect(pc.some((line) => line.startsWith("Strg+Alt+N") && /Not-Aus/.test(line))).toBe(true);
    expect(pc.some((line) => line.startsWith("Strg+Alt+R"))).toBe(true);
    const mac = shortcutList(true);
    expect(mac.find((row) => /Kugel/.test(row.text))?.key).toBe("⌃⌥O");
    expect(mac.some((row) => /Vormachen/.test(row.text))).toBe(false);
  });

  it("die Liste steht im Einstellungsmenü", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => root.render(<SettingsMenu settings={DEFAULT_SETTINGS} onChange={() => {}} />));
    const section = container.querySelector(".shortcuts");
    expect(section?.textContent).toContain("Strg+Alt+J");
    expect(section?.textContent).toContain("Not-Aus");
    await act(async () => root.unmount());
    container.remove();
  });
});
