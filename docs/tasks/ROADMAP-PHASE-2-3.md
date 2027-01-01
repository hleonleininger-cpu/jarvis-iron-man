# Roadmap Phase 2 und 3

Grundlage: Masters Auftrag „JARVIS 2027, Phase 2 & 3“ (01.01.2027), Ausgangspunkt `main` ad6cf38
(Version 1.0.0). Fortsetzungspunkt: `SESSION-CHECKPOINT.md`. Offene Fragen:
`../decisions/ARCHITECTURE-DECISIONS.md`.

Status: COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. COMPLETE braucht Tests und, wo ein Gerät
beteiligt ist, eine Prüfung am Gerät. Immer ein Paket zur Zeit, jedes endet mit grünen Prüfungen.

## Was es schon gibt

| Auftrag | Vorhanden | Fehlt | Status |
|---|---|---|---|
| 2.1 Orchestrierung | `agent/planner.py` (Schrittliste, Selbstprüfung), `agent/subagents.py` (ADR-022: höchstens vier, nacheinander, lokal, auf Zuruf) | automatische Zerlegung, Konflikterkennung, Status langer Aufgaben | PARTIAL |
| 2.2 Agententeam | `agent/rollen.py`: Jarvis, Astra, Neon, Qwen, Athena; eine Rolle schränkt Werkzeuge nur ein | Forge, Cipher, Oracle, Nexus, Phoenix als Rollen, Zustände, Verwaltung | PARTIAL |
| 2.3 Gedächtnis | Server `memory` (ADR-019): Text, Art, Anlagezeit | Herkunft, bestätigt oder Annahme, Änderungszeit | PARTIAL |
| 2.4 Model-Routing | `agent/router.py` (kurz oder stark), `agent/cloud.py` (ADR-035), Entwurf ADR-045 | Auswahl nach Fähigkeit, Datenschutz, Kosten, Latenz, Verfügbarkeit | PARTIAL |
| 2.5 Sprache und Geräte | Sprachclient, Geräte-Token, ADR-046 bis 055 | Sprecherprüfung am Mac (Belege aus 1.0 offen) | PARTIAL |
| 2.6 Computerbedienung | Server `pc`, `input`, `screen`, `browser`, Rückfragen | einheitliche Prüfung nach der Aktion | PARTIAL |
| 2.7 Beobachtbarkeit | Audit ohne Inhalte, `selfcare/fehler.py`, `evals/` | Kennzahlen zu Laufzeit und Erfolg im Betrieb | PARTIAL |
| 3.1 Autonome Planung | Planer, Nachtschicht | Erfolgskriterien, Kontrollpunkte, Blockaden | PARTIAL |
| 3.2 Warteschlange | ADR-042 auf `claude/p-module` | liegt nicht in `main`; niemand arbeitet sie ab | PARTIAL |
| 3.3 Recherche | ADR-043 auf `claude/p-module`, standardmäßig aus | liegt nicht in `main`; nie mit echtem Modell und Netz gelaufen | PARTIAL |
| 3.4 Entwicklung | Server `forge`, `claude_task` mit Rückfrage (ADR-028) | Kette bauen, prüfen, Risiko bewerten, zurückrollen | PARTIAL |
| 3.5 Selbstverbesserung | `evals/`, Vergleich zweier Stände (ADR-044, `claude/p-module`) | Ausgangsmessung | PARTIAL |
| 3.6 Wiederherstellung | Backup mit Wiederherstellungstest, Wiederaufbau, Not-Aus | Einspielen und Zurückrollen als Befehl, heute von Hand | PARTIAL |
| 3.7 Dauerarbeit | Nachtschicht im Zeitfenster | ehrlicher Zustand „läuft“ für Aufgaben | PARTIAL |

Nicht neu bauen: `claude/p-module` (676d94e) enthält bereits P1, P3 und P5. Ein Probe-Merge auf
`main` lief am 01.01. ohne Konflikt (Ergebnisse im Checkpoint).

## Phase 2

