import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DesktopHandlers, Listener, Peer, Transport } from "../src/api/transport";
import { App } from "../src/App";
import { cloudPoints, flight, FLIGHT_SECONDS, litOf, TEAM_SPOTS } from "../src/kern";
import { HANDOVER_SECONDS, IGNITE_SECONDS, IN_SECONDS, OUT_SECONDS } from "../src/rakete";
import { DEFAULT_SETTINGS, loadSettings } from "../src/settings";
import { claimStart, START_SONG, startSong } from "../src/startmusik";
import { initialState, reducer, type HudState } from "../src/state";
import { TEAM } from "../src/team";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const device = vi.hoisted(() => ({ mac: false }));
vi.mock("../src/keys", async (original) => ({
  ...(await original<object>()),
  get IS_MAC() {
    return device.mac;
  },
}));

class FakeTransport implements Transport {
  listener: Listener = () => {};
  connection: (up: boolean, problem?: string, peer?: Peer) => void = () => {};
  chats: string[] = [];
  confirmed: [string, boolean][] = [];
  stops = 0;
  subscribe(onEvent: Listener, onConnection: (up: boolean, problem?: string, peer?: Peer) => void) {
    this.listener = onEvent;
    this.connection = onConnection;
    return () => {};
  }
  async chat(message: string) {
    this.chats.push(message);
  }
  async confirm(id: string, approve: boolean) {
    this.confirmed.push([id, approve]);
    return true;
  }
  async stop() {
    this.stops += 1;
    return true;
  }
  async tiles() {
    return {};
  }
  startSong?: () => Promise<{ status: string; text?: string } | null>;
  desktop?: (handlers: DesktopHandlers) => () => void;
}

let container: HTMLDivElement;
let root: Root;
let transport: FakeTransport;
let clock = 1000;

const store = (value: object) => localStorage.setItem("jarvis.hud.settings", JSON.stringify({ boot: false, ...value }));
const mount = () => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  transport = new FakeTransport();
  act(() => root.render(<App transport={transport} now={() => clock} />));
};
const unmount = () => {
  act(() => root.unmount());
  container.remove();
};
const connect = (up = true, peer?: Peer) => act(async () => transport.connection(up, undefined, peer));
const send = (event: string, data: Record<string, unknown>) => act(() => transport.listener({ event, data }));
const button = (text: string) =>
  [...container.querySelectorAll("button")].find((b) => b.textContent === text) as HTMLButtonElement;
const label = (name: string) => container.querySelector(`.kern-label[data-agent="${name}"]`);

beforeEach(() => {
  device.mac = false;
  clock = 1000;
  localStorage.clear();
  sessionStorage.clear();
});

describe("Kern-Ansicht: Einstellungen und Daten", () => {
  it("ist wählbar, Vorgabe bleibt die bisherige Ansicht", () => {
    expect(DEFAULT_SETTINGS.view).toBe("gehirn");
    expect(DEFAULT_SETTINGS.startMusic).toBe(true);
    store({ view: "kern", startMusic: false });
    expect(loadSettings()).toMatchObject({ view: "kern", startMusic: false });
  });

  it("stellt jeden Mitarbeiter einmal um den Kern, in fester Reihenfolge", () => {
    expect(TEAM_SPOTS.map((spot) => spot.name)).toEqual(TEAM.slice(1).map((agent) => agent.name));
  });

  it("zeichnet die Wolken reproduzierbar innerhalb der Einheitskugel", () => {
    const cloud = cloudPoints(3, 200);
    expect(cloud).toEqual(cloudPoints(3, 200));
    for (let i = 0; i < cloud.length; i += 3) {
      expect(Math.hypot(cloud[i]!, cloud[i + 1]!, cloud[i + 2]!)).toBeLessThanOrEqual(1.0001);
    }
  });

  it("lässt nur leuchten, wer wirklich arbeitet oder spricht", () => {
    const run = (events: [string, Record<string, unknown>][]): HudState =>
      events.reduce(
        (state, [event, data]) => reducer(state, { type: "server", event: { event, data }, now: 1000 }),
        reducer(initialState, { type: "connection", connected: true }),
      );
    expect(litOf(run([]), 1000)).toEqual({ jarvis: false, agent: null });
    expect(litOf(run([["thinking", { active: true }]]), 1000)).toEqual({ jarvis: true, agent: null });
    expect(litOf(run([["agent", { name: "Neon" }]]), 1000)).toEqual({ jarvis: false, agent: "Neon" });
    expect(litOf(run([["agent", { name: "Jarvis" }]]), 1000)).toEqual({ jarvis: true, agent: null });
    const gone = reducer(run([["agent", { name: "Neon" }]]), { type: "connection", connected: false });
    expect(litOf(gone, 1000)).toEqual({ jarvis: false, agent: null });
  });
});

