// Stelle der schwebenden Kugel (M17.11): in CSS-Pixeln im Overlay-Fenster, in dieser App gespeichert.

export const BALL = 260; // Kantenlänge wie .floating-ball in ultron.css
const KEY = "jarvis.hud.ball";

export interface Spot {
  x: number;
  y: number;
}
export interface Size {
  width: number;
  height: number;
}
/** Bereich, in dem das sonst durchklickbare Overlay-Fenster die Maus annimmt. */
export type HitRect = Spot & Size;

export const defaultSpot = (view: Size): Spot => clampSpot({ x: view.width - BALL - 24, y: view.height - BALL - 56 }, view);

export const clampSpot = (spot: Spot, view: Size): Spot => ({
  x: Math.round(Math.min(Math.max(spot.x, 0), Math.max(view.width - BALL, 0))),
  y: Math.round(Math.min(Math.max(spot.y, 0), Math.max(view.height - BALL, 0))),
});

export function loadSpot(storage: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): Spot | null {
  try {
    const raw = JSON.parse(storage?.getItem(KEY) ?? "null") as Partial<Spot> | null;
    return Number.isFinite(raw?.x) && Number.isFinite(raw?.y) ? { x: raw!.x!, y: raw!.y! } : null;
  } catch {
    return null;
  }
}

export function saveSpot(spot: Spot, storage: Pick<Storage, "setItem"> | undefined = globalThis.localStorage): void {
  try {
    storage?.setItem(KEY, JSON.stringify(spot));
  } catch {
    // gesperrter Speicher: die Stelle gilt nur bis zum Schließen
  }
}
