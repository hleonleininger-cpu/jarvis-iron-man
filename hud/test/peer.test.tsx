// Anzeige vom PC (ADR-055): wessen Core das HUD zeigt und wann es getrennt ist, ist eindeutig.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { Peer, Transport } from "../src/api/transport";
import { App } from "../src/App";
import { initialState, reducer } from "../src/state";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let connect: (up: boolean, problem?: string, peer?: Peer) => void = () => {};
const transport: Transport = {
  subscribe(_onEvent, onConnection) {
    connect = onConnection;
    return () => {};
  },
  chat: async () => {},
  confirm: async () => true,
  stop: async () => true,
  tiles: async () => ({}),
};

let container: HTMLDivElement;
let root: Root;
const link = () => container.querySelector(".top .link")?.textContent;
const render = (view: "voll" | "gehirn") => {
  localStorage.setItem("jarvis.hud.settings", JSON.stringify({ view }));
  act(() => root.render(<App transport={transport} now={() => 1000} />));
};

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

describe("Anzeige vom PC", () => {
  it("nennt den PC, wenn verbunden, und sagt 'getrennt', wenn nicht", () => {
    render("voll");
    act(() => connect(true, undefined, "pc"));
    expect(link()).toBe("PC verbunden");
    act(() => connect(false, "Tailscale ist nicht verbunden.", "pc"));
    expect(link()).toBe("Getrennt vom PC. Tailscale ist nicht verbunden.");
    expect(container.textContent).toContain("KEINE VERBINDUNG");
  });

  it("zeigt das Getrennt auch in der Gehirn-Ansicht", () => {
    render("gehirn");
    act(() => connect(false, "Der Core ist nicht erreichbar.", "pc"));
    expect(link()).toContain("Getrennt vom PC.");
  });

  it("zeigt den Reisemodus in jeder Ansicht als getrennt", () => {
    for (const view of ["voll", "gehirn"] as const) {
      render(view);
      act(() => connect(true, undefined, "reise"));
      expect(link()).toBe("Getrennt, Reisemodus");
      // Nicht die Klasse, die die Gehirn-Ansicht ausblendet.
      expect(container.querySelector(".top .link-up")).toBeNull();
      act(() => connect(false, "Der Core ist nicht erreichbar.", "reise"));
      expect(link()).toBe("Getrennt, Reisemodus. Der Core ist nicht erreichbar.");
    }
  });

  it("bleibt ohne PC bei der bisherigen Anzeige", () => {
    render("voll");
    act(() => connect(true, undefined, "lokal"));
    expect(link()).toBe("Core verbunden");
    const down = reducer(initialState, { type: "connection", connected: false, problem: "Weg." });
    expect(down.problem).toBe("Weg.");
  });
});