describe("Kern-Ansicht im HUD", () => {
  beforeEach(() => {
    store({ view: "kern", startMusic: false });
    mount();
  });
  afterEach(unmount);

  it("zeigt Team, Eingabezeile und Not-Aus; ohne WebGL2 das ruhige Ersatzbild", async () => {
    await connect();
    for (const name of ["Astra", "Neon", "Qwen"]) expect(label(name)).not.toBeNull();
    expect(container.querySelector(".kern-fallback")).not.toBeNull();
    expect(container.querySelector(".chat input")).not.toBeNull();
    await act(async () => button("NOT-AUS").click());
    expect(transport.stops).toBe(1);
  });

  it("hebt den sprechenden Mitarbeiter hervor", async () => {
    await connect();
    send("agent", { name: "Astra", farbe: "violett" });
    expect(label("Astra")?.classList.contains("lit")).toBe(true);
    expect(label("Neon")?.classList.contains("lit")).toBe(false);
  });

  it("zeigt Rückfragen bedienbar und getrennt deutlich", async () => {
    await connect();
    send("confirm", { id: "r1", tool: "create_event", preview: "x", question: "Anlegen?", risk: "WRITE_REVERSIBLE" });
    await act(async () => button("Ja").click());
    expect(transport.confirmed).toEqual([["r1", true]]);
    await connect(false, "pc");
    expect(container.querySelector(".link-down")?.textContent).toContain("Getrennt vom PC");
  });
});

describe("Startmusik", () => {
  const visit = async (view: string, peer?: Peer, startMusic = true) => {
    store({ view, startMusic });
    mount();
    await connect(true, peer);
    const chats = [...transport.chats];
    return chats;
  };

  it("schickt beim ersten Öffnen den festen Satz über den normalen Chat, nur einmal", async () => {
    store({ view: "kern" });
    mount();
    expect(transport.chats).toEqual([]);
    await connect();
    expect(transport.chats).toEqual([START_SONG]);
    await connect(false);
    await connect();
    expect(transport.chats).toEqual([START_SONG]);
    unmount();
    expect(await visit("kern")).toEqual([]); // Neuladen derselben Programmsitzung
    unmount();
  });

  it("spielt nicht in anderen Ansichten, auch nicht später nach dem Neuladen", async () => {
    expect(await visit("gehirn")).toEqual([]);
    unmount();
    expect(await visit("kern")).toEqual([]);
    unmount();
  });

  it("ist abschaltbar", async () => {
    expect(await visit("kern", "lokal", false)).toEqual([]);
    unmount();
  });

  it("am Mac nennt der Satz den Mac, auch wenn das HUD den PC zeigt", async () => {
    device.mac = true;
    expect(await visit("kern", "pc")).toEqual([`${START_SONG} am Mac`]);
    unmount();
  });

  it("nennt am Mac immer den Mac und schickt von anderswo nichts an den PC", () => {
    expect(startSong(true, "lokal")).toBe(`${START_SONG} am Mac`);
    expect(startSong(true, "reise")).toBe(`${START_SONG} am Mac`);
    expect(startSong(false, "lokal")).toBe(START_SONG);
    expect(startSong(false, "pc")).toBeNull();
  });

  it("kommt nicht Stunden später, wenn der Core erst dann erreichbar ist", async () => {
    store({ view: "kern" });
    mount();
    clock += 10 * 60_000;
    await connect();
    expect(transport.chats).toEqual([]);
    unmount();
  });

  it("spielt nie, wenn sich der Start nicht merken lässt", () => {
    const locked = () => {
      throw new Error("gesperrt");
    };
    expect(claimStart({ getItem: locked, setItem: locked })).toBe(false);
  });
});

