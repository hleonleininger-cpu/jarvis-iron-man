import { useEffect, useRef } from "react";
import { accentFor, levelStrength, orbStateOf, type Scheme } from "../orb";
import type { Ring } from "../state";
import { NeuralOrb } from "../ultron/neuralOrb";
import { OrbParams, type OrbState } from "../ultron/orbStates";

interface Props {
  ring: Ring;
  scheme: Scheme;
  /** Aktueller Pegel des Sprachclients (0..7) mit Zeitpunkt, oder null. */
  level: { value: number; at: number } | null;
  /** Hardware-Profil des Core: kleine Rechner zeichnen weniger Staub. */
  profile?: string | null;
  now?: () => number;
  /** Ohne WebGL2: zurück zum flachen Ring. */
  onFail: () => void;
}

/** Skalenringe um die Kugel (Aufbau nach Open Ultron, siehe hud/NOTICE). */
function Rings() {
  return (
    <svg viewBox="0 0 400 400" className="orb-rings" aria-hidden="true">
      <g className="r1">
        <circle cx="200" cy="200" r="192" strokeWidth="9" strokeDasharray="1.4 5.3" opacity=".55" />
      </g>
      <g className="r1">
        <circle cx="200" cy="200" r="192" strokeWidth="16" strokeDasharray="2.5 98" />
      </g>
      <g className="r2">
        <circle cx="200" cy="200" r="172" strokeWidth="2.5" strokeDasharray="290 70" />
      </g>
      <g className="r3">
        <circle cx="200" cy="200" r="156" strokeWidth="7" strokeDasharray="38 13" opacity=".3" />
      </g>
      <g className="r4">
        <circle cx="200" cy="200" r="140" strokeWidth="1.5" strokeDasharray="210 230" />
      </g>
      <g className="r5">
        <circle cx="200" cy="200" r="124" strokeWidth="3" strokeDasharray="60 120" opacity=".8" />
      </g>
      <circle cx="200" cy="200" r="112" strokeWidth="1" opacity=".5" />
    </svg>
  );
}

/** Der Kern (M17.11): die Staubkugel aus Open Ultron, gesteuert vom Zustand von JARVIS. */
export default function Orb({ ring, scheme, level, profile = null, now = Date.now, onFail }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const live = useRef({ ring, scheme, level });
  useEffect(() => {
    live.current = { ring, scheme, level };
  }, [ring, scheme, level]);
  const grains = profile === "M" || profile === "L" ? 96_000 : 48_000;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const orb = NeuralOrb.create(canvas, grains);
    if (!orb) {
      onFail();
      return;
    }
    const lost = () => onFail();
    canvas.addEventListener("webglcontextlost", lost);
    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const params = new OrbParams();
    const started = performance.now();
    let frame = 0;
    let last = started;
    let before: Ring = live.current.ring;
    let state: OrbState = "idle";
    let since = started;
    let wakeAt = -Infinity;
    let doneAt = -Infinity;
    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      const { ring: current, scheme: colors, level: signal } = live.current;
      const calm = current === "idle" || current === "sleep" || current === "offline";
      if (time - last < (still ? 250 : calm ? 30 : 0) || document.hidden) return;
      const dt = Math.min(0.1, (time - last) / 1000);
      last = time;
      if (current !== before) {
        if (current === "listening" && (before === "idle" || before === "sleep")) wakeAt = time;
        if (current === "idle" && (before === "speaking" || before === "executing" || before === "thinking")) doneAt = time;
        before = current;
      }
      const next = orbStateOf(current, time - wakeAt, time - doneAt);
      if (next !== state) {
        state = next;
        since = time;
      }
      const size = Math.round((canvas.clientWidth || 480) * Math.min(globalThis.devicePixelRatio || 1, 1.5));
      if (canvas.width !== size) canvas.width = canvas.height = size;
      const t = (time - started) / 1000;
      const heard = levelStrength(signal ? signal.value : null, signal ? now() - signal.at : 0);
      // Die Stimme von JARVIS meldet keinen Pegel: beim Sprechen pulsiert die Kugel im Silbentakt.
      const spoken = current === "speaking" ? 0.35 + 0.45 * Math.abs(Math.sin(t * 9.4) * Math.sin(t * 2.3 + 1)) : 0;
      orb.render({
        t,
        dt: still ? 0 : dt,
        params: params.step(state, dt),
        stateAge: (time - since) / 1000,
        amp: spoken,
        listen: current === "speaking" ? 0 : heard,
        sinceWake: (time - wakeAt) / 1000,
        sinceDone: (time - doneAt) / 1000,
        accent: accentFor(colors, current, t),
      });
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      canvas.removeEventListener("webglcontextlost", lost);
      orb.dispose();
      // Den Grafik-Kontext erst freigeben, wenn die Fläche wirklich weg ist (nicht beim Neustart des Effekts).
      queueMicrotask(() => {
        if (!canvas.isConnected) canvas.getContext("webgl2")?.getExtension("WEBGL_lose_context")?.loseContext();
      });
    };
  }, [grains, now, onFail]);

  return (
    <div className={`orb orb-${scheme}`} aria-hidden="true">
      <Rings />
      <canvas ref={canvasRef} />
    </div>
  );
}
