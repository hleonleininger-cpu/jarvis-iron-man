import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Message } from "../state";
import { Markdown } from "./Markdown";

interface Props {
  messages: Message[];
  busy: boolean;
  name?: string;
  onSend: (text: string) => void;
}

/** Die festen Befehle (M6.7): laufen im Core ohne Modell, dieselben Wörter wie per Tastatur/Stimme. */
export const QUICK_COMMANDS: ReadonlyArray<{ label: string; message: string }> = [
  { label: "Status", message: "/status" },
  { label: "Jetzt", message: "/now" },
  { label: "Fokus", message: "focus" },
  { label: "Fokus Ende", message: "focus beenden" },
  { label: "Suit Up", message: "/suitup" },
  { label: "Arc Reactor", message: "/arcreactor" },
  { label: "Countdown", message: "/countdown" },
];

/** Gespräch mit Jarvis per Tastatur. Antworten von Jarvis mit einfachem Markdown (sicher, ohne HTML). */
export function ChatPanel({ messages, busy, name = "Jarvis", onSend }: Props) {
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [messages]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    onSend(message);
    setText("");
  };

  return (
    <section className="panel chat" aria-label="Gespräch">
      <h2>Gespräch</h2>
      <div className="log" aria-live="polite">
        {messages.map((m, index) => (
          <div key={index} className={`msg msg-${m.role}`}>
            {m.role === "jarvis" ? <Markdown text={m.text} /> : m.text}
          </div>
        ))}
        <div ref={end} />
      </div>
      <div className="quick" role="group" aria-label="Feste Befehle">
        {QUICK_COMMANDS.map((command) => (
          <button key={command.message} type="button" disabled={busy} onClick={() => onSend(command.message)}>
            {command.label}
          </button>
        ))}
      </div>
      <form onSubmit={submit}>
        <input
          aria-label={`Nachricht an ${name}`}
          value={text}
          maxLength={20000}
          placeholder={busy ? `${name} antwortet …` : `Nachricht an ${name}`}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" disabled={busy || !text.trim()}>
          Senden
        </button>
      </form>
    </section>
  );
}
