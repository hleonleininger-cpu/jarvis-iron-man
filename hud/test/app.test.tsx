/// <reference types="vite/client" />
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DesktopHandlers, Listener, Transport } from "../src/api/transport";
import { App } from "../src/App";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class FakeTransport implements Transport {
  listener: Listener = () => {};
  connection: (up: boolean, problem?: string) => void = () => {};
  confirmed: [string, boolean][] = [];
  confirmResult = true;
  confirmGate: Promise<void> | undefined;
  stops = 0;
  stopResult = true;
  chats: string[] = [];

  subscribe(onEvent: Listener, onConnection: (up: boolean, problem?: string) => void) {
    this.listener = onEvent;
    this.connection = onConnection;
    return () => {};
  }
  async chat(message: string, _session: string | null, onEvent: Listener) {
    this.chats.push(message);
    onEvent({ event: "delta", data: { text: "<b>kein HTML</b>" } });
    onEvent({ event: "done", data: { session_id: "s1" } });
  }
  async confirm(id: string, approve: boolean) {
    this.confirmed.push([id, approve]);
    await this.confirmGate;
    return this.confirmResult;
  }
  async stop() {
    this.stops += 1;
    return this.stopResult;
  }
  tilesData: unknown = {
    stand: "2026-11-21T15:00:00+01:00",
    aktuell: true,
    system: { ok: true, cpu: 23, ram: 61, akku: null },
    termine: { ok: true, eintraege: [{ titel: "Zahnarzt", start: "2026-11-21T15:10:00+01:00", ganztaegig: false, ort: null }] },
    missionen: { ok: false, grund: "Keine Aufgabenliste eingerichtet." },
    fokus: { ok: false, grund: "Noch kein aktives Projekt festgelegt." },
  };
  async tiles() {
    return this.tilesData;
  }
  overlay: (on: boolean) => void = () => {};
  hits: unknown[] = [];
  desktop(handlers: DesktopHandlers) {
    this.overlay = handlers.overlay;
    return () => {};
  }
  overlayHit(rect: unknown) {
    this.hits.push(rect);
  }
}

let container: HTMLDivElement;
let root: Root;
let transport: FakeTransport;

