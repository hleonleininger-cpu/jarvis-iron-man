/// <reference types="vite/client" />
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Listener, Transport } from "../src/api/transport";
import { App } from "../src/App";
import { DEFAULT_SETTINGS, loadSettings } from "../src/settings";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class FakeTransport implements Transport {
  listener: Listener = () => {};
  connection: (up: boolean, problem?: string) => void = () => {};
  stops = 0;
  confirmed: [string, boolean][] = [];
  subscribe(onEvent: Listener, onConnection: (up: boolean, problem?: string) => void) {
    this.listener = onEvent;
    this.connection = onConnection;
    return () => {};
  }
  async chat() {}
  async confirm(id: string, approve: boolean) {
    this.confirmed.push([id, approve]);
    return true;
  }
  async stop() {
    this.stops += 1;
    return true;
  }
  async tiles() {
    return {
      stand: "2026-11-21T15:00:00+01:00",
      aktuell: true,
      system: { ok: true, cpu: 23, ram: 61, akku: null },
      termine: { ok: true, eintraege: [{ titel: "Zahnarzt", start: "2026-11-21T15:10:00+01:00", ganztaegig: false, ort: null }] },
      missionen: { ok: false, grund: "x" },
      fokus: { ok: false, grund: "x" },
    };
  }
}

let container: HTMLDivElement;
let root: Root;
let transport: FakeTransport;

const useSettings = (value: Record<string, unknown>) =>
  localStorage.setItem("jarvis.hud.settings", JSON.stringify({ boot: false, ...value }));
const render = async () => await act(async () => root.render(<App transport={transport} now={() => Date.parse("2026-11-21T15:05:00+01:00")} />));
const send = (event: string, data: Record<string, unknown>) => act(() => transport.listener({ event, data }));
const button = (text: string) => [...container.querySelectorAll("button")].find((b) => b.textContent === text) as HTMLButtonElement;

beforeEach(() => {
  localStorage.clear();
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

describe("Mac-Ansicht (Board B2)", () => {
  it("ist standardmäßig aus; Unbekanntes fällt auf aus zurück", () => {
    expect(DEFAULT_SETTINGS.mac).toBe(false);
    useSettings({ mac: "ja" });
    expect(loadSettings().mac).toBe(false);
    useSettings({ mac: true });
    expect(loadSettings().mac).toBe(true);
  });

  it("aus: alles wie bisher (Tastatur-Schaltfläche, Antworttext, Arbeit sichtbar)", async () => {
    useSettings({});
    await render();
    send("reminder", { text: "Hallo Master", zeitpunkt: "" });
    send("tool_start", { call: 1, tool: "get_weather", risk: "READ" });
    expect(button("Tastatur")).toBeDefined();
    expect(container.querySelector(".caption")).not.toBeNull();
    expect(container.querySelector(".activity")).not.toBeNull();
    expect(container.querySelector(".hud.mac")).toBeNull();
  });

  it("an: nur Gehirn, Status, Rückfragen und Not-Aus; kein Gespräch, keine Kacheln, kein Antworttext", async () => {
    useSettings({ mac: true, view: "voll" });
    await render();
    act(() => transport.connection(true));
    send("reminder", { text: "Hallo Master", zeitpunkt: "" });
    send("tool_start", { call: 1, tool: "get_weather", risk: "READ" });
    expect(container.querySelector(".hud.mac.brain")).not.toBeNull();
    expect(container.querySelector(".hud.full")).toBeNull();
    for (const part of [".chat", ".tiles", ".activity", ".caption", ".clock"]) {
      expect(container.querySelector(part), part).toBeNull();
    }
    expect(container.querySelector("button.keyboard")).toBeNull();
    expect(container.querySelector('[aria-label="Core verbunden"]')).not.toBeNull();
    expect(button("NOT-AUS")).toBeDefined();
  });

  it("an: eine Rückfrage erscheint und lässt sich beantworten", async () => {
    useSettings({ mac: true });
    await render();
    send("confirm", { id: "r1", tool: "create_event", preview: "Zahnarzt", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    expect(container.querySelector(".confirm")).not.toBeNull();
    const yes = [...container.querySelectorAll(".confirm button")][0] as HTMLButtonElement;
    await act(async () => yes.click());
    expect(transport.confirmed).toHaveLength(1);
  });

  it("an: der Not-Aus löst aus, und ein anstehender Termin holt keine Kacheln nach vorn", async () => {
    useSettings({ mac: true });
    await render();
    await act(async () => button("NOT-AUS").click());
    expect(transport.stops).toBe(1);
    expect(container.querySelector(".tiles")).toBeNull(); // der Zahnarzt-Termin liegt in 5 Minuten
  });

  it("im Einstellungsmenü ein- und ausschaltbar, die Wahl bleibt gespeichert", async () => {
    useSettings({});
    await render();
    const box = [...container.querySelectorAll(".settings input[type=checkbox]")].find((b) =>
      b.parentElement?.textContent?.includes("Mac-Ansicht"),
    ) as HTMLInputElement;
    expect(box.checked).toBe(false);
    await act(async () => box.click());
    expect(container.querySelector(".hud.mac")).not.toBeNull();
    expect(JSON.parse(localStorage.getItem("jarvis.hud.settings") ?? "{}").mac).toBe(true);
    await act(async () => box.click());
    expect(container.querySelector(".hud.mac")).toBeNull();
    expect(button("Tastatur")).toBeDefined();
  });
});
