import type { ReactNode } from "react";

/**
 * Kleines Markdown für Antworten des Modells: **fett**, *kursiv*, `Code`, Listen (-, *, 1.),
 * Überschriften (# als fette Zeile) und Zeilenumbrüche. Alles wird als React-Element gebaut,
 * nie als HTML aus Zeichenketten (ADR-010): Links, Bilder und HTML-Tags bleiben reiner Text.
 */

const INLINE = /\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`|\*([^*\s](?:[^*]*[^*\s])?)\*/g;

export function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    const index = match.index ?? 0;
    if (index > last) parts.push(text.slice(last, index));
    const [, bold, boldAlt, code, italic] = match;
    const key = parts.length;
    if (bold !== undefined || boldAlt !== undefined) parts.push(<strong key={key}>{inline(bold ?? boldAlt ?? "")}</strong>);
    else if (code !== undefined) parts.push(<code key={key}>{code}</code>);
    else parts.push(<em key={key}>{italic}</em>);
    last = index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;

type Block =
  | { kind: "text"; lines: string[] }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "heading"; text: string };

export function blocks(text: string): Block[] {
  const result: Block[] = [];
  for (const line of text.split(/\r?\n/)) {
    const previous = result[result.length - 1];
    const bullet = BULLET.exec(line);
    const numbered = bullet ? null : NUMBERED.exec(line);
    const heading = HEADING.exec(line);
    if (bullet || numbered) {
      const kind = bullet ? "ul" : "ol";
      const item = (bullet ?? numbered)?.[1] ?? "";
      if (previous?.kind === kind) previous.items.push(item);
      else result.push({ kind, items: [item] });
    } else if (heading) {
      result.push({ kind: "heading", text: heading[1] ?? "" });
    } else if (line.trim() === "") {
      if (previous?.kind === "text") result.push({ kind: "text", lines: [] }); // Absatz
    } else if (previous?.kind === "text") {
      previous.lines.push(line);
    } else {
      result.push({ kind: "text", lines: [line] });
    }
  }
  return result.filter((block) => block.kind !== "text" || block.lines.length > 0);
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="md">
      {blocks(text).map((block, index) => {
        if (block.kind === "heading") return <p key={index}><strong>{inline(block.text)}</strong></p>;
        if (block.kind === "text")
          return (
            <p key={index}>
              {block.lines.map((line, n) => (
                <span key={n}>
                  {n > 0 ? <br /> : null}
                  {inline(line)}
                </span>
              ))}
            </p>
          );
        const List = block.kind;
        return (
          <List key={index}>
            {block.items.map((item, n) => (
              <li key={n}>{inline(item)}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
