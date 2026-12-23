// Schwebende Kugel (M17.11): im Overlay mit der Maus verschiebbar, die Stelle bleibt.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { FloatingBall } from "../src/components/FloatingBall";
import { BALL, clampSpot, defaultSpot, loadSpot, type HitRect } from "../src/floating";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const view = { width: 1440, height: 900 };
let container: HTMLDivElement;
let root: Root;
let reported: HitRect[];

beforeEach(() => {
  localStorage.clear();
  Object.defineProperty(window, "innerWidth", { value: view.width, configurable: true });
  Object.defineProperty(window, "innerHeight", { value: view.height, configurable: true });
  reported = [];
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const ball = () => container.firstElementChild as HTMLDivElement;
const render = (active: boolean) =>
  act(() => root.render(<FloatingBall active={active} report={(rect) => reported.push(rect)}>Kugel</FloatingBall>));
const pointer = (type: string, x: number, y: number) =>
  act(() => {
    ball().dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0 }));
  });

describe("Stelle der Kugel", () => {
  it("steht anfangs unten rechts und bleibt immer im Bild", () => {
    expect(defaultSpot(view)).toEqual({ x: view.width - BALL - 24, y: view.height - BALL - 56 });
    expect(clampSpot({ x: -50, y: 5000 }, view)).toEqual({ x: 0, y: view.height - BALL });
  });

  it("nimmt unbrauchbar Gespeichertes nicht", () => {
    localStorage.setItem("jarvis.hud.ball", '{"x":"links"}');
    expect(loadSpot()).toBeNull();
  });
});

describe("Kugel im Overlay", () => {
  it("meldet, wo sie Klicks braucht", () => {
    render(true);
    const spot = defaultSpot(view);
    expect(ball().style.left).toBe(`${spot.x}px`);
    expect(reported.at(-1)).toEqual({ x: spot.x, y: spot.y, width: BALL, height: BALL });
  });

  it("lässt sich ziehen; währenddessen zählt das ganze Fenster, danach bleibt die neue Stelle", () => {
    render(true);
    const spot = defaultSpot(view);
    pointer("pointerdown", spot.x + 10, spot.y + 20);
    expect(reported.at(-1)).toEqual({ x: 0, y: 0, ...view });
    pointer("pointermove", 110, 220);
    expect([ball().style.left, ball().style.top]).toEqual(["100px", "200px"]);
    pointer("pointerup", 110, 220);
    expect(reported.at(-1)).toEqual({ x: 100, y: 200, width: BALL, height: BALL });
    expect(loadSpot()).toEqual({ x: 100, y: 200 });
  });

  it("bewegt sich ohne gedrückte Maustaste nicht", () => {
    render(true);
    const before = ball().style.left;
    pointer("pointermove", 5, 5);
    expect(ball().style.left).toBe(before);
  });

  it("ist außerhalb des Overlays nur eine Hülle ohne eigene Stelle", () => {
    render(false);
    expect(ball().getAttribute("style")).toBeNull();
    pointer("pointerdown", 10, 10);
    pointer("pointermove", 300, 300);
    expect(ball().getAttribute("style")).toBeNull();
    expect(reported).toEqual([]);
  });
});
