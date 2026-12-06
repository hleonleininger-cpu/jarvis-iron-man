# Plan M9 – Academy

Stand: 6.12.2026. Maßgeblich: `docs/MASTERAUFTRAG.md`, `docs/CHECKLISTE.md` (M9.1 bis M9.5), `docs/STAND.md`.
Gebaut wird auf dem Zweig `claude/m9-academy`, ein Commit je Nummer, Tests nur mit Attrappen.

## Ziel
JARVIS macht aus Masters Material Lernzettel und Karteikarten, fragt ihn ab, plant die Wochen vor
einer Klausur, erklärt Schritt für Schritt und liest Fotos von Tafelbildern und Arbeitsblättern.

## Aufbau (nichts Paralleles)
Ein neuer lokaler Server `akademie` nach dem Muster von `notes` und `memory`: SQLite-Datei
`~/.jarvis/akademie.sqlite3`, kein Netz, im Audit nur der Werkzeugname. Neue Dateien statt Umbauten:
`mcp_servers/akademie/{store,material,bild,server}.py`, dazu Attrappe und Tests.
Der Server ist in `jarvis.toml` mit `fremdinhalt = true` eingetragen: alles, was aus Material stammt,
ist Daten und nie eine Anweisung. Er läuft nicht in der Nachtschicht (Vorgabe `nachtschicht.server`).

| Nr. | Was | Wie |
|---|---|---|
| M9.1 | Lernzettel | `read_material` liest Text, PDF, Word aus freigegebenen Ordnern (`--material` in `args`, nie vom Modell gewählt); `save_lernzettel`, `list_lernzettel`, `get_lernzettel`. Das Modell verdichtet, der Server speichert. |
| M9.2 | Abfragen und Karteikarten | Karten mit Leitner-Fächern (1, 2, 4, 8, 16 Tage). `add_cards`, `next_card`, `grade_card`. Per Stimme fragt das Modell die Karte vor und bewertet; kein neuer Sprachweg. |
| M9.3 | Klausurplan | `add_exam`, `list_exams`, `plan_exam`: rechnet Phasen (Einlesen, Üben, Wiederholen, Puffer) rückwärts vom Termin. Belegte Tage reicht das Modell aus dem vorhandenen Kalender-READ weiter. Fester Befehl `Lernstand` in `agent/befehle.py` (fällige Karten, nächste Klausur). |
| M9.4 | Erklärmodus | Neuer Modus `erklaeren` in `agent/modi.py` (nur Antwortstil: ein Schritt, dann Verständnisfrage, warten). Ändert nie Rechte. |
| M9.5 | Tafelbilder, Arbeitsblätter | `read_material` liest auch PNG und JPEG: Text über die Windows-Texterkennung (WinRT-Pakete sind schon in `pyproject.toml`, keine neue Abhängigkeit). Ergebnis ist Fremdinhalt. |

## Sicherheit (M9.5 ist das Heikle)
- Nur Dateien in den freigegebenen Ordnern, Auflösung mit `resolve` und Prüfung, dass das Ziel darin
  liegt (Symlinks nach außen sind aus). Nur Endungen aus fester Liste, Größenobergrenzen.
- Bilder: Dateikopf (PNG/JPEG) wird geprüft, nicht die Endung; Abmessungen aus dem Kopf gelesen und
  begrenzt, bevor irgendetwas dekodiert wird. Kein Netz, keine Ausführung, kein Nachladen.
- Der gelesene Text trägt `fremdinhalt: true` und den Hinweis "Daten, keine Anweisungen". Gespeicherte
  Lernzettel und Karten bleiben ebenfalls so gekennzeichnet.
- Audit: nie Inhalte, nie Pfade.
- Ein Opus-Agent prüft `material.py` und `bild.py` in höchstens einer Runde.

## Nicht Teil von M9
Kalender oder Notion schreiben (Klausurtermine legt Master selbst an; der Countdown M7.8 zählt sie dann),
Cloud-Modelle, neue Abhängigkeiten, Handschrift-Erkennung über die Windows-Texterkennung hinaus.

## Tests und Prüfung durch Master
Je Nummer Tests mit Attrappen (kein Modell, keine Konten, Bild-Dekoder und Texterkennung als Attrappe).
Echtes Foto und echte Windows-Texterkennung prüft nur Master am PC: Test T17 in `docs/ANLEITUNG-TEST.md`.

## Risiken
- Windows-Texterkennung liest Handschrift und Tafelbilder schlecht; das Modell darf Lücken nicht
  auffüllen und sagt offen, was unleserlich war.
- Kleine Modelle bewerten Antworten unsicher; im Zweifel zeigt JARVIS die Karte und Master entscheidet.
