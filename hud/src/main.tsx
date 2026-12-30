import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createTauriTransport, isDesktop } from "./api/tauri";
import { createDemoTransport } from "./api/demo";
import { createFetchTransport } from "./api/transport";
import { App } from "./App";
import { FlugProbe } from "./components/FlugProbe";
import { IS_MAC } from "./keys";
import "./theme/hud.css";
import "./theme/ultron.css";
import "./theme/kern.css";

if (IS_MAC) document.documentElement.classList.add("mac");

// `?demo` zeigt den Kern mit erfundenen Zuständen, ohne Core (zum Vorführen).
// `?demo=flug&seite=pc` (oder `mac`) spielt nur die Öffnungs-Sequenz und zeigt Bildrate und Fehler.
const query = new URLSearchParams(globalThis.location?.search);
const demo = !isDesktop() && query.has("demo");
const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      {demo && query.get("demo") === "flug" ? <FlugProbe seite={query.get("seite") === "pc" ? "pc" : "mac"} /> : <App transport={demo ? createDemoTransport() : isDesktop() ? createTauriTransport() : createFetchTransport()} />}
    </StrictMode>,
  );
}