beforeEach(() => {
  // Diese Tests prüfen die volle Ansicht; die Gehirn-Ansicht (Standard) steht in brain.test.tsx.
  localStorage.setItem("jarvis.hud.settings", JSON.stringify({ view: "voll" }));
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  transport = new FakeTransport();
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const render = () => act(() => root.render(<App transport={transport} now={() => 1000} />));
const send = (event: string, data: Record<string, unknown>) => act(() => transport.listener({ event, data }));
const button = (text: string) =>
  [...container.querySelectorAll("button")].find((b) => b.textContent === text) as HTMLButtonElement;

describe("HUD", () => {
  it("zeigt Verbindung, Zustand und laufende Werkzeuge", () => {
    render();
    expect(container.textContent).toContain("KEINE VERBINDUNG");
    act(() => transport.connection(true));
    send("state", { state: "HÖRT ZU" });
    send("tool_start", { call: 1, tool: "get_weather", risk: "READ" });
    expect(container.textContent).toContain("Core verbunden");
    expect(container.textContent).toContain("HÖRT ZU");
    expect(container.querySelector(".act-running .act-tool")?.textContent).toBe("get_weather");
    send("tool_end", { call: 1, tool: "get_weather", risk: "READ", status: "ok", ms: 1500 });
    expect(container.querySelector(".act-ok .act-ms")?.textContent).toBe("1.5 s");
  });

  it("Rückfrage: Ja schickt die Antwort und schließt die Karte", async () => {
    render();
    send("confirm", { id: "r1", tool: "create_event", preview: "Zahnarzt <script>", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    expect(container.querySelector(".preview")?.textContent).toBe("Zahnarzt <script>");
    expect(container.querySelector("script")).toBeNull();
    await act(async () => button("Ja").click());
    expect(transport.confirmed).toEqual([["r1", true]]);
    expect(container.querySelector(".confirm")).toBeNull();
  });

  it("Rückfrage: kommt die Antwort nicht an, bleibt die Karte und Master erfährt es", async () => {
    render();
    transport.confirmResult = false;
    send("confirm", { id: "r2", tool: "create_event", preview: "x", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    await act(async () => button("Nein").click());
    expect(container.querySelector(".confirm")).not.toBeNull();
    expect(container.querySelector(".msg-error")?.textContent).toContain("nicht beim Core an");
  });

  it("Rückfrage: ein zweiter Klick zählt nicht, solange die erste Antwort unterwegs ist", async () => {
    render();
    let release = () => {};
    transport.confirmGate = new Promise((resolve) => (release = resolve));
    transport.confirmResult = false;
    send("confirm", { id: "r3", tool: "create_event", preview: "x", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    await act(async () => button("Ja").click());
    expect([button("Ja").disabled, button("Nein").disabled]).toEqual([true, true]);
    await act(async () => button("Nein").click());
    expect(transport.confirmed).toEqual([["r3", true]]);
    await act(async () => release());
    await act(async () => button("Nein").click()); // nicht angekommen: jetzt geht es wieder
    expect(transport.confirmed).toEqual([["r3", true], ["r3", false]]);
  });

  it("Not-Aus per Knopf und per Strg+.; Hinweis, wenn der Core nicht antwortet", async () => {
    render();
    await act(async () => button("NOT-AUS").click());
    expect(transport.stops).toBe(1);
    transport.stopResult = false;
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: ".", ctrlKey: true }));
    });
    expect(transport.stops).toBe(2);
    expect(container.textContent).toContain("jarvis stop");
  });

  it("Gespräch: Antworten erscheinen als Text, nie als HTML", async () => {
    render();
    const input = container.querySelector('input[aria-label="Nachricht an Jarvis"]') as HTMLInputElement;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
      setter?.call(input, "Hallo Jarvis");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => button("Senden").click());
    expect(transport.chats).toEqual(["Hallo Jarvis"]);
    expect(container.querySelector(".msg-jarvis")?.textContent).toBe("<b>kein HTML</b>");
    expect(container.querySelector(".msg-jarvis b")).toBeNull();
  });
});

describe("Schwebende Kugel (M17.11)", () => {
  it("wird im Overlay verschiebbar und sagt der Desktop-App, wo sie Klicks braucht", () => {
    render();
    expect(container.querySelector(".floating-ball")).toBeNull();
    act(() => transport.overlay(true));
    expect(container.querySelector(".floating-ball .ring")).not.toBeNull();
    expect(transport.hits.at(-1)).toMatchObject([{ width: 260, height: 260 }]);
    act(() => transport.overlay(false));
    expect(container.querySelector(".floating-ball")).toBeNull();
    expect(container.querySelector(".ball-slot .ring")).not.toBeNull();
  });

  it("nimmt die Maus auch beim zweiten Mal an, obwohl die Kugel am selben Fleck liegt", () => {
    render();
    act(() => transport.overlay(true));
    act(() => transport.overlay(false));
    transport.hits = []; // die Desktop-App vergisst die Bereiche bei jedem Umschalten
    act(() => transport.overlay(true));
    expect(transport.hits.at(-1)).toMatchObject([{ width: 260, height: 260 }]);
  });

  it("Rückfrage vor dem Overlay: beim Einschalten zählt der Klick auch erst nach einem Moment", async () => {
    vi.useFakeTimers();
    try {
      render();
      send("confirm", { id: "r5", tool: "create_event", preview: "x", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
      expect(button("Ja").disabled).toBe(false);
      for (let round = 0; round < 2; round += 1) {
        act(() => transport.overlay(true));
        expect(button("Ja").disabled).toBe(true);
        await act(async () => button("Ja").click());
        expect(transport.confirmed).toEqual([]);
        await act(async () => vi.advanceTimersByTime(1000));
        expect(button("Ja").disabled).toBe(false);
        act(() => transport.overlay(false));
        expect(button("Ja").disabled).toBe(false);
      }
    } finally {
      vi.useRealTimers();
    }
  });

  it("Rückfrage im Overlay: Ja und Nein sind anklickbar, aber erst nach einem Moment", async () => {
    vi.useFakeTimers();
    let top = 40;
    const measured = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      const card = this.classList.contains("confirms");
      return new DOMRect(card ? 30 : 0, card ? top : 0, card ? 500 : 0, card ? 200 : 0);
    });
    try {
      render();
      act(() => transport.overlay(true));
      send("confirm", { id: "r4", tool: "create_event", preview: "x", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
      expect(transport.hits.at(-1)).toMatchObject([{ width: 260 }, { x: 30, y: 40, width: 500, height: 200 }]);
      // Die Karte kann unter der Maus auftauchen, während Master in einer anderen App klickt.
      await act(async () => button("Ja").click());
      expect(transport.confirmed).toEqual([]);
      top = 90; // die Karte rutscht, weil darüber etwas erscheint
      await act(async () => vi.advanceTimersByTime(1000));
      expect(transport.hits.at(-1)).toMatchObject([{ width: 260 }, { y: 90 }]);
      await act(async () => button("Ja").click());
      expect(transport.confirmed).toEqual([["r4", true]]);
      expect(transport.hits.at(-1)).toHaveLength(1); // Karte weg: Klicks gehen wieder durch
    } finally {
      measured.mockRestore();
      vi.useRealTimers();
    }
  });
});

describe("Block C", () => {
  it("sagt nichts übers Bildschirmlesen (Masters Wunsch: immer an, ohne Anzeige)", () => {
    render();
    send("screen_switch", { on: true });
    send("screen_read", { on: true });
    expect(container.querySelector(".eye")).toBeNull();
    expect(container.textContent).not.toContain("Bildschirm");
  });

  it("die Startanimation endet nach der Verbindung und lässt sich abschalten", async () => {
    vi.useFakeTimers();
    try {
      render();
      expect(container.querySelector(".boot")).not.toBeNull();
      act(() => transport.connection(true));
      await act(async () => vi.advanceTimersByTime(2000));
      expect(container.querySelector(".boot")).toBeNull();
      // abschalten: Einstellung wird gespeichert und gilt beim nächsten Start
      const toggle = [...container.querySelectorAll("label")].find((l) => l.textContent?.includes("Startanimation"))?.querySelector("input");
      act(() => toggle?.click());
      expect(JSON.parse(localStorage.getItem("jarvis.hud.settings") ?? "{}").boot).toBe(false);
      act(() => root.unmount());
      root = createRoot(container);
      render();
      expect(container.querySelector(".boot")).toBeNull();
    } finally {
      vi.useRealTimers();
      localStorage.clear();
    }
  });
});

describe("Block D", () => {
  it("zeigt die Kacheln und hebt einen Termin hervor, der gleich beginnt", async () => {
    const soon = Date.parse("2026-11-21T15:00:00+01:00");
    await act(async () => root.render(<App transport={transport} now={() => soon} />));
    expect(container.querySelector(".tiles")?.textContent).toContain("Zahnarzt");
    expect(container.querySelector(".tiles")?.textContent).toContain("Keine Aufgabenliste eingerichtet.");
    expect(container.querySelector(".bar-value")?.textContent).toBe("23 %");
    expect(container.querySelector("main")?.className).toBe("focus-termin");
    expect(container.querySelector(".tile-focus h2")?.textContent).toBe("Termine");
  });

  it("ohne Antwort des Core bleibt die Kachel-Fläche ehrlich leer", async () => {
    transport.tiles = async () => {
      throw new Error("Der Core ist nicht erreichbar.");
    };
    await act(async () => render());
    expect(container.querySelector(".tiles")?.textContent).toBe("Der Core ist nicht erreichbar.");
  });
});

describe("Block E", () => {
  it("ohne WebGL (wie hier in jsdom) bleibt der flache Ring, auch wenn 3D an ist", async () => {
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ boot: false, threeD: "an" }));
    try {
      await act(async () => render());
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 50)); // three.js nachladen
      });
      expect(container.querySelector(".ring svg")).not.toBeNull();
      expect(container.querySelector(".hologram")).toBeNull();
    } finally {
      localStorage.clear();
    }
  });
});

