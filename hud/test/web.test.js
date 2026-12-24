// Web-Client des Core (core/src/jarvis_core/api/web/app.js), wie ihn das iPhone lädt.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { runInThisContext } from "node:vm";
import { afterEach, expect, test, vi } from "vitest";

const WEB = resolve(__dirname, "../../core/src/jarvis_core/api/web");
const html = readFileSync(`${WEB}/index.html`, "utf-8");
const script = readFileSync(`${WEB}/app.js`, "utf-8");

const flush = () => new Promise((done) => setTimeout(done, 0));

afterEach(() => vi.unstubAllGlobals());

test("Rückfrage lässt sich nach einem Netzabbruch noch beantworten", async () => {
  const page = new DOMParser().parseFromString(html, "text/html");
  document.body.append(...page.body.childNodes);
  const confirm = { id: "r1", tool: "x", preview: "Notiz löschen", question: "Löschen?" };
  let online = false;
  const asked = [];
  vi.stubGlobal("fetch", async (path) => {
    if (path === "/v1/events") {
      const text = `event: confirm\ndata: ${JSON.stringify(confirm)}\n\n`;
      return new Response(new ReadableStream({ start: (c) => c.enqueue(new TextEncoder().encode(text)) }));
    }
    if (path.startsWith("/v1/confirm/")) {
      asked.push(path);
      if (!online) throw new TypeError("Load failed");
      return new Response("{}");
    }
    return new Response(JSON.stringify({ model: "m" }));
  });
  runInThisContext(script);
  await vi.waitFor(() => expect(document.querySelector(".confirm button.yes")).not.toBeNull());
  const yes = document.querySelector(".confirm button.yes");

  yes.click();
  await flush();
  expect(yes.disabled).toBe(false);

  online = true;
  yes.click();
  await flush();
  expect(asked).toHaveLength(2);
  expect(yes.textContent).toBe("Ja ✓");
});
