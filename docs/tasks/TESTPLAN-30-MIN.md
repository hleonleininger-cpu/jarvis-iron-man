# Testplan für den Umbau (höchstens 30 Minuten am Tag)

Stand `claude/v1-zentrale` (aca5330). Kein Punkt gilt als bestanden, bevor er am Gerät lief.
Die Arbeiter am Gerät bereiten vor (Stand einspielen, Einstellungen, Befehle). Master tippt nur die
Schlüssel selbst ein und probiert aus. Einrichtung: `docs/ANLEITUNG-GERAETE.md` auf dem Umbauzweig.
**Vor Tag 1:** Einstellungen und Datenordner beider Geräte sichern. Rückweg ist `claude/v1-kandidat`.

Reihenfolge nach Nutzen: zuerst, was alles andere blockiert. Schlägt ein Tag fehl, bleibt der Rest
liegen, bis der Fehler behoben ist.

## Zeitplan (Master, 28.12.: Version 1.0 bis 31.12.)
Die neun Abnahmeprüfungen mit Status stehen in `TESTPLAN-ABNAHME.md`.
| Datum | Inhalt |
|---|---|
| 28.12. | Tag 1 |
| 29.12. | Tag 2, dazu Disziplin-App einspielen und prüfen |
| 30.12. | Tag 3 und Tag 4 |
| 31.12. | höchstens zwei kleine Wünsche, kurz prüfen, 1.0 festhalten |

Was bis dahin nicht am Gerät lief, wird in 1.0 als PARTIAL ausgewiesen.

## Tag 1: Nichts kaputt, Schlüssel (PC, Mac, iPhone)
Reihenfolge einhalten: Schlüssel erst einschalten, wenn der Mac auf dem neuen Stand ist. Sonst kommt
er nicht mehr an den PC.
1. Umbaustand am PC einspielen, alles aus. Eine Frage, eine Erinnerung, die Anzeige ansehen.
2. Umbaustand am Mac einspielen, alles aus. Eine Frage, eine Erinnerung.
3. iPhone ins Tailnet holen (auch sein Not-Aus braucht danach den Schlüssel).
4. Schlüssel für Mac und iPhone ausgeben und eintragen, dann am PC einschalten.
5. Mac und iPhone bekommen Antworten. Ein Aufruf ohne Schlüssel wird abgelehnt.
6. Not-Aus vom Mac und vom iPhone: Der PC stoppt.

## Tag 2: Mac als Client
1. Mac spricht, der PC antwortet.
2. Anzeige am Mac zeigt den PC; PC-Core beenden: Anzeige meldet „getrennt“.
3. „Öffne Safari am Mac“, Lautstärke, Mitteilung.
4. Sprache zum PC: eine Frage nach „Hey Jarvis“.

## Tag 3: Abbrüche und Reisemodus
1. Lange Frage stellen, am Mac das WLAN aus: Der PC arbeitet weiter, nichts läuft doppelt.
2. Offene Rückfrage, PC-Core neu starten: Es wird nichts ausgeführt.
3. PC aus: Der Mac meldet den Reisemodus und antwortet mit dem lokalen Modell.
4. PC an: zurück zum PC.

## Tag 4: Daten und Foto
1. Umzug nur als Probelauf, Meldung gemeinsam lesen. Echte Daten erst nach eigenem Ja.
2. Abgleich als Probelauf; das Recht `abgleich` bekommt nur der Mac, erst nach eigenem Ja.
3. „Schau mal durch die Kamera“: Fenster am Mac, erst bei Ja ein Foto.

## Ohne PC schon möglich (freiwillig)
Am Mac allein nur der Reisemodus. Er ändert Einstellungen am Mac; vorher sichern.

## Nach jedem Tag festhalten
Was lief, was nicht, mit Uhrzeit. Status in `docs/adr/ADR-046` (Spalte „Gerät“) nachtragen.
