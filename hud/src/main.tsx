import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createTauriTransport, isDesktop } from "./api/tauri";
import { createDemoTransport } from "./api/demo";
import { createFetchTransport } from "./api/transport";
import { App } from "./App";
import { IS_MAC } from "./keys";
import "./theme/hud.css";
import "./theme/ultron.css";
import "./theme/kern.css";

if (IS_MAC) document.documentElement.classList.add("mac");

// `?demo` zeigt den Kern mit erfundenen Zuständen, ohne Core (zum Vorführen).
const demo = !isDesktop() && new URLSearchParams(globalThis.location?.search).has("demo");
const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App transport={demo ? createDemoTransport() : isDesktop() ? createTauriTransport() : createFetchTransport()} />
    </StrictMode>,
  );
}
