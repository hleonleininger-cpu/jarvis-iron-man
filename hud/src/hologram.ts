// Hilfen für die 3D-Ansicht (M3.10, M17.11), ohne WebGL: rein und testbar.

export type ThreeD = "auto" | "an" | "aus";

/** 3D außer ausgeschaltet. Kleine Rechner zeichnen weniger Staub statt gar keinen (components/Orb.tsx). */
export function wants3d(setting: ThreeD): boolean {
  return setting !== "aus";
}
