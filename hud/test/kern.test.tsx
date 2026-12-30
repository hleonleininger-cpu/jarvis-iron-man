import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DesktopHandlers, Listener, Peer, Transport } from "../src/api/transport";
import { App } from "../src/App";
import { ARRIVE_AT, cameraAt, DECIDE_AT, IMPACT_AT, INTRO_SECONDS, reveal, SEND_AT, swarmCount, VARIANTS } from "../src/intro";
import { cloudPoints, litOf, TEAM_SPOTS } from "../src/kern";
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

describe("Intro: Zeitachse", () => {
  it("landet in jeder Variante exakt nach 6 Sekunden, alles am Platz", () => {
    expect(INTRO_SECONDS).toBe(6);
    for (const variant of VARIANTS) {
      const end = reveal(variant, INTRO_SECONDS);
      expect([end.core, end.orbits, end.stars, ...end.team, ...end.links]).toEqual(Array(9).fill(1));
      expect(reveal(variant, INTRO_SECONDS - 0.4).core).toBeGreaterThan(0.5);
      expect(cameraAt(INTRO_SECONDS)).toEqual({ distance: 1, yaw: 0, pitch: 0 });
    }
  });

  it("wächst nur, erst der Kern, dann die Agenten nacheinander", () => {
    for (const variant of VARIANTS) {
      let before = reveal(variant, 0);
      expect([before.core, ...before.team]).toEqual([0, 0, 0, 0]);
      for (let t = 0.1; t <= INTRO_SECONDS; t += 0.1) {
        const now = reveal(variant, t);
        expect(now.core).toBeGreaterThanOrEqual(before.core);
        now.team.forEach((value, i) => {
          expect(value).toBeGreaterThanOrEqual(before.team[i]!);
          expect(value).toBeLessThanOrEqual(now.core);
          if (i) expect(value).toBeLessThanOrEqual(now.team[i - 1]!);
        });
        before = now;
      }
    }
  });

  it("der PC schickt den Impuls, bevor er am Mac ankommt; dort steht der Kern erst nach dem Einschlag", () => {
    expect(DECIDE_AT).toBeLessThan(SEND_AT);
    expect(SEND_AT).toBeLessThan(ARRIVE_AT);
    expect(ARRIVE_AT).toBeLessThan(IMPACT_AT);
    expect(reveal("empfangen", IMPACT_AT).core).toBe(0);
  });

  it("begrenzt die Partikel, am MacBook Air weniger", () => {
    expect(swarmCount(true)).toBeLessThan(swarmCount(false));
    expect(swarmCount(false)).toBeLessThanOrEqual(12_000);
  });
});

const stage = () => container.querySelector<HTMLElement>(".kern-stage");
const intro = () => stage()?.dataset.intro ?? null;
const wait = (seconds: number) => act(async () => void (await vi.advanceTimersByTimeAsync(seconds * 1000)));

describe("Intro im Browser", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("spielt beim Programmstart in der Kern-Ansicht, nicht beim Neuverbinden oder bei Ereignissen", async () => {
    store({ view: "kern" });
    mount();
    expect(intro()).toBe("allein");
    await connect();
    await wait(INTRO_SECONDS);
    expect(intro()).toBeNull();
    await connect(false);
    await connect();
    send("state", { state: "HÖRT ZU" });
    expect(intro()).toBeNull();
    unmount();
    mount(); // neu geladen, derselbe Programmstart
    expect(intro()).toBeNull();
    unmount();
  });

  it("die Geste zeigt die Kern-Ansicht, ohne die Einstellung zu ändern, und zählt nur einmal", async () => {
    store({ view: "gehirn" });
    mount();
    await connect();
    expect(stage()).toBeNull();
    send("geste", {});
    expect(intro()).toBe("allein");
    expect(loadSettings().view).toBe("gehirn");
    await wait(INTRO_SECONDS);
    send("geste", {}); // dieselbe Geste über den zweiten Weg
    expect(intro()).toBeNull();
    clock += 60_000;
    send("geste", {});
    expect(intro()).toBe("allein");
    unmount();
  });

  it("die Geste zeigt ohne PC die Kern-Ansicht und sagt ehrlich, dass er getrennt ist", async () => {
    store({ view: "gehirn" });
    mount();
    await act(async () => transport.connection(false, "Zeit abgelaufen.", "pc"));
    send("geste", {});
    expect(intro()).toBe("allein");
    expect(container.textContent).toContain("Getrennt vom PC. Zeit abgelaufen.");
    expect(container.querySelector(".stop-button")).not.toBeNull();
    unmount();
  });

  it("ohne WebGL2 läuft das ruhige Ersatzbild, ebenfalls 6 Sekunden", async () => {
    store({ view: "kern" });
    mount();
    expect(stage()!.classList.contains("intro")).toBe(true);
    expect(container.querySelector(".kern-fallback")).not.toBeNull();
    expect(container.querySelector("canvas")).toBeNull();
    await wait(INTRO_SECONDS);
    expect(stage()!.classList.contains("intro")).toBe(false);
    unmount();
  });

  it("spielt bei reduzierter Bewegung nicht", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") }));
    store({ view: "kern" });
    mount();
    expect(intro()).toBeNull();
    unmount();
  });
});

