// Hülle um die Kugel (M17.11): im Overlay mit der Maus verschiebbar. Außerhalb ist sie unsichtbar
// (display: contents), damit die Kugel beim Umschalten nicht neu aufgebaut wird.
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { BALL, clampSpot, defaultSpot, loadSpot, saveSpot, type HitRect, type Spot } from "../floating";

interface Props {
  active: boolean;
  /** Sagt der Desktop-App, wo das Overlay Klicks annehmen muss. */
  report?: (rect: HitRect) => void;
  children: ReactNode;
}

const view = () => ({ width: window.innerWidth, height: window.innerHeight });

export function FloatingBall({ active, report, children }: Props) {
  const [spot, setSpot] = useState<Spot | null>(loadSpot);
  const [dragging, setDragging] = useState(false);
  const [, redraw] = useState(0);
  const grip = useRef<Spot>({ x: 0, y: 0 });
  const at = active ? clampSpot(spot ?? defaultSpot(view()), view()) : null;

  useEffect(() => {
    if (!active) return;
    // Das Overlay bekommt seine Größe erst nach dem Umschalten: dann neu einpassen.
    const fit = () => redraw((n) => n + 1);
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [active]);

  const x = at?.x;
  const y = at?.y;
  const { width, height } = view();
  useEffect(() => {
    if (x === undefined || y === undefined) return;
    // Beim Ziehen das ganze Fenster, sonst reißt eine schnelle Maus die Kugel los.
    report?.(dragging ? { x: 0, y: 0, width, height } : { x, y, width: BALL, height: BALL });
  }, [x, y, dragging, width, height, report]);

  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (!at || event.button !== 0) return;
    grip.current = { x: event.clientX - at.x, y: event.clientY - at.y };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setDragging(true);
  };
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    setSpot(clampSpot({ x: event.clientX - grip.current.x, y: event.clientY - grip.current.y }, view()));
  };
  const stop = () => {
    if (!dragging) return;
    setDragging(false);
    if (spot) saveSpot(spot);
  };

  return (
    <div
      className={active ? `floating-ball${dragging ? " dragging" : ""}` : "ball-slot"}
      style={at ? { left: at.x, top: at.y } : undefined}
      onPointerDown={start}
      onPointerMove={move}
      onPointerUp={stop}
      onPointerCancel={stop}
    >
      {children}
    </div>
  );
}
