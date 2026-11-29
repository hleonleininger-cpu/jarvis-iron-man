import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import { blocks, Markdown } from "../src/components/Markdown";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function render(element: React.ReactElement) {
  const container = document.createElement("div");
  act(() => createRoot(container).render(element));
  return { container };
}

describe("Markdown im Gespräch", () => {
  it("fett, kursiv, Code und Zeilenumbrüche werden Elemente", () => {
    const { container } = render(<Markdown text={"Das ist **wichtig** und *leise*.\nZweite Zeile mit `code`."} />);
    expect(container.querySelector("strong")?.textContent).toBe("wichtig");
    expect(container.querySelector("em")?.textContent).toBe("leise");
    expect(container.querySelector("code")?.textContent).toBe("code");
    expect(container.querySelectorAll("br")).toHaveLength(1);
    expect(container.textContent).not.toContain("*");
  });

  it("Listen mit -, * und Nummern", () => {
    expect(blocks("Liste:\n- eins\n* zwei\n\n1. erst\n2. dann")).toEqual([
      { kind: "text", lines: ["Liste:"] },
      { kind: "ul", items: ["eins", "zwei"] },
      { kind: "ol", items: ["erst", "dann"] },
    ]);
    const { container } = render(<Markdown text={"- **A**: 1\n- B"} />);
    expect(container.querySelectorAll("ul > li")).toHaveLength(2);
    expect(container.querySelector("li strong")?.textContent).toBe("A");
  });

  it("HTML und Links bleiben reiner Text", () => {
    const evil = '<img src=x onerror="alert(1)"> [klick](javascript:alert(1)) <script>x</script>';
    const { container } = render(<Markdown text={evil} />);
    expect(container.querySelector("img, script, a")).toBeNull();
    expect(container.textContent).toBe(evil);
  });

  it("offene Sterne (Antwort läuft noch) bleiben stehen", () => {
    const { container } = render(<Markdown text={"Das ist **wich"} />);
    expect(container.textContent).toBe("Das ist **wich");
  });
});
