import { useEffect, type CSSProperties } from "react";
import { IGNITE_SECONDS, IN_SECONDS, OUT_SECONDS, type Leg } from "../rakete";

/** Eigene Figur: schlanke Lichtrüstung in Cyan und Weiß, glatter Tropfenhelm, Rautenlicht. */
function Figure() {
  return (
    <svg className="flug-figur" viewBox="-60 -90 120 220">
      <defs>
        <linearGradient id="flug-huelle" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f4fdff" />
          <stop offset="0.55" stopColor="#8fdcff" />
          <stop offset="1" stopColor="#2b86c9" />
        </linearGradient>
        <linearGradient id="flug-flamme" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.35" stopColor="#6ed6ff" stopOpacity="0.85" />
          <stop offset="1" stopColor="#2f6bff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <g className="flug-schub" fill="url(#flug-flamme)">
        <path d="M-15 66 Q-22 84 -13 128 Q-5 84 -10 66 Z" />
        <path d="M15 66 Q22 84 13 128 Q5 84 10 66 Z" />
      </g>
      {/* Lichtflossen */}
      <g className="flug-flosse">
        <path d="M-13 -34 L-52 -8 L-40 -10 L-48 12 L-15 -14 Z" />
        <path d="M13 -34 L52 -8 L40 -10 L48 12 L15 -14 Z" />
      </g>
      <g className="flug-panzer" fill="url(#flug-huelle)">
        {/* Arme */}
        <path d="M-17 -34 Q-26 -24 -27 -4 L-31 24 L-26 26 L-20 -2 L-13 -24 Z" />
        <path d="M17 -34 Q26 -24 27 -4 L31 24 L26 26 L20 -2 L13 -24 Z" />
        {/* Rumpf */}
        <path d="M0 -42 L18 -34 L10 -6 L8 8 L0 15 L-8 8 L-10 -6 L-18 -34 Z" />
        {/* Beine */}
        <path d="M-8 11 L-1 18 L-7 46 L-10 68 L-17 68 L-13 38 Z" />
        <path d="M8 11 L1 18 L7 46 L10 68 L17 68 L13 38 Z" />
        {/* Helm */}
        <path d="M0 -80 C9 -80 12 -70 11 -62 C10 -54 5 -46 0 -45 C-5 -46 -10 -54 -11 -62 C-12 -70 -9 -80 0 -80 Z" />
      </g>
      <g className="flug-naht">
        <path d="M0 -80 L0 -60 M-18 -34 L0 -26 L18 -34 M0 -8 L0 14 M-13 38 L-8 42 M13 38 L8 42" />
      </g>
      <path className="flug-licht" d="M0 -30 L5 -20 L0 -8 L-5 -20 Z" />
    </svg>
  );
}

/** Ein Flug über das Fenster; nimmt keine Klicks an und meldet, wenn er vorbei ist. */
export function Rakete({ leg, onDone }: { leg: Leg; onDone: () => void }) {
  const seconds = leg.way === "raus" ? OUT_SECONDS : IN_SECONDS;
  useEffect(() => {
    const timer = setTimeout(onDone, (leg.wait + seconds) * 1000);
    return () => clearTimeout(timer);
  }, [leg, seconds, onDone]);
  const style = { "--warten": `${leg.wait}s`, "--dauer": `${seconds}s`, "--zuenden": `${IGNITE_SECONDS}s` } as CSSProperties;
  return (
    <div className={`flug flug-${leg.way}`} style={style} aria-hidden="true">
      <div className="flug-bahn">
        <Figure />
      </div>
      {leg.way === "rein" ? <div className="flug-blitz" /> : null}
    </div>
  );
}
