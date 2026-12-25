# Selbstverbesserung

## Heute
- Tiefenrecherche mit Quellen, YouTube-Untertitel, tägliches News-Briefing (M5.2, M5.3, M5.7).
- Nachtschicht (M7.12): arbeitet Aufträge ab, nur lesen und lokal schreiben, Bericht am Morgen.
- Eigene Skills (M10.2): Vorschlag, Tests, Aktivierung nur mit Masters Freigabe.
- Bauaufträge an Claude Code (ADR-028): immer mit Rückfrage, eigener Zweig, nie per Stimme, nie aus
  der Nachtschicht.
- Update-Prüfung (ADR-027): nur auf Befehl, installiert nichts.

## Ablauf in Stufen
| Stufe | Inhalt | Darf ohne Rückfrage | Status |
|---|---|---|---|
| 1 Finden | Quellen recherchieren | lesen | PARTIAL |
| 2 Prüfen | Aussage belegen, Lizenz, Kosten, Sicherheit, Nutzen | lesen, lokal notieren | NOT STARTED |
| 3 Vorschlagen | Aufgabe mit Quelle und Abnahmekriterium, im Morgenbriefing | lokal notieren | NOT STARTED |
| 4 Bauen | Master sagt Ja, `claude_task` baut im eigenen Zweig | nein | PARTIAL |
| 5 Prüfen und übernehmen | CI, Gegenprüfung, Merge | nein | von Hand |

Stufe 1 bis 3 lassen sich mit den heutigen Rechten bauen. Stufe 4 und 5 ohne Rückfrage würden
ADR-028 und die Policy ändern; das entscheidet Master ausdrücklich (E4). Empfehlung: nicht ändern.

## Grenzen
- Keine Umgehung von Zugriffsschutz, keine privaten Kontoinhalte, keine ungeprüfte Übernahme fremden
  Codes. Fremde Projekte werden gelesen und nachgebaut, Lizenz und Herkunft stehen dabei.
- Ein Auftrag an Claude Code geht in die Cloud und nutzt Masters Abo. Er darf keine privaten Daten
  enthalten.
- Das lokale 4B-Modell schreibt keinen verlässlichen Code. Bauen heißt deshalb Claude Code.
