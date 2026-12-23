import { useEffect, useRef } from "react";
import { Brain, brainMotion } from "../brain";
import { accentFor, orbStateOf, type Scheme } from "../orb";
import type { Ring } from "../state";

interface Props {
  ring: Ring;
  scheme: Scheme;
  /** Ohne WebGL2: zurück zum flachen Ring. */
  onFail: () => void;
}

/** Das Gehirn (M17.11), gesteuert vom Zustand von JARVIS. */
export default function Orb({ ring, scheme, onFail }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live = useRef({ ring, scheme });
  useEffect(() => {
    live.current = { ring, scheme };
  }, [ring, scheme]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const brain = Brain.create(canvas);
    if (!brain) {
      onFail();
      return;
    }
    const lost = () => onFail();
    canvas.addEventListener("webglcontextlost", lost);
    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const started = performance.now();
    let frame = 0;
    let last = started;
    let before: Ring = live.current.ring;
    let wakeAt = -Infinity;
    let doneAt = -Infinity;
    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      const { ring: current, scheme: colors } = live.current;
      const calm = current !== "speaking";
      if (time - last < (still ? 250 : calm ? 30 : 0) || document.hidden) return;
      const dt = Math.min(0.1, (time - last) / 1000);
      last = time;
      if (current !== before) {
        if (current === "listening" && (before === "idle" || before === "sleep")) wakeAt = time;
        if (current === "idle" && (before === "speaking" || before === "executing" || before === "thinking")) doneAt = time;
        before = current;
      }
      const size = Math.round((canvas.clientWidth || 480) * Math.min(globalThis.devicePixelRatio || 1, 1.5));
      if (canvas.width !== size) canvas.width = canvas.height = size;
      const t = (time - started) / 1000;
      // Die Stimme von JARVIS meldet keinen Pegel: beim Sprechen pulsiert das Gehirn im Silbentakt.
      const voice = current === "speaking" ? 0.35 + 0.65 * Math.abs(Math.sin(t * 9.4) * Math.sin(t * 2.3 + 1)) : 0;
      brain.render({
        t,
        dt: still ? 0 : dt,
        motion: brainMotion(orbStateOf(current, time - wakeAt, time - doneAt)),
        voice,
        accent: accentFor(colors, current, t),
      });
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      canvas.removeEventListener("webglcontextlost", lost);
      brain.dispose();
      // Den Grafik-Kontext erst freigeben, wenn die Fläche wirklich weg ist (nicht beim Neustart des Effekts).
      queueMicrotask(() => {
        if (!canvas.isConnected) canvas.getContext("webgl2")?.getExtension("WEBGL_lose_context")?.loseContext();
      });
    };
  }, [onFail]);

  return (
    <div className={`orb orb-${scheme}`} aria-hidden="true">
      <canvas ref={canvasRef} />
    </div>
  );
}
