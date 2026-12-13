import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createTauriTransport, isDesktop } from "./api/tauri";
import { createFetchTransport } from "./api/transport";
import { App } from "./App";
import { IS_MAC } from "./keys";
import "./theme/hud.css";

if (IS_MAC) document.documentElement.classList.add("mac");

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <App transport={isDesktop() ? createTauriTransport() : createFetchTransport()} />
    </StrictMode>,
  );
}
