# Entwicklung rund um die Uhr (Konzept, Stand 22.12.2026)

## Was es schon gibt

| Worker | Läuft wo | Braucht PC/Mac | Kann |
|---|---|---|---|
| PC-Sitzung (Zentrale) | Master-PC | ja | alles, auch live prüfen |
| Cloud-Tageslauf, 7:10 bis 14:30 | Cloud (geplante Aufgabe) | nein | bauen, Tests, Doku auf `claude/cloud-<Datum>` |
| Cloud-Nachtlauf, 22:30 bis 6:45 | Cloud | nein | Disziplin-App auf `claude/nacht-<Datum>` |
| Nachtschicht in JARVIS (`nachtschicht.py`) | Core am PC | ja | kleine Aufträge ohne Rückfrage |
| Forge | Master-PC | ja | Web-Projekte in Zweigen `jarvis/<Nummer>` |

Ausgeschaltete Geräte rechnen nicht. Ohne PC und Mac arbeiten nur die Cloud-Läufe, und nur an
Code, Tests und Doku. Kein Ollama, kein iCloud, kein Mikrofon, kein HUD: dort ist nichts "live".
Die Cloud-Läufe nutzen Claude über Masters Abo; sie verbrauchen dessen Kontingent. Sie sind keine
Cloud-Modelle **in** JARVIS.

## Ehrliche Grenzen

- "24/7" heißt heute: zwei geplante Läufe am Tag, jeder so lange, wie eine Cloud-Sitzung
  durchhält und Kontingent da ist. Ein Lauf kann vorher enden. Garantiert ist das nicht.
- Ob ein Lauf wirklich gearbeitet hat, steht in seinem Protokoll (Start, Ende, Commits). Die
  PC-Sitzung prüft das täglich und berichtet die echte Laufzeit.
- Reicht das nicht, kann der Morgenlauf durch mehrere Läufe ersetzt werden (z. B. 7:10, 10:30,
  13:00), jeder setzt an der Warteschlange fort. Kostet mehr Kontingent. Entscheidung: Master.

## Warteschlange, Fortsetzen, Sperren

- Eine Datei: `docs/WARTESCHLANGE.json` (Felder und Regeln stehen darin). Kein zweites System.
- Fortsetzen: jeder Lauf liest die Datei, nimmt die nächste ausführbare Aufgabe, schreibt
  Checkpoint und nächsten Schritt.
- Keine Doppelarbeit: ein Zweig je Worker; `RUNNING` sperrt die Aufgabe; Cloud und PC schreiben
  nie auf denselben Zweig. Übernahme nach `claude/m14-team` macht die PC-Sitzung mit Masters Ja.
- Keine Freigabe nachts: Aufgaben, die eine brauchen, werden `BLOCKED`, der Rest läuft weiter.
- Ergebnisse: Commits, Testzahlen und `docs/MORGEN-<Datum>.md`; Master bekommt die Übersicht in der
  nächsten PC-Sitzung.

## Falls mehr unabhängige Rechenzeit nötig ist (nichts davon gekauft oder aktiviert)

| Möglichkeit | Kosten (grob, vor Kauf beim Anbieter prüfen) | Vorteil | Nachteil |
|---|---|---|---|
| Nur die geplanten Cloud-Läufe (heute) | nichts zusätzlich zum Abo | schon da | Kontingent, keine Live-Prüfung |
| Kleiner sparsamer Rechner, immer an, als Test-Core | einmalig grob 150 bis 500 €, dazu Strom | echte Läufe ohne Master-PC | lokales Modell dort langsam, Kauf und Pflege |
| Master-PC nachts an lassen | Strom | volle Live-Prüfung möglich | widerspricht "Geräte sind aus" |
| Gemieteter Server | monatlich, je nach Größe | immer an | Kosten, Daten verlassen das Haus, ADR-003 betroffen |

Empfehlung: bis 31.12. nur die Cloud-Läufe plus PC ab 14 Uhr. Hardware erst 2027 entscheiden.
