/// <reference types="vite/client" />
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Listener, Transport } from "../src/api/transport";
import { App } from "../src/App";
import { DEFAULT_SETTINGS, loadSettings } from "../src/settings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class FakeTransport implements Transport {
  listener: Listener = () => {};
  connection: (up: boolean, problem?: string) => void = () => {};
  subscribe(onEvent: Listener, onConnection: (up: boolean, problem?: string) => void) {
    this.listener = onEvent;
    this.connection = onConnection;
    return () => {};
  }
  async chat() {}
  async confirm() {
    return true;
  }
  async stop() {
    return true;
  }
  async tiles() {
    return {
      stand: "2026-11-21T15:00:00+01:00",
      aktuell: true,
      system: { ok: true, cpu: 23, ram: 61, akku: null },
      termine: { ok: true, eintraege: [] },
      missionen: { ok: false, grund: "x" },
      fokus: { ok: false, grund: "x" },
    };
  }
}

let container: HTMLDivElement;
let root: Root;
let transport: FakeTransport;

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("jarvis.hud.settings", JSON.stringify({ boot: false }));
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  transport = new FakeTransport();
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  delete document.documentElement.dataset.scheme;
});

const render = () => act(() => root.render(<App transport={transport} now={() => 1000} />));
const send = (event: string, data: Record<string, unknown>) => act(() => transport.listener({ event, data }));
const button = (text: string) =>
  [...container.querySelectorAll("button")].find((b) => b.textContent === text) as HTMLButtonElement;

describe("Einstellungen", () => {
  it("Standard: Rot und nur das Gehirn; Unbekanntes fällt auf den Standard zurück", () => {
    expect(DEFAULT_SETTINGS.scheme).toBe("rot");
    expect(DEFAULT_SETTINGS.view).toBe("gehirn");
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ scheme: "grün", view: 3 }));
    expect(loadSettings()).toMatchObject({ scheme: "rot", view: "gehirn" });
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ scheme: "rot", view: "voll" }));
    expect(loadSettings()).toMatchObject({ scheme: "rot", view: "voll" });
  });
});

describe("Oberfläche wie Ultron (M17.11)", () => {
  it("'alles' zeigt Uhr und Eingabeleiste; das Gesicht fällt ohne WebGL auf den flachen Ring zurück", async () => {
    localStorage.setItem("jarvis.hud.settings", JSON.stringify({ boot: false, view: "voll", look: "gesicht" }));
    await act(async () => render());
    expect(container.querySelector(".hud.full .clock")).not.toBeNull();
    expect(container.querySelector(".chat form input")).not.toBeNull();
    // Das Gesicht lädt nach und scheitert ohne WebGL; unter Last dauert das länger
    for (let tries = 0; tries < 50 && container.querySelector(".hud.face"); tries++) {
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 100));
      });
    }
    expect(container.querySelector(".head canvas")).toBeNull();
    expect(container.querySelector(".ring svg")).not.toBeNull();
    expect(container.querySelector(".hud.face")).toBeNull();
  });
});

