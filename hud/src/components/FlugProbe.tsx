import { useEffect, useMemo, useState } from "react";
import { createDemoTransport } from "../api/demo";
import type { Transport } from "../api/transport";
import { App } from "../App";
import type { IntroReport } from "../intro";

const GESTURE_MS = 600;
const SOUND_MS = 1800; // so spät "klingt" hier das Lied, wie am Gerät gemessen

/** Demo-Core, der nur die Geste und den Tonbeginn meldet. */
function flightTransport(seite: "pc" | "mac", onReport: (report: IntroReport) => void): Transport {
  return {
    ...createDemoTransport(),
    fassung: seite === "pc" ? "senden" : "allein",
    report: onReport,
    subscribe(onEvent, onConnection) {
      onConnection(true);
      onEvent({ event: "snapshot", data: { profile: { name: "M" } } });
      const timers = [
        setTimeout(() => onEvent({ event: "geste", data: {} }), GESTURE_MS),
        setTimeout(() => onEvent({ event: "takt", data: { vor_ms: 0 } }), GESTURE_MS + SOUND_MS),
      ];
      return () => timers.forEach(clearTimeout);
    },
  };
}

function graphics(): string {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl2");
  const info = gl?.getExtension("WEBGL_debug_renderer_info");
  const name = gl ? String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : "kein WebGL2";
  gl?.getExtension("WEBGL_lose_context")?.loseContext();
  return name;
}

/** Prüfstand (`?demo=flug&seite=pc|mac`): die Sequenz ohne Core, danach steht das Ergebnis da. */
export function FlugProbe({ seite }: { seite: "pc" | "mac" }) {
  const [report, setReport] = useState<IntroReport | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const transport = useMemo(() => flightTransport(seite, setReport), [seite]);
  const card = useMemo(() => graphics(), []);
  useEffect(() => {
    const failed = (event: ErrorEvent) => setProblems((old) => [...old, event.message].slice(-5));
    globalThis.addEventListener("error", failed);
    return () => globalThis.removeEventListener("error", failed);
  }, []);
  return (
    <>
      <App transport={transport} />
      {report || problems.length ? (
        <pre className="flug-probe">
          {[
            `Grafik: ${card}`,
            ...(report ? Object.entries(report).map(([name, value]) => `${name}: ${value === "" ? "keiner" : value}`) : []),
            ...problems.map((text) => `Fehler: ${text}`),
            "Neu laden spielt sie noch einmal.",
          ].join("\n")}
        </pre>
      ) : null}
    </>
  );
}
