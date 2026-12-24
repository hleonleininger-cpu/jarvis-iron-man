import { useEffect, useRef, useState } from "react";
import type { ConfirmItem } from "../state";

/** So lange nimmt eine Karte im Overlay noch keine Klicks an: Sie kann unter der Maus auftauchen,
 * während Master gerade in einer anderen App klickt. */
export const ARM_MS = 700;

interface Props {
  item: ConfirmItem;
  /** Erst nach `ARM_MS` anklickbar (Overlay). */
  delayed?: boolean;
  onAnswer: (id: string, approve: boolean) => Promise<void>;
}

/** Rückfrage vor einer schreibenden Aktion (ADR-005). Text immer als Text, nie als HTML. */
export function ConfirmCard({ item, delayed = false, onAnswer }: Props) {
  const [armed, setArmed] = useState(!delayed);
  const [sending, setSending] = useState(false);
  const busy = useRef(false);

  useEffect(() => {
    if (armed) return;
    const timer = setTimeout(() => setArmed(true), ARM_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  const send = (approve: boolean) => {
    if (busy.current || !armed) return;
    busy.current = true;
    setSending(true);
    void onAnswer(item.id, approve).finally(() => {
      busy.current = false;
      setSending(false);
    });
  };

  return (
    <article className="confirm" aria-label={`Rückfrage zu ${item.tool}`}>
      <header>
        Rückfrage · <span className="act-tool">{item.tool}</span>{" "}
        <span className={`risk risk-${item.risk}`}>{item.risk}</span>
      </header>
      <pre className="preview">{item.preview}</pre>
      <p>{item.question}</p>
      <div className="actions">
        <button type="button" className="yes" disabled={!armed || sending} onClick={() => send(true)}>
          Ja
        </button>
        <button type="button" className="no" disabled={!armed || sending} onClick={() => send(false)}>
          Nein
        </button>
      </div>
    </article>
  );
}
