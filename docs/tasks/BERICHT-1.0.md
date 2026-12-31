# Bericht an den Architekten: Freigabe für Version 1.0 (31.12.2026)

**Bitte um:** grünes Licht für 1.0 oder eine Liste dessen, was vorher noch fehlen muss. Bis zur
Antwort bleibt `main` unverändert.

## Stand

| Was | Commit |
|---|---|
| Version 1.0.0, Zweig `claude/v1-zentrale` | b6386b5 (plus dieser Bericht) |
| Am PC | dd4c3e0 |
| Am Mac | dd4c3e0 |
| Rückweg | PC 4ee9cb7, Mac 4ee9cb7 |

b6386b5 unterscheidet sich von e6d1655 nur durch Versionsnummer und Dokumentation. e6d1655 ändert
gegenüber dd4c3e0 nur den Sprachclient.

## Neu seit dem letzten Bericht

- Athena als fünfter Agent (Planung und Ziele; Termine anlegen und ändern, nicht löschen).
- "Hey Athena/Astra/Neon/Qwen" weckt am Mac, unter dem Schalter `wake_ultron` (ADR-037, Nachtrag).
- Tests schreiben nicht mehr die echte Marke der Klatsch-Geste.

## Automatische Prüfungen

| Wo | Stand | Ergebnis |
|---|---|---|
| Linux (Zentrale) | mit Athena, vor dem Wecken | 4468 bestanden, 54 übersprungen |
| Mac | e6d1655 | 4603 bestanden, 21 übersprungen, 7 abgewählt |
| Windows-PC | dd4c3e0 | 4442 bestanden, 0 Fehler; Live 6 bestanden, 1 übersprungen |
| HUD | b6386b5 | 230 Tests, tsc, eslint |

ruff und pyright ohne Befund.

## Am Gerät (31.12.)

| Test | Ergebnis |
|---|---|
| Teammeeting, "Athena, was steht heute an?" | bestanden |
| Vier Namen wecken am Mac | **nicht geprüft**. Berichtigt 31.12., 15 Uhr: Am Mac lief die ganze Zeit dd4c3e0, das Wecken per Name (e6d1655) war nicht eingespielt. |
| PC-Neustart mit offener Rückfrage | bestanden: Rückfrage beim Herunterfahren abgebrochen, nichts ausgeführt (PC-Audit), Core und HUD von selbst da. Ein spätes "Ja" nach dem Neustart nicht geprüft |
| Mac-WLAN rund 26 s aus während der Antwort | teilweise: kein Abbruch, nichts doppelt, keine Fehler; die Aufgabe am PC war dabei praktisch fertig |

## Offen

- Lange Aufgabe läuft ohne Mac zu Ende; "getrennt"-Anzeige am Mac.
- Reisemodus; Umzug und Abgleich als Probelauf; Foto; iPhone (zurückgestellt).
- Inhalte der Antworten von Astra, Neon und Qwen; Vinted nirgends eingeschaltet.

## Risiken

- Sprecherprüfung am Mac ist aus: Jede Stimme kann wecken. Rückfragen und Policy gelten trotzdem.
- Wecken per Name: Fehlweckungen nur mit künstlichen Stimmen gemessen (48 von 48 Sätzen ruhig).
- PC hängt im WLAN, kurze Aussetzer von 2 bis 4 s kommen vor.
- Ohne Rückfrage freigegeben (Masters Entscheidung): das Startlied samt Pause und Ausblenden.

## Vorschlag

1.0 freigeben, die offenen Punkte als 1.1 führen, zuerst Reisemodus, Umzugsprobe und die lange
Aufgabe ohne Mac.