describe("Startlied ohne Rückfrage (nur am Mac, wenn der Core es freigibt)", () => {
  const start = async (answer: { status: string; text?: string } | null) => {
    device.mac = true;
    store({ view: "kern" });
    mount();
    let asked = 0;
    transport.startSong = async () => {
      asked += 1;
      return answer;
    };
    await connect(true, "pc");
    return asked;
  };

  it("nutzt die eigene Route und schickt dann keinen Satz", async () => {
    expect(await start({ status: "spielt" })).toBe(1);
    expect(transport.chats).toEqual([]);
    unmount();
  });

  it("fragt wie bisher über den Chat, wenn der Core es nicht freigibt", async () => {
    await start({ status: "aus" });
    expect(transport.chats).toEqual([`${START_SONG} am Mac`]);
    unmount();
  });

  it("sagt, warum nichts läuft, und versucht es nicht auf zweitem Weg", async () => {
    await start({ status: "fehler", text: "Spotify ist am Mac nicht offen." });
    expect(transport.chats).toEqual([]);
    expect(container.querySelector(".caption")?.textContent).toContain("nicht offen");
    unmount();
  });

  it("schickt ohne Antwort des Core nichts hinterher (es könnte schon laufen)", async () => {
    await start(null);
    expect(transport.chats).toEqual([]);
    unmount();
  });
});

describe("Anflug", () => {
  const stage = () => container.querySelector(".kern-stage");
  const flying = () => stage()?.classList.contains("fly") ?? false;
  const land = () => act(async () => void (await vi.advanceTimersByTimeAsync(3000)));

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("kommt von außen und landet am Platz, JARVIS zuerst", () => {
    for (let index = 0; index < 4; index++) {
      expect(flight(0, index)).toBe(0);
      expect(flight(FLIGHT_SECONDS, index)).toBe(1);
    }
    expect(flight(0.5, 0)).toBeGreaterThan(flight(0.5, 3));
    expect(FLIGHT_SECONDS).toBeGreaterThanOrEqual(2);
    expect(FLIGHT_SECONDS).toBeLessThanOrEqual(3);
  });

  it("fliegt beim Programmstart in der Kern-Ansicht, nicht beim Neuverbinden oder bei Ereignissen", async () => {
    store({ view: "kern" });
    mount();
    expect(flying()).toBe(true);
    await connect();
    await land();
    expect(flying()).toBe(false);
    await connect(false);
    await connect();
    send("state", { state: "HÖRT ZU" });
    expect(flying()).toBe(false);
    unmount();
    mount(); // neu geladen, derselbe Programmstart
    expect(flying()).toBe(false);
    unmount();
  });

  it("die Geste zeigt die Kern-Ansicht und fliegt, ohne die Einstellung zu ändern", async () => {
    store({ view: "gehirn" });
    mount();
    await connect();
    expect(stage()).toBeNull();
    send("geste", {});
    expect(flying()).toBe(true);
    expect(loadSettings().view).toBe("gehirn");
    await land();
    send("geste", {}); // dieselbe Geste über den zweiten Weg
    expect(flying()).toBe(false);
    clock += 60_000;
    send("geste", {});
    expect(flying()).toBe(true);
    unmount();
  });

  it("die Geste zeigt ohne PC die Kern-Ansicht und sagt ehrlich, dass er getrennt ist", async () => {
    store({ view: "gehirn" });
    mount();
    await act(async () => transport.connection(false, "Zeit abgelaufen.", "pc"));
    send("geste", {});
    expect(flying()).toBe(true);
    expect(container.textContent).toContain("Getrennt vom PC. Zeit abgelaufen.");
    expect(container.querySelector(".stop-button")).not.toBeNull();
    unmount();
  });

  it("Rückfrage, Not-Aus und Eingabe sind während des Flugs bedienbar", async () => {
    store({ view: "kern" });
    mount();
    await connect();
    send("confirm", { id: "a", tool: "create_event", preview: "Termin", question: "Eintragen?", risk: "WRITE_REVERSIBLE" });
    expect(flying()).toBe(true);
    expect(container.querySelector("form input, form textarea")).not.toBeNull();
    act(() => button("Nein").click());
    expect(transport.confirmed).toEqual([["a", false]]);
    act(() => (container.querySelector(".stop-button") as HTMLButtonElement).click());
    expect(transport.stops).toBe(1);
    unmount();
  });

  it("fliegt bei reduzierter Bewegung nicht", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") }));
    store({ view: "kern" });
    mount();
    expect(flying()).toBe(false);
    unmount();
    vi.unstubAllGlobals();
  });
});

