// Das Gesicht (M17.11): eine Büste ohne Gesichtszüge als Punktwolke, selbst gerechnet (kein fremdes Modell).
// Rein und testbar; gezeichnet wird in components/Head.tsx.

/** Umriss von oben nach unten: Höhe, halbe Breite, halbe Tiefe. */
const PROFILE: ReadonlyArray<readonly [number, number, number]> = [
  [1.25, 0.02, 0.02],
  [1.19, 0.24, 0.3],
  [1.04, 0.41, 0.49],
  [0.82, 0.5, 0.58],
  [0.56, 0.52, 0.58],
  [0.3, 0.49, 0.54],
  [0.08, 0.43, 0.49],
  [-0.08, 0.34, 0.43],
  [-0.2, 0.25, 0.34],
  [-0.3, 0.26, 0.28],
  [-0.55, 0.27, 0.27],
  [-0.7, 0.34, 0.29],
  [-0.86, 0.58, 0.32],
  [-1.02, 0.98, 0.4],
  [-1.18, 1.22, 0.45],
  [-1.4, 1.33, 0.48],
  [-1.65, 1.37, 0.49],
];
const ROW = 0.027; // Zeilenabstand: die waagrechten Linien sind Absicht (Hologramm)
const DENSITY = 44; // Punkte je Längeneinheit Umfang

function section(y: number): [number, number] {
  for (let i = 1; i < PROFILE.length; i += 1) {
    const [y1, a1, b1] = PROFILE[i]!;
    if (y >= y1) {
      const [y0, a0, b0] = PROFILE[i - 1]!;
      const part = (y0 - y) / (y0 - y1);
      return [a0 + (a1 - a0) * part, b0 + (b1 - b0) * part];
    }
  }
  const last = PROFILE[PROFILE.length - 1]!;
  return [last[1], last[2]];
}

const bump = (value: number, center: number, width: number) => Math.exp(-(((value - center) / width) ** 2));

/** Angedeutete Züge: Braue, Augenhöhlen, Nase, Mund, Kinn. `x` seitlich, `y` Höhe; Ergebnis: Vorschub nach vorn. */
export function relief(x: number, y: number): number {
  const eye = bump(Math.abs(x), 0.19, 0.09) * bump(y, 0.43, 0.07);
  const brow = bump(y, 0.57, 0.05) * bump(x, 0, 0.3);
  const nose = bump(x, 0, 0.055) * (bump(y, 0.26, 0.11) + 0.5 * bump(y, 0.4, 0.1));
  const mouth = bump(x, 0, 0.14) * (bump(y, 0.05, 0.025) - bump(y, 0.005, 0.018));
  const chin = bump(x, 0, 0.16) * bump(y, -0.13, 0.07);
  return 0.07 * brow - 0.11 * eye + 0.17 * nose + 0.05 * mouth + 0.08 * chin;
}

/** Licht von oben auf die Züge: heller, wo die Fläche nach oben zeigt, dunkler darunter. */
export function shade(x: number, y: number): number {
  const e = 0.012;
  const dx = (relief(x + e, y) - relief(x - e, y)) / (2 * e);
  const dy = (relief(x, y + e) - relief(x, y - e)) / (2 * e);
  return (0.66 - 0.75 * dy) / Math.hypot(dx, dy, 1) - 0.66;
}

/** Punkte der Büste (x, y, z), links und rechts gleich. */
export function headPoints(): Float32Array {
  const points: number[] = [];
  for (let y = 1.24; y >= -1.65; y -= ROW) {
    const [a, b] = section(y);
    // Umfang der Ellipse (Näherung); gerade Anzahl hält die Büste spiegelgleich
    const around = Math.PI * (3 * (a + b) - Math.sqrt((3 * a + b) * (a + 3 * b)));
    const count = Math.max(8, 2 * Math.round((around * DENSITY) / 2));
    const power = y < -0.8 ? 0.82 : 1; // Schultern kantiger als der Kopf
    for (let i = 0; i < count; i += 1) {
      const angle = ((i + 0.5) / count) * Math.PI * 2 - Math.PI;
      const sin = Math.sin(angle);
      const cos = Math.cos(angle);
      const ear = 1 + 0.13 * bump(y, 0.34, 0.11) * bump(cos, 0, 0.22);
      const x = a * ear * Math.sign(sin) * Math.abs(sin) ** power;
      let z = b * Math.sign(cos) * Math.abs(cos) ** power;
      if (cos > 0) z += relief(x, y) * cos + 0.07 * bump(y, 0.05, 0.3) * cos; // Gesichtsfläche steht leicht vor
      points.push(x, y, z);
    }
  }
  return new Float32Array(points);
}
