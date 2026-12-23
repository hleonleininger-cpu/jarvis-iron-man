import { lazy, Suspense } from "react";
import { agentScheme, TEAM } from "../team";
import { SafeBoundary } from "./SafeBoundary";

const Orb = lazy(() => import("./Orb"));

interface Props {
  /** Wer gerade spricht, oder null. */
  speaking: string | null;
  colors: Record<string, string>;
  /** Ohne WebGL2 bleiben Namen und Hervorhebung. */
  drawn: boolean;
  onFail: () => void;
}

/** Morgenmeeting (M14.5): vier Gehirne in eigenen Farben, nur das sprechende bewegt sich. */
export function TeamView({ speaking, colors, drawn, onFail }: Props) {
  return (
    <section className="team" aria-label="Morgenmeeting">
      {TEAM.map(({ name }) => {
        const scheme = agentScheme(name, colors[name]);
        return (
          <figure key={name} className={speaking === name ? "speaks" : undefined}>
            <div className="team-brain">
              {drawn ? (
                <SafeBoundary onError={onFail}>
                  <Suspense fallback={null}>
                    <Orb ring={speaking === name ? "speaking" : "idle"} scheme={scheme} onFail={onFail} />
                  </Suspense>
                </SafeBoundary>
              ) : null}
            </div>
            <figcaption aria-current={speaking === name ? "true" : undefined}>{name}</figcaption>
          </figure>
        );
      })}
    </section>
  );
}
