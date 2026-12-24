# Plan: Modellsteuerung (J-015)

Stand 24.12.2026. Nur ein Plan, es wurde kein Cloud-Modell aufgerufen. Grundlage sind ADR-020
(Router) und ADR-035 (NVIDIA als Hauptmodell).

## Reihenfolge

| Stufe | Wer antwortet | Wann | Stand |
|---|---|---|---|
| 1 | niemand, fester Befehl | Der Satz ist eindeutig (Wetter, Termine, Timer, Apps, Kurse ...) | läuft |
| 2 | lokales Modell `qwen3.5:4b` | alles andere, und immer bei Mail, Bildschirm, Zwischenablage und Kamera | läuft |
| 3 | NVIDIA nach ADR-035 | Gespräch ohne Mail-Inhalte, bei Ausfall zurück zu Stufe 2 | gebaut, Schlüssel fehlt |
| 4 | Claude (Sonnet, Opus) | nur Bau-Aufträge über Claude Code, jedes Mal mit Masters Ja | läuft über Forge |

Claude als Gesprächsmodell ist nicht gebaut. Es wäre ein neuer Anbieter mit Kosten und braucht vorher
Masters Entscheidung.

## Regeln

1. Zuerst der feste Befehl. Jeder Satz, den Master oft sagt, soll dort landen.
2. Mail-Inhalte, Bildschirmtext und Kamerabilder gehen nie in die Cloud, auch nicht im Verlauf.
   Kalender, Notizen und Gedächtnis gehen mit Stufe 3 an NVIDIA (Masters Entscheidung, ADR-035).
3. Nachgesehenes kommt aus einem Werkzeug. Behauptet das Modell etwas ohne Werkzeug, steht ein Hinweis
   darunter.
4. Fällt Stufe 3 aus, antwortet Stufe 2, und das HUD zeigt, welches Modell geantwortet hat.
5. Kein automatischer Wechsel auf ein kostenpflichtiges Modell.

## Was gemessen wird

| Messpunkt | Womit | Heute |
|---|---|---|
| Anteil ohne Modell | Testsätze vom 25.12. abhaken: fester Befehl oder Modell | offen |
| Zeit bis zur Antwort | T22, je Satz drei Läufe | offen |
| Qualität | `jarvis evals run`, 57 Aufgaben, gleicher Stand, je Modell zwei Läufe | 4b: 37 und 39, 7b: 40 und 38 (14.12.) |
| Tempo | `jarvis evals tempo` | 4b am PC 18,7 Token je Sekunde (14.12.) |

## Nächste Schritte

1. 25.12.: Beim Test notieren, welche Sätze beim Modell landen und wie lange das dauert.
2. Bis 28.12.: Die häufigsten davon als feste Befehle bauen.
3. NVIDIA: Der kostenlose Testzugang verlangt Volljährigkeit, untersagt persönliche und vertrauliche
   Daten und schließt den Dauerbetrieb aus (ADR-035, Stand 23.12.). Das Konto legt deshalb eine
   volljährige Person an. Ob das zu JARVIS im Alltag passt, muss Master vor dem Einschalten
   entscheiden; Version 1.0 läuft auch ohne.
