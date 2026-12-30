import { lazy, Suspense, useCallback, useEffect, useState, type CSSProperties } from "react";
import { cloudPoints, CORE_SPOT, FLIGHT_SECONDS, FLY_FROM, TEAM_SPOTS, type Lit, type Spot } from "../kern";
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
  /** Größer als 0: JARVIS und das Team fliegen an (neue Zahl = neuer Anflug). */
  flight: number;
  onLanded: () => void;
  /** Die Lichtrüstung ist unterwegs: Kern und Team sind noch nicht da. */
  away: boolean;
  /** Der Kern steht schon (die Rüstung ist dazu geworden), nur das Team fliegt an. */
  coreHere: boolean;
}

const hex = (value: number) => `#${value.toString(16).padStart(6, "0")}`;
const place = ({ x, y }: { x: number; y: number }) => ({ left: `${(x + 1) * 50}%`, top: `${(1 - y) * 50}%` });
const tinted = (spot: Spot, tint: string) => ({ ...place(spot), "--tint": tint }) as CSSProperties;
/** Startpunkt des Anflugs für das Ersatzbild (CSS), Abstand in Fensterbreite und -höhe. */
const from = (spot: Spot | typeof CORE_SPOT, index: number) =>
  ({ ...place(spot), "--dx": `${FLY_FROM[index]![0] * 50}vw`, "--dy": `${-FLY_FROM[index]![1] * 50}vh`, "--wait": `${index * 0.2}s` }) as CSSProperties;

/** Ohne WebGL2: dasselbe Bild in Ruhe, aus SVG. */
function Fallback({ tints, lit }: { tints: string[]; lit: Lit }) {
  const core = from(CORE_SPOT, 0);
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
      <svg className={`kern-core${lit.jarvis ? " lit" : ""}`} style={core} viewBox="-100 -100 200 200">
        {[-18, 34, 96].map((turn) => (
          <ellipse key={turn} rx="92" ry="30" transform={`rotate(${turn})`} />
        ))}
        <circle className="halo" r="46" />
        <circle className="heart" r="15" />
      </svg>
      {TEAM_SPOTS.map((spot, i) => {
        const points = cloudPoints(i + 1, 160);
        return (
          <svg key={spot.name} className={`kern-cloud${lit.agent === spot.name ? " lit" : ""}`} style={from(spot, i + 1)} viewBox="-100 -100 200 200" fill={tints[i]}>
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
export function KernView({ ring, lit, colors, name, mic, level, now, flight, onLanded, away, coreHere }: KernProps) {
  const [drawn, setDrawn] = useState(() => typeof WebGL2RenderingContext !== "undefined");
  const fail = useCallback(() => setDrawn(false), []);
  const [reduced] = useState(() => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
  const flying = flight > 0 && !reduced;
  // Die gezeichnete Ansicht meldet die Landung selbst (sie zählt erst, wenn sie sichtbar ist).
  useEffect(() => {
    if (flight === 0 || (drawn && !reduced)) return;
    const timer = setTimeout(onLanded, reduced ? 0 : FLIGHT_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [flight, drawn, reduced, onLanded]);
  const tints = TEAM_SPOTS.map((spot) => hex(SCHEMES[agentScheme(spot.name, colors[spot.name])].main));
  return (
    <div className={`kern-stage kern-${ring}${flying ? " fly" : ""}${coreHere ? " landed" : ""}${away ? " away" : ""}`}>
      <div className="kern-art" aria-hidden="true">
        {drawn ? (
          <SafeBoundary onError={fail}>
            <Suspense fallback={null}>
              <KernScene ring={ring} lit={lit} tints={tints} level={level} now={now} flight={flight} coreHere={coreHere} onLanded={onLanded} onFail={fail} />
            </Suspense>
          </SafeBoundary>
        ) : (
          <Fallback tints={tints} lit={lit} />
        )}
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