describe("Gehirn-Ansicht", () => {
  it("zeigt nur die Kugel: kein Gespräch, keine Kacheln, keine Aktivitätsliste", () => {
    render();
    act(() => transport.connection(true));
    expect(container.querySelector(".hud.brain")).not.toBeNull();
    expect(container.querySelector(".chat")).toBeNull();
    expect(container.querySelector(".tiles")).toBeNull();
    expect(container.querySelector(".activity")).toBeNull();
    expect(container.textContent).not.toContain("J.A.R.V.I.S.");
    // Not-Aus bleibt immer da, die Verbindung ist als Punkt mit Beschriftung sichtbar
    expect(button("NOT-AUS")).toBeDefined();
    expect(container.querySelector('[aria-label="Core verbunden"]')).not.toBeNull();
  });

  it("ohne Eingabe wird es still, Maus oder Rückfrage holen alles zurück", () => {
    vi.useFakeTimers();
    try {
      render();
      act(() => transport.connection(true));
      const quiet = () => container.querySelector(".hud.quiet") !== null;
      expect(quiet()).toBe(false);
      act(() => void vi.advanceTimersByTime(4_100));
      expect(quiet()).toBe(true);
      act(() => void document.dispatchEvent(new Event("pointermove")));
      expect(quiet()).toBe(false);
      act(() => void vi.advanceTimersByTime(4_100));
      send("confirm", { id: "r1", tool: "create_event", preview: "Zahnarzt", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
      expect(quiet()).toBe(false);
      act(() => transport.connection(false, "Core nicht erreichbar"));
      expect(quiet()).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("Verbindungsprobleme stehen im Klartext da, auch ohne Kopfzeile", () => {
    render();
    act(() => transport.connection(false, "Core nicht erreichbar"));
    expect(container.textContent).toContain("Core nicht erreichbar");
  });

  it("Rückfrage und Arbeit holen ihr Panel nach vorn", () => {
    render();
    expect(container.querySelector(".activity")).toBeNull();
    send("tool_start", { call: 1, tool: "get_weather", risk: "READ" });
    expect(container.querySelector(".activity")).not.toBeNull();
    send("tool_end", { call: 1, tool: "get_weather", risk: "READ", status: "ok", ms: 100 });
    expect(container.querySelector(".activity")).toBeNull();
    // Eine offene Rückfrage geht vor allem anderen und bleibt sichtbar, bis sie beantwortet ist.
    send("confirm", { id: "r1", tool: "create_event", preview: "Zahnarzt", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    expect(container.querySelector(".confirm")).not.toBeNull();
  });

  it("die Tastatur-Schaltfläche öffnet und schließt das Gesprächsfeld, Escape schließt es auch", () => {
    render();
    expect(button("Tastatur")).toBeDefined();
    act(() => button("Tastatur").click());
    expect(container.querySelector(".chat")).not.toBeNull();
    act(() => button("Schließen").click());
    expect(container.querySelector(".chat")).toBeNull();
    act(() => button("Tastatur").click());
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(container.querySelector(".chat")).toBeNull();
  });

  it("die letzte Antwort steht als Text unter der Kugel, gekürzt, nie als HTML", () => {
    render();
    send("reminder", { text: "<b>Hallo</b> Master", zeitpunkt: "" });
    const caption = container.querySelector(".caption");
    expect(caption?.textContent).toBe("<b>Hallo</b> Master");
    expect(caption?.querySelector("b")).toBeNull();
  });

  it("Farbe per Sprache wechselt das Schema, merkt es sich und lässt die Ansicht in Ruhe", () => {
    render();
    send("view", { name: "farbe-gruen" });
    expect(document.documentElement.dataset.scheme).toBe("gruen");
    expect(document.documentElement.style.getPropertyValue("--cyan")).toBe("#2ee66b");
    expect(loadSettings().scheme).toBe("gruen");
    expect(container.querySelector(".tiles")).toBeNull();
    send("view", { name: "farbe-weiter" });
    expect(document.documentElement.dataset.scheme).toBe("tuerkis");
    send("view", { name: "farbe-quatsch" });
    expect(document.documentElement.dataset.scheme).toBe("tuerkis");
    send("view", { name: "farbe-rot" });
    expect(document.documentElement.style.getPropertyValue("--cyan")).toBe("");
  });

  it("setzt das Farbschema am Dokument und die Ansicht 'alles' zeigt wieder alles", () => {
    render();
    expect(document.documentElement.dataset.scheme).toBe("rot");
    const selects = [...container.querySelectorAll(".settings select")] as HTMLSelectElement[];
    const set = (select: HTMLSelectElement, value: string) =>
      act(() => {
        const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;
        setter?.call(select, value);
        select.dispatchEvent(new Event("change", { bubbles: true }));
      });
    set(selects[1]!, "cyan");
    expect(document.documentElement.dataset.scheme).toBe("cyan");
    set(selects[0]!, "voll");
    expect(container.querySelector(".hud.brain")).toBeNull();
    expect(container.querySelector(".chat")).not.toBeNull();
    expect(JSON.parse(localStorage.getItem("jarvis.hud.settings") ?? "{}")).toMatchObject({ scheme: "cyan", view: "voll" });
  });
});