| Nr. | Paket | Hängt ab von | Abnahmekriterium | Status |
|---|---|---|---|---|
| R1 | `claude/p-module` in `main` übernehmen, ATHENA-Werkzeuge bleiben aus | – | volle Testreihe auf Windows und CI grün; Abgleich und Umzug nehmen Priorität, Abhängigkeiten, Worker und `task_log` mit oder lassen Aufgaben ausdrücklich und sichtbar aus, mit Test | PLANNED |
| R2 | Ausgangsmessung mit `jarvis evals run`, mindestens 3 Läufe je Aufgabe | R1, PC | Ergebnisdatei mit Version und Commit; zweimal derselbe Stand ergibt kein „besser“ | PLANNED |
| R3 | Gedächtnis mit Herkunft: Quelle, bestätigt oder Annahme, geändert am | R1 | alte Dateien lesbar; Rechercheergebnis wird nie still zum Fakt; Korrigieren ohne Löschen; Abgleich nimmt die Felder mit | NOT STARTED |
| R4 | Rollen und Zustände: Athena wird Recherche, Oracle übernimmt ihre heutige Rolle (Planung und Ziele), weitere Spezialisten in `rollen.py`, Zustand frei, arbeitet, wartet, blockiert | R1 | Test je Rolle, dass sie nur einschränkt; Zustand kommt aus dem echten Lauf | NOT STARTED |
| R5 | Ein Arbeiter für die Aufgabenablage im Core; die Nachtschicht nutzt dieselbe Ablage statt eigener JSON-Datei | R1, F2 | Neustart mitten in einer Aufgabe setzt beim letzten Checkpoint fort; genau einmal; Not-Aus stoppt; „läuft“ nur bei lebendem Arbeiter | NOT STARTED |
| R6 | Router erweitern: Fähigkeit, Datenschutz, Kosten, Latenz, Verfügbarkeit | R2 | Mail und danach folgende Anfragen bleiben lokal (Test); fällt NVIDIA aus, antwortet Ollama; keine neuen Anbieter | NOT STARTED |
| R7 | Orchestrierung: Ziel erkennen, zerlegen, zuweisen, zusammenführen, Widersprüche nennen | R4, R5 | fester Aufgabensatz in `evals`; messbar nicht schlechter als R2 | NOT STARTED |
| R8 | Kennzahlen aus dem Audit: Erfolg, Fehler, Dauer je Werkzeug und Rolle | R2 | nur Zahlen und Namen, keine Inhalte (Test) | NOT STARTED |
| R9 | Computerbedienung mit Prüfung nach jeder Aktion | R8 | Erfolg nur nach gelesener Bestätigung; Gerätetest mit Master | NOT STARTED |

Sprache (2.5) läuft nebenher, sobald Master am Gerät testet: Sprecherprüfung, Unterbrechen, Betrieb
des PCs ohne Mac.

## Phase 3

| Nr. | Paket | Hängt ab von | Abnahmekriterium | Status |
|---|---|---|---|---|
| S1 | PHOENIX: Einspielen und Zurückrollen als ein Befehl (sichern, prüfen, wechseln, Gesundheit, sonst zurück) | R1 | absichtlich kaputter Stand rollt in der Attrappe von allein zurück; einmal am PC geprobt; Start nur mit Masters Ja | NOT STARTED |
| S2 | Plan aus einem Ziel: Teilaufgaben mit Erfolgskriterium und Kontrollpunkt in der Ablage | R5, R7 | jede Teilaufgabe hat ein prüfbares Kriterium; Blockade wird gemeldet | NOT STARTED |
| S3 | Recherche bis Vorschlag (Board P2, B3): Befund, Quelle, Zeitpunkt, Aufgabe, Morgenbriefing | R1, R3 | nur öffentliche Quellen; fremder Text löst nichts aus; kein Bau ohne Ja | NOT STARTED |
| S4 | Entwicklungskette: FORGE baut im eigenen Zweig, CIPHER prüft, GUARDIAN bewertet fest per Code | S1, S2 | rote Prüfung verhindert „fertig“ (Test); Start und Übernahme nur mit Rückfrage (ADR-028) | NOT STARTED |
| S5 | Messbare Verbesserung: Schwachstelle wählen, ändern, mit R2 vergleichen | R2, R8, S4 | „verbessert“ nur nach ADR-044 | NOT STARTED |
| S6 | Neue Spezialisten durch JARVIS selbst | R4, S4 | Vorschlag, Test, Freigabe durch Master; nie mehr Rechte als der Auftraggeber | NOT STARTED |

S1 kommt bewusst früh: Ohne geübten Rückweg keine selbstständige Entwicklung.

## Risiken

| Risiko | Folge | Umgang |
|---|---|---|
| Der Abgleich (`selfcare/zusammen.py`, Spalten für `projekte`) kennt die Felder aus ADR-042 nicht; er entstand später | Priorität, Abhängigkeiten, Übernahme und Protokoll gingen zwischen Mac und PC verloren | Teil von R1, vor jeder Nutzung |
| Kleines lokales Modell, ein Modell zur Zeit | echte Parallelarbeit bringt lokal kaum Tempo | zuerst nacheinander; Parallelität erst nach Messung |
| Zweite Warteschlange neben Nachtschicht und `WARTESCHLANGE.json` | widersprüchliche Zustände | R5 ersetzt den Speicher der Nachtschicht; die JSON-Datei bleibt nur für die Entwicklung |
| `agent/service.py` hat über 3000 Zeilen | neue Logik wird unübersichtlich | neue Teile als eigene Module, kein großer Umbau |
| Ohne Sprecherprüfung reagiert der Mac auf jede Stimme (`NACHBERICHT-1.0.md`) | Fremde können lesen und Kleines ändern | vor mehr Autonomie per Sprache schließen |
