import { lazy, Suspense, useCallback, useState, type CSSProperties } from "react";
import type { Intro, Stats } from "../intro";
import { cloudPoints, CORE_SPOT, TEAM_SPOTS, type Lit, type Spot } from "../kern";
import { SCHEMES } from "../orb";
import { RING_LABELS, type Ring } from "../state";
import { agentScheme } from "../team";
import { SafeBoundary } from "./SafeBoundary";

// three.js erst laden, wenn die Kern-Ansicht wirklich gezeichnet wird.
const KernScene = lazy(() => import("./KernScene"));

export interface KernProps {
  ring: Ring;
  lit: Lit;
  colors: Record<string, string>;
  name: string;
  mic: "an" | "aus" | "unbekannt";
  level: { value: number; at: number } | null;
  now: () => number;
  /** Die Öffnungs-Sequenz (10 Sekunden), sonst null. */
  intro: Intro | null;
  onStage: () => void;
  onEnd: (problem: string) => void;
  onStats: (stats: Stats) => void;
  /** Hier wird nicht gezeichnet (kein WebGL2 oder Grafik verloren). */
  onFlat: () => void;
}

const hex = (value: number) => `#${value.toString(16).padStart(6, "0")}`;
const place = ({ x, y }: { x: number; y: number }) => ({ left: `${(x + 1) * 50}%`, top: `${(1 - y) * 50}%` });
const tinted = (spot: Spot, tint: string) => ({ ...place(spot), "--tint": tint }) as CSSProperties;
/** Sofort da, noch vor dem ersten 3D-Bild (dasselbe steht in index.html, bevor React lädt). */
const Vorspann = ({ done }: { done: boolean }) => (
  <div className={`vorspann${done ? " fort" : ""}`}>
    <i />
    <i />
    <i />
  </div>
);
/** Ohne WebGL2: dasselbe Bild in Ruhe, aus SVG. */
function Fallback({ tints, lit }: { tints: string[]; lit: Lit }) {
  return (
    <div className="kern-fallback">
      <svg className="kern-links" viewBox="0 0 100 100" preserveAspectRatio="none">
        {TEAM_SPOTS.map((spot, i) => (
          <line
            key={spot.name}
            className={lit.agent === spot.name ? "lit" : undefined}
            x1={(CORE_SPOT.x + 1) * 50}
            y1={(1 - CORE_SPOT.y) * 50}
            x2={(spot.x + 1) * 50}
            y2={(1 - spot.y) * 50}
            stroke={tints[i]}
          />
        ))}
      </svg>
      <svg className={`kern-core${lit.jarvis ? " lit" : ""}`} style={place(CORE_SPOT)} viewBox="-100 -100 200 200">
        {[-18, 34, 96].map((turn) => (
          <ellipse key={turn} rx="92" ry="30" transform={`rotate(${turn})`} />
        ))}
        <circle className="halo" r="46" />
        <circle className="heart" r="15" />
      </svg>
      {TEAM_SPOTS.map((spot, i) => {
        const points = cloudPoints(i + 1, 160);
        return (
          <svg key={spot.name} className={`kern-cloud${lit.agent === spot.name ? " lit" : ""}`} style={place(spot)} viewBox="-100 -100 200 200" fill={tints[i]}>
            {Array.from({ length: points.length / 3 }, (_, p) => (
              <circle key={p} cx={points[p * 3]! * 92} cy={points[p * 3 + 1]! * 92} r={1.4 + points[p * 3 + 2]!} />
            ))}
          </svg>
        );
      })}
    </div>
  );
}

/** Kern-Ansicht: JARVIS in der Mitte, das Team als Punktwolken darum, sonst fast nichts. */
export function KernView({ ring, lit, colors, name, mic, level, now, intro, onStage, onEnd, onStats, onFlat }: KernProps) {
  const [drawn, setDrawn] = useState(() => typeof WebGL2RenderingContext !== "undefined");
  const fail = useCallback(() => {
    setDrawn(false);
    onFlat();
  }, [onFlat]);
  const tints = TEAM_SPOTS.map((spot) => hex(SCHEMES[agentScheme(spot.name, colors[spot.name])].main));
  return (
    <div className={`kern-stage kern-${ring}${intro ? " intro" : ""}`} data-intro={intro?.variant}>
      <div className="kern-art" aria-hidden="true">
        {drawn ? (
          <SafeBoundary onError={fail}>
            <Suspense fallback={null}>
              <KernScene ring={ring} lit={lit} tints={tints} level={level} now={now} intro={intro} onStage={onStage} onEnd={onEnd} onStats={onStats} onFail={fail} />
            </Suspense>
          </SafeBoundary>
        ) : (
          <Fallback tints={tints} lit={lit} />
        )}
        {drawn && intro ? <Vorspann done={intro.staged !== null} /> : null}
      </div>
      <div className="kern-name" style={place(CORE_SPOT)}>
        <strong>{name}</strong>
        <span role="status">{ring === "idle" || ring === "offline" ? "" : RING_LABELS[ring]}</span>
        {mic === "an" ? <small>Mikrofon an</small> : null}
      </div>
      <ul aria-label="Team">
        {TEAM_SPOTS.map((spot, i) => (
          <li
            key={spot.name}
            className={`kern-label${lit.agent === spot.name ? " lit" : ""}`}
            data-agent={spot.name}
            aria-current={lit.agent === spot.name ? "true" : undefined}
            style={tinted(spot, tints[i]!)}
          >
            {spot.name}
          </li>
        ))}
      </ul>
    </div>
  );
}