describe("Rüstungsflug (PC zum Mac)", () => {
  let shell: DesktopHandlers;
  const figure = () => container.querySelector<SVGElement>(".flug");
  const stage = () => container.querySelector(".kern-stage")!;
  const wait = (seconds: number) => act(async () => void (await vi.advanceTimersByTimeAsync(seconds * 1000)));
  const gesture = () => act(() => shell.gesture?.());
  const open = (mac: boolean, settings: object = { view: "gehirn" }, marker = false) => {
    device.mac = mac;
    store(settings);
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    transport = new FakeTransport();
    transport.desktop = (handlers) => {
      shell = handlers;
      if (marker) handlers.gesture?.(); // ein neues HUD liest die Marke beim Start
      return () => {};
    };
    act(() => root.render(<App transport={transport} now={() => clock} />));
  };

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    unmount();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("die Zeiten passen: Schub nach etwa 1 s, der Mac wartet, bis der PC leer ist", () => {
    expect(IGNITE_SECONDS).toBe(1);
    expect(HANDOVER_SECONDS).toBeGreaterThanOrEqual(OUT_SECONDS);
    expect(HANDOVER_SECONDS).toBeLessThanOrEqual(5);
    expect(IN_SECONDS).toBeLessThanOrEqual(3);
  });

  it("am PC fliegt die Figur hinaus, danach steht das Bild ohne zweiten Anflug", async () => {
    open(false);
    await connect();
    gesture();
    expect(figure()?.classList.contains("flug-raus")).toBe(true);
    expect(stage().classList.contains("away")).toBe(true);
    await wait(OUT_SECONDS - 0.1);
    expect(figure()).not.toBeNull();
    await wait(0.2);
    expect(figure()).toBeNull();
    expect(stage().classList.contains("away")).toBe(false);
    expect(stage().classList.contains("fly")).toBe(false);
  });

  it("am PC fliegt sie auch, wenn das HUD gerade erst startet (statt des Start-Anflugs)", async () => {
    open(false, { view: "kern" }, true);
    expect(figure()?.classList.contains("flug-raus")).toBe(true);
    expect(stage().classList.contains("fly")).toBe(false);
  });

  it("die Geste überspringt die Startsequenz, damit der PC nicht nach dem Mac abfliegt", () => {
    open(false, { view: "kern", boot: true }, true);
    expect(container.querySelector(".boot")).toBeNull();
    expect(figure()?.classList.contains("flug-raus")).toBe(true);
  });

  it("am Mac wartet sie auf den PC, landet, und erst dann kommt das Team", async () => {
    open(true);
    await connect(true, "pc");
    gesture();
    expect(figure()?.classList.contains("flug-rein")).toBe(true);
    expect(figure()?.style.getPropertyValue("--warten")).toBe(`${HANDOVER_SECONDS}s`);
    expect(stage().classList.contains("away")).toBe(true);
    await wait(HANDOVER_SECONDS + IN_SECONDS - 0.1);
    expect(stage().classList.contains("away")).toBe(true);
    await wait(0.2);
    expect(figure()).toBeNull();
    expect(stage().classList.contains("away")).toBe(false);
    expect(stage().classList.contains("fly")).toBe(true);
    expect(stage().classList.contains("landed")).toBe(true); // der Kern ist schon da
    await wait(FLIGHT_SECONDS + 0.1);
    expect(stage().classList.contains("fly")).toBe(false);
  });

  it.each([
    ["PC getrennt", false, "pc" as Peer],
    ["Reisemodus", true, "reise" as Peer],
    ["nur der eigene Core", true, "lokal" as Peer],
  ])("am Mac ohne Warten: %s", async (_why, up, peer) => {
    open(true);
    await connect(up, peer);
    gesture();
    expect(figure()?.style.getPropertyValue("--warten")).toBe("0s");
  });

  it("nur einmal je Öffnen: die Meldung des PCs startet am Mac keinen zweiten Flug", async () => {
    open(true);
    await connect(true, "pc");
    gesture();
    await wait(10);
    clock += 120_000; // der PC ist erst jetzt wach
    send("geste", {});
    expect(figure()).toBeNull();
  });

  it("Rückfrage und Not-Aus bleiben während des Flugs bedienbar", async () => {
    open(true);
    await connect(true, "pc");
    gesture();
    send("confirm", { id: "a", tool: "create_event", preview: "Termin", question: "Eintragen?", risk: "WRITE_REVERSIBLE" });
    expect(figure()?.getAttribute("aria-hidden")).toBe("true");
    act(() => button("Nein").click());
    expect(transport.confirmed).toEqual([["a", false]]);
    act(() => (container.querySelector(".stop-button") as HTMLButtonElement).click());
    expect(transport.stops).toBe(1);
  });

  it("kein Flug bei reduzierter Bewegung", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") }));
    open(false);
    await connect();
    gesture();
    expect(figure()).toBeNull();
    expect(stage().classList.contains("away")).toBe(false);
  });

  it("kein Flug im Overlay", async () => {
    open(false);
    await connect();
    act(() => shell.overlay(true));
    gesture();
    expect(figure()).toBeNull();
  });
});
