// Direct3D rechnet pow(x, y) als exp(y * log(x)): schon x = -0,000001 (Kantenglättung, Rundung) ergibt
// NaN, das Leuchten verteilt es über das ganze Bild. Software-Rendering zeigt den Fehler nicht.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const files = readdirSync("src", { recursive: true }).filter((name) => /\.tsx?$/.test(name));
const sources = files.map((name) => [name, readFileSync(join("src", name), "utf8")]);

describe("Shader: keine ungültigen Werte", () => {
  it.each(sources)("%s: pow, sqrt und log nur mit max(..., 0.0)", (_name, source) => {
    const calls = [...source.matchAll(/(?<![\w.])(?:pow|sqrt|log|inversesqrt)\((?!max\()[^\n]{0,40}/g)].map((found) => found[0]);
    expect(calls).toEqual([]);
  });

  it("Leuchthof und Schlussbild nehmen jeden Bildpunkt nur geprüft", () => {
    const source = readFileSync("src/introWorld.ts", "utf8");
    const reads = [...source.matchAll(/(\w+\(|= ?)texture2D\(tDiffuse/g)].map((found) => found[1]);
    expect(reads.length).toBeGreaterThanOrEqual(3);
    expect(new Set(reads)).toEqual(new Set(["clean("]));
    expect(source).toContain("c.r > 0.0 ? min(c.r,"); // NaN > 0 ist falsch, Unendlich wird begrenzt
  });
});
