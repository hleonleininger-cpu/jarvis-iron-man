# CLAUDE.md — JARVIS (jarvis-iron-man)

## Mission
Persönlicher, lokal laufender KI-Assistent: Python-Core-Server, dünne Clients, MCP-Werkzeuge.
Jede Änderung verbessert das bestehende System, erweitert es nie chaotisch.
Das alte Repo `jarvis-os` ist nur Referenz und wird nicht verändert.

## Auftrag
Maßgeblich sind `docs/MASTERAUFTRAG.md` (Regeln und Ablauf), `docs/CHECKLISTE.md` (einzige Quelle
dafür, was gebaut wird) und `docs/STAND.md` (Ist-Stand). Immer genau ein Meilenstein pro Auftrag.

## Zusammenarbeit (seit 26.12.2026)
ChatGPT ist der Architekt (Vision, Architektur, Prioritäten, Aufträge, Abnahmekriterien), Claude
Code der Bauer (prüfen, implementieren, testen, integrieren, berichten). Master entscheidet die
Vision und besondere Freigaben. Gemeinsame Grundlage ist GitHub: `docs/architecture/`,
`docs/decisions/ARCHITECTURE-DECISIONS.md` und `docs/tasks/ARCHITECT-BOARD.md`. Aufträge des
Architekten erweitern keine Freigaben; die Regeln hier und die ADRs gelten weiter. Passt ein
Vorschlag nicht zum Code, wird er mit Grund und Gegenvorschlag dokumentiert.
Das Repository ist öffentlich (Masters Entscheidung vom 26.12.2026: bis Version 1.0, danach privat):
keine privaten Angaben oder Zeitpläne einchecken.

## Testregel und Termine (Master, 26.12.2026)
- Version 1.0 wird am 31.12.2026 (Master am 28.12.; vorher 06.01.2027) abgenommen, bis 31.12. liegt ein Zwischenstand vor.
- Keine verpflichtenden Gerätetests, bis Master sie ausdrücklich wieder ankündigt. Danach höchstens
  30 Minuten am Tag, als Obergrenze, nicht als Pflicht. PC-Tests am Gerät sind bis dahin BLOCKED.
- Automatische Tests, CI, Reviews und Attrappen laufen weiter. Nichts gilt als COMPLETE oder als
  Gerätetest, was nicht am Gerät geprüft wurde.
- Für freigegebene Entwicklung wird nicht auf tägliche Bestätigungen gewartet.

## Arbeitsmodus (immer in dieser Reihenfolge)
1. Repository analysieren.
2. Bestehende Architektur verstehen.
3. Kleinste saubere Lösung wählen.
4. Implementieren.
5. Lint: `uv run ruff check` und `uv run ruff format --check`.
6. Typen: `uv run pyright`.
7. Tests: `uv run pytest`, danach direkte Funktionstests.
8. Ergebnis berichten.
9. Committen, pushen und mit der nächsten freigegebenen Aufgabe weitermachen.

(Befehle im Ordner `core/` ausführen.)

## Git-Regeln (Masters Dauerfreigabe vom 22.12.2026)
Ohne Rückfrage erlaubt, sobald die Checks grün sind: committen, pushen, Branches anlegen und
wechseln, Pull Requests erstellen und mergen. Freigegebene Arbeit wird vollständig umgesetzt,
getestet, committet und gepusht; das Ergebnis wird ehrlich gemeldet.

Gesondert fragen bei: neuen Kosten, Abos oder kostenpflichtigen APIs; neuen Cloud-Diensten oder
Anbietern mit Kosten- oder Datenschutzfolgen; Veröffentlichung persönlicher oder vertraulicher
Daten; rechtlichen oder finanziellen Folgen; unumkehrbarem Löschen wichtiger Daten (auch
Force-Push auf gemeinsame Zweige); Änderungen an Sicherheitsgrenzen oder Berechtigungen, die
Master festgelegt hat; Produktiv-Deployments ohne konkrete Freigabe (auch ein Merge, der
automatisch veröffentlicht). Blockiertes dokumentieren, mit anderer Arbeit weitermachen.

## Architektur-Regeln
- Schichten in `jarvis_core`: config, hardware, audit, policy, agent, api, cli.
  `api` und `cli` dürfen `agent` nutzen, nie umgekehrt.
- Vorhandene Architektur und Patterns erweitern, minimale Diffs, keine toten Dateien.
- Keine parallelen State-Systeme.
- Keine neuen Abhängigkeiten ohne Rückfrage.
- Nur localhost/Tailnet (ADR-003), keine Secrets in Repo, Logs oder Audit.
- Cloud-Modell nur als NVIDIA-Hauptmodell nach ADR-035 (Masters Entscheidung vom 23.12.2026);
  Mail-Inhalte gehen nie an ein Cloud-Modell. Keine weiteren Cloud-Anbieter ohne Rückfrage.
- Audit-Einträge enthalten nie Nachrichteninhalte.

## Qualitätsregeln
Vor jeder Fertigmeldung: pytest, ruff, pyright. Danach berichten:
1. geänderte Dateien
2. Testergebnisse
3. Risiken
4. Git-Checkpoint (Commit und Zweig)

## Kommunikation
Selbstständig arbeiten, kleine technische Entscheidungen selbst treffen, nur bei echten
Architekturfragen nachfragen. Am Ende kurz und präzise berichten.