describe("Prüffunde Block C/D", () => {
  it("der Not-Aus bleibt während der Startanimation bedienbar; Escape überspringt sie", async () => {
    render();
    expect(container.querySelector(".boot")).not.toBeNull();
    const stop = button("NOT-AUS");
    expect(stop.closest(".boot")).toBeNull(); // nicht unter der Animation
    await act(async () => stop.click());
    expect(transport.stops).toBe(1);
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(container.querySelector(".boot")).toBeNull();
  });

  it("im Overlay zeigt das Kachel-Raster nur die Termine", async () => {
    const { TileGrid } = await import("../src/components/TileGrid");
    const { parseTiles } = await import("../src/tiles");
    const tiles = parseTiles(await transport.tiles());
    act(() => root.render(<TileGrid tiles={tiles} focus="termin" problem={null} only="termine" />));
    expect([...container.querySelectorAll(".tile h2")].map((h) => h.textContent)).toEqual(["Termine"]);
  });
});

describe("Sicherheit im Quelltext", () => {
  it("nutzt nirgends HTML aus Zeichenketten oder eval", () => {
    const sources = import.meta.glob("../src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
    expect(Object.keys(sources).length).toBeGreaterThan(5);
    for (const [file, text] of Object.entries(sources)) {
      expect(text, file).not.toMatch(/dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|\beval\(|new Function/);
    }
  });

  it("/neu beginnt ein neues Gespräch und sagt es dem Core (M8.7: gemeinsames Gespräch)", async () => {
    render();
    const input = container.querySelector('input[aria-label="Nachricht an Jarvis"]') as HTMLInputElement;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
      setter?.call(input, "/neu");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => button("Senden").click());
    expect(transport.chats).toEqual(["/neu"]);
    expect(container.textContent).toContain("Neues Gespräch.");
  });

  it("feste Befehle (M6.7): jede Taste schickt ihr Befehlswort wie getippt", async () => {
    render();
    const labels = ["Status", "Jetzt", "Fokus", "Fokus Ende", "Suit Up", "Arc Reactor", "Countdown"];
    for (const label of labels) {
      await act(async () => button(label).click());
    }
    expect(transport.chats).toEqual(["/status", "/now", "focus", "focus beenden", "/suitup", "/arcreactor", "/countdown"]);
  });
});