describe("Intro in der Desktop-App (PC zum Mac)", () => {
  let shell: DesktopHandlers;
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

  it("am PC spielt ab der Geste die Sende-Sequenz, auch wenn das HUD gerade erst startet", () => {
    open(false, { view: "kern", boot: true }, true);
    expect(container.querySelector(".boot")).toBeNull();
    expect(intro()).toBe("senden");
  });

  it.each([
    ["PC verbunden", true, "pc" as Peer, "empfangen"],
    ["PC getrennt", false, "pc" as Peer, "allein"],
    ["Reisemodus", true, "reise" as Peer, "allein"],
    ["nur der eigene Core", true, "lokal" as Peer, "allein"],
  ])("am Mac: %s, gelandet exakt nach 6 Sekunden", async (_why, up, peer, variant) => {
    open(true);
    await connect(up, peer);
    gesture();
    await wait(DECIDE_AT);
    expect(intro()).toBe(variant);
    await wait(INTRO_SECONDS - DECIDE_AT - 0.01);
    expect(intro()).toBe(variant);
    await wait(0.02);
    expect(intro()).toBeNull();
  });

  it("zählt am Mac eine Verbindung, die kurz nach dem Start zustande kommt", async () => {
    open(true, { view: "gehirn" }, true);
    expect(intro()).toBe("offen");
    await connect(true, "pc");
    await wait(DECIDE_AT);
    expect(intro()).toBe("empfangen");
  });

  it("nur einmal je Öffnen: die Meldung des PCs startet am Mac keine zweite Sequenz", async () => {
    open(true);
    await connect(true, "pc");
    gesture();
    await wait(10);
    clock += 120_000; // der PC ist erst jetzt wach
    send("geste", {});
    expect(intro()).toBeNull();
  });

  it("Rückfrage, Not-Aus und Eingabe bleiben währenddessen bedienbar", async () => {
    open(false);
    await connect();
    gesture();
    send("confirm", { id: "a", tool: "create_event", preview: "Termin", question: "Eintragen?", risk: "WRITE_REVERSIBLE" });
    expect(intro()).toBe("senden");
    expect(container.querySelector(".kern-art")?.getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector("form input, form textarea")).not.toBeNull();
    act(() => button("Nein").click());
    expect(transport.confirmed).toEqual([["a", false]]);
    act(() => (container.querySelector(".stop-button") as HTMLButtonElement).click());
    expect(transport.stops).toBe(1);
  });

  it("keine Sequenz bei reduzierter Bewegung", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduced-motion") }));
    open(false);
    await connect();
    gesture();
    expect(intro()).toBeNull();
  });

  it("keine Sequenz im Overlay, und das Overlay beendet eine laufende", async () => {
    open(false);
    await connect();
    gesture();
    act(() => shell.overlay(true));
    act(() => shell.overlay(false));
    expect(intro()).toBeNull();
    clock += 60_000;
    act(() => shell.overlay(true));
    gesture();
    act(() => shell.overlay(false));
    expect(intro()).toBeNull();
  });
});
