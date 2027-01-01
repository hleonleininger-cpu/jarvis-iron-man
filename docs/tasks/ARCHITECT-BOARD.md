# Architect Board

Gemeinsame Aufgabenliste für Architekt (ChatGPT), Bauer (Claude Code) und Master. Die
Detail-Warteschlange bleibt `docs/WARTESCHLANGE.json`, die Funktionsliste `docs/CHECKLISTE.md`.

Status: COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. Priorität A vor B vor C.
Seit 01.01.2027 gilt für Phase 2 und 3 `ROADMAP-PHASE-2-3.md`, Fortsetzung in
`SESSION-CHECKPOINT.md`. Die Abschnitte A bis C unten sind der Stand vor Version 1.0.0; P1, P3 und P5
gehen in R1 auf, P2 und B3 in S3, P4 und C1 in R4.

## A: Version 1.0
| Nr. | Aufgabe | Abnahmekriterium | Status |
|---|---|---|---|
| A1 | Zweige `v1-netz`, `v1-iphone-sperre`, `v1-buchsaetze`, `v1-neustart`, `v1-abnahme`, `v1-vorlagen`, `pc-v1` zu einem Kandidaten verbinden | Core, HUD, Rust und Windows grün auf dem gemeinsamen Stand | COMPLETE (`claude/v1-kandidat` a6c96e5; CI, Mac mit Core, HUD, Rust grün; Gerätetest ist A2 und A3) |
| A2 | T23 am Mac | jeder Schritt mit Ergebnis und Nachweis; Fehler als Aufgabe erfasst | BLOCKED (N1, N2 bestanden am 26.12.; Rest, wenn Master „Test“ sagt) |
| A3 | T24 am PC | wie A2 | BLOCKED (Master) |
| A4 | Rückfragen am iPhone nach Bildschirmblick (E5) | Terminfrage kommt am iPhone an, Systembefehl nur am Rechner, Test | PARTIAL (gebaut, Test grün; am iPhone offen) |
| A5 | Neustart nach Absturz am PC einrichten (J-023) | Prozess beendet, startet wieder; nach bewusstem Stopp nicht | BLOCKED (Masters Ja) |

## B: Fundament für die Zielarchitektur
| Nr. | Aufgabe | Abnahmekriterium | Status |
|---|---|---|---|
| B1 | ADR "führender Core" nach E1 | ADR angenommen, Plan ohne zweites Datensystem | BLOCKED (E1) |
| B2 | Ansichtsmodus Mac: nur Gehirn, Status, Rückfragen | gleiches HUD, umschaltbar, Test; am Mac gesehen | PARTIAL (`claude/b2-mac-ansicht` 48fd832, HUD-Tests grün, am Mac nicht gesehen; nach 1.0) |
| B3 | Verbesserungsvorschläge im Morgenbriefing (Stufe 1 bis 3) | nachts nur lesen und lokal schreiben, jeder Vorschlag mit Quelle, Kosten, Lizenz | NOT STARTED |
| B4 | Stabiler Stand: Tag, `main` nachziehen, Rückweg proben | Rückrollen einmal durchgeführt und beschrieben | PLANNED (nach A2, A3) |
| B5 | MASTERAUFTRAG an W7 und W8 anpassen | keine Widersprüche zu CLAUDE.md und ADR-035 | PLANNED |
| B6 | Repository nach Version 1.0 auf privat stellen (Master) | privat; ChatGPT über GitHub-Verbindung; Testminuten bedacht | PLANNED |

## P: parallel zu Version 1.0 (Architektenauftrag 26.12., Abschnitt 4 und 5)
Eigene Zweige, standardmäßig aus, nichts davon gefährdet den V1-Kern.

| Nr. | Aufgabe | Abnahmekriterium | Status |
|---|---|---|---|
| P1 | Research-Grundlage ATHENA | öffentliche Quellen und YouTube-Untertitel; Befund mit Quelle, Plausibilität, Kosten, Lizenz, Datenschutz, Nutzen für JARVIS; Fremdtext löst nichts aus; Tests | PARTIAL (mit Attrappen getestet, ohne echtes Modell und Netz; aus) |
| P2 | Pipeline Recherche bis Entwicklungsaufgabe | jeder Schritt nachvollziehbar gespeichert; Bauen nur nach Rückfrage; Tests | NOT STARTED |
| P3 | Persistente Aufgaben auf vorhandener Ablage | Priorität, Worker, Abhängigkeiten, Checkpoint, Fortsetzen nach Neustart, Fehlerprotokoll, Testergebnis; keine Doppelbearbeitung; Tests | PARTIAL (mit Attrappen getestet, ohne echtes Modell) |
| P4 | Agentenrollen und Worker-Koordination | Rolle schränkt nur ein; Test je Rolle | NOT STARTED |
| P5 | Qualitätssystem auf `jarvis_core/evals` | fester Aufgabenbestand, Vergleich zweier Stände (Erfolg, Fehler, Zeit, Werkzeugwahl, Ressourcen); besser nur, wenn messbar | PARTIAL (Vergleich gebaut, noch keine echte Messung) |
| P6 | Oberflächen: PC-Panels, Mac nur Gehirn | Mac-Ansicht siehe B2; PC-Panels lesen nur vorhandene Quellen; keine Tabellenoptik | PARTIAL (B2) |
| P7 | Vorhandene Websuche nach gelesener Mail sperren? | Master am 26.12.: nein, bleibt wie bisher; die Sperre gilt nur für ATHENA | COMPLETE (entschieden, nichts geändert) |

## C: später
| Nr. | Aufgabe | Abnahmekriterium | Status |
|---|---|---|---|
| C1 | Spezialisten als Rollen (`AGENT-SYSTEM.md`) | Rolle schränkt Werkzeuge nur ein; Test je Rolle | NOT STARTED (E3) |
| C2 | HUD-Panels für Aufgaben, Codeänderungen, Testergebnisse | liest vorhandene Quellen, keine neuen Daten | NOT STARTED |
| C3 | Schach-Coach (J-026), nur gegen Bots | siehe `docs/VORLAGE-J-026-SCHACH.md` (Zweig `claude/v1-vorlagen`) | BLOCKED (Freigaben) |
| C4 | Alexa (J-028) | siehe `docs/VORLAGE-J-028-ALEXA.md` (Zweig `claude/v1-vorlagen`) | PLANNED |

## Arbeitsweise
1. Der Architekt formuliert Aufträge mit Nummer und Abnahmekriterium.
2. Master gibt den Text an Claude, oder er steht schon hier.
3. Claude prüft die Machbarkeit, trägt Ablehnung oder Änderung mit Grund ein, baut und berichtet mit
   Zweig, Commit und Prüfergebnis.
4. Der Stand auf GitHub zählt, nicht die Erinnerung eines Chats.
