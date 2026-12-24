import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { TileGrid } from "../src/components/TileGrid";
import { byAgent, parseTiles } from "../src/tiles";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tiles = parseTiles({
  stand: "2026-12-23T22:00:00+01:00",
  aktuell: true,
  missionen: {
    ok: true,
    anzahl: 3,
    eintraege: [
      { text: "Clip schneiden", agent: "Astra" },
      { text: "Müll rausbringen", faellig: "2026-12-24", agent: null },
      { text: "Trends suchen", agent: "Astra" },
    ],
  },
});

describe("Board des Agenten-Teams (M14.3)", () => {
  it("ordnet Aufgaben nach Agent, eigene zuerst", () => {
    if (!tiles.missionen.ok) throw new Error("Kachel fehlt");
    expect(byAgent(tiles.missionen.eintraege).map(([agent, tasks]) => [agent, tasks.length])).toEqual([
      [null, 1],
      ["Astra", 2],
    ]);
    expect(byAgent([])).toEqual([]);
  });
  it("zeigt eine Spalte je Agent", () => {
    const page = document.createElement("div");
    const root = createRoot(page);
    act(() => root.render(<TileGrid tiles={tiles} focus="ansicht" problem={null} view="missionen" />));
    const astra = page.querySelector('[aria-label="Aufgaben von Astra"]');
    expect(astra?.textContent).toContain("Clip schneiden");
    expect(astra?.textContent).not.toContain("Müll");
    expect(page.querySelector('[aria-label="Eigene Aufgaben"]')?.textContent).toContain("Müll rausbringen");
    act(() => root.unmount());
  });
});

describe("Termine aus mehreren Kalendern (M17.8)", () => {
  const grid = (titles: string[]) => (
    <TileGrid
      tiles={parseTiles({
        termine: { ok: true, eintraege: titles.map((titel) => ({ titel, start: "2026-12-24T18:00:00+01:00" })) },
      })}
      focus="ruhe"
      problem={null}
    />
  );
  it("lässt einen doppelt eingetragenen Termin nach dem Neuladen nicht stehen", () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    const page = document.createElement("div");
    const root = createRoot(page);
    act(() => root.render(grid(["Training", "Training", "Essen"])));
    act(() => root.render(grid(["Essen", "Training"])));
    expect([...page.querySelectorAll("li")].map((li) => li.textContent?.includes("Training"))).toEqual([false, true]);
    expect(errors).not.toHaveBeenCalled();
    errors.mockRestore();
    act(() => root.unmount());
  });
});
