# JARVIS Alltag 1.0: das Produkt bis 31.12.2026

Stand 22.12.2026, 13:30. Eine Zeile gilt erst als **COMPLETE**, wenn ich sie am echten Gerät
gesehen habe (Regel aus MASTERAUFTRAG). Ein grüner Test allein zählt nicht.

## Zahlen

- Funktionsstatus insgesamt (docs/FUNKTIONSSTATUS.md): 42 Zeilen, davon 14 COMPLETE (33 %),
  26 PARTIAL, 1 PLANNED (M14, bewusst nicht beauftragt), 1 NOT STARTED (Telefonanrufe, bewusst nicht).
- Alltag 1.0 (die 10 Dinge unten): **1 von 10 COMPLETE**, 6 PARTIAL, 3 nicht gebaut.
- Verbleibende Zeit: 9 Tage (22.12. bis 31.12.). Der PC ist täglich 14:00 bis 22:30 an; nur dann
  geht Live-Prüfung. Vormittags und nachts geht nur Bauen und Testen in der Cloud.

## Die 10 Dinge, Stand, Rest, Ziel

| # | Funktion | Stand heute | Was fehlt | Wer | Ziel COMPLETE |
|---|---|---|---|---|---|
| 1 | Natürliche Stimme, schneller Start | PARTIAL: thorsten gewählt, PC eingestellt, "Einen Moment." eingebaut | Mac: Zeile in jarvis.toml und `jarvis voice setup`; am Mikrofon hören | Master 5 Min, dann ich | 23.12. |
| 2 | Wetter jetzt, morgen, übermorgen | COMPLETE | nichts | | erledigt |
| 3 | Kalender anlegen, löschen, ändern | PARTIAL: live per Text, 46 bis 54 s | fester Befehl ohne Modell (Ziel unter 8 s), Verschieben live, per Stimme | ich | 24.12. |
| 4 | Aufgaben und Erinnerungen | PARTIAL | Live nach Neustart und per Stimme | ich | 23.12. |
| 5 | Gedächtnis nach Neustart | PARTIAL | Aufräumen der Testeinträge, Neustart-Probe | ich | 23.12. |
| 6 | Mail lesen, zusammenfassen, Entwurf, Senden nur nach Ja | PARTIAL: nur Attrappen | App-Passwort des Mailkontos eintragen (`jarvis secrets set`, tippst du selbst) | Master, dann ich | 26.12. |
| 7 | YouTube per Stimme (öffnen, suchen, neuestes Video, stoppen) | nicht gebaut | Werkzeug und feste Befehle, live prüfen | ich | 25.12. |
| 8 | Disziplin-App (Wasser eintragen, nächster Punkt) | PARTIAL: Lesen nur Attrappen | Zugang eintragen (`jarvis secrets set disziplin`), Deploy von jarvis-api (dein Ja), Live-Test | Master, dann ich | 26.12. |
| 9 | Restaurants ohne Webseite finden und Seite bauen | Teile da (Webseite bauen COMPLETE), Ablauf nicht gebaut | Suche nach 5 Betrieben, Webseiten prüfen, Rückfragen, Vorschau; nichts erfinden, nichts veröffentlichen | ich | 29.12. (PARTIAL möglich) |
| 10 | Finanzdaten lesen, mit Quelle und Zeit, ohne Anlageberatung | nicht gebaut | Lese-Werkzeug, feste Antworten | ich | 29.12. |

Dazu läuft ständig: Stabilität (Neustart des Kerns, Neustart des PCs, Mac-Spiegel, Sprachclient und
HUD zusammen). Abnahmetag 30.12. und 31.12.: alle Zeilen einmal frisch am Gerät durchgehen.

## Ehrliche Einschätzung

Bis 31.12. ist machbar: 1 bis 8 als COMPLETE, 9 und 10 mindestens als PARTIAL mit klarer Grenze.
Voraussetzung: Master erledigt bis **24.12.** drei Dinge (Mac-Stimme, Mail-Zugang, Disziplin-Zugang
und Deploy-Ja). Ohne sie bleiben 6 und 8 stehen, egal wie viel ich baue. Der größte Zeitfresser
ist nicht das Bauen, sondern dass das Modell auf der Radeon RX 570 für jede freie Frage 8 bis 40
Sekunden braucht; deshalb baue ich häufige Wünsche als feste Befehle ohne Modell.
