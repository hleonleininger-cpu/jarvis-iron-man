import { describe, expect, it } from "vitest";
import { keys } from "../src/keys";

describe("Tastennamen", () => {
  it("bleiben unter Windows und werden auf dem Mac zu ⌃⌥", () => {
    expect(keys("aus mit Strg+Alt+S", false)).toBe("aus mit Strg+Alt+S");
    expect(keys("aus mit Strg+Alt+S", true)).toBe("aus mit ⌃⌥S");
    expect(keys("Not-Aus (Strg+.)", true)).toBe("Not-Aus (⌃.)");
  });
});
