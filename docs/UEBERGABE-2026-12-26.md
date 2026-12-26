# Übergabe der Zentrale, 26.12.2026, 00:25 Uhr

Ziel laut Masterplan vom 25.12.: Version 1.0 bis 06.01.2027. 26.-30.12. nur Mac, 01.01. PC-Test, 03.01. Integration.

## Stände auf den Geräten
- PC: 699bade eingespielt, PC ausgeschaltet.
- Mac: 699bade eingespielt seit 25.12., 19:09 Uhr.
- Mac: eine Statusabfrage an den Core blieb zuletzt ohne Antwort, Ursache offen.
- T23 und T24 sind nicht gelaufen. Es gibt keine echte Geräteabnahme.

## Zweige (keiner davon ist eingespielt oder in claude/m14-team)
| Zweig | Commit | Inhalt | Geprüft | Status |
|---|---|---|---|---|
| claude/m14-team | 699bade | Teststand | CI, PC, Mac grün | Stand für T23/T24 |
| claude/pc-v1 | b308169 | Overlay, Mac-Platz, doppelte Gewohnheiten | PC, Mac, CI grün | PARTIAL |
| claude/v1-netz | 184b121 | host/phone_host nur localhost/Tailnet | Linux, PC, Mac, CI grün | PARTIAL |
| claude/v1-iphone-sperre | efb37e8 | Handy ohne Bildschirm/Kamera, keine freien Befehle von fern | Linux, PC, Mac, CI grün | PARTIAL |
| claude/v1-buchsaetze | 776bc86 | J-027 Satz merken | de12a50: PC, Mac, CI grün. 776bc86: CI grün, keine Gegenprüfung auf PC und Mac | PARTIAL |
| claude/v1-neustart | 02da380 | J-023 Neustart nach Absturz (Windows) | CI grün; Windows-Gegenprüfung von 02da380 nicht gemeldet; am PC nichts eingerichtet | PARTIAL |
| claude/v1-abnahme | 466d725 | docs/ABNAHME-T23-T24.md, 58 Schritte | nur Doku | fertig |
| claude/v1-vorlagen | 106313d | Vorlagen J-026 Schach, J-028 Alexa | nur Doku | PLANNED |
| claude/m14-team-i1gguy | dieser Commit | Warteschlange J-026 bis J-028, diese Übergabe | nur Doku | |

Die Zweigpaare liessen sich ohne Textkonflikt verbinden (Mac-Arbeiter, ältere Commits). Alle zusammen sind nicht getestet.

"PARTIAL" heisst hier: gebaut und mit Attrappen geprüft, nicht am Gerät.

## Masters Entscheidungen vom 24./25.12.
- Vom iPhone kein Bildschirm, keine Kamera, keine freien Systembefehle (auch nicht vom Mac an den PC).
- Kurzbefehle und Bau-Aufträge bleiben von fern erlaubt, mit Rückfrage.
- Netzwerkgrenze verschärfen: freigegeben. J-023: freigegeben; die geplante Aufgabe am PC ändern braucht noch sein Ja.
- Schach: Hilfe nur gegen Bots, nie gegen Menschen.

## Offene Fragen an Master
1. Sollen harmlose Rückfragen wieder am iPhone ankommen, nachdem JARVIS auf den Bildschirm geschaut hat? Heute nicht, bis "/neu" oder sechs Stunden Ruhe. Empfehlung: ja.
2. phone_token = false bleibt möglich (Entscheidung 17.12.) und widerspricht der neuen Regel. Am PC ist das Token an.
3. Gespeichertes (Notizen, Termine, Gedächtnis, Scans) trägt keine Herkunft und ist vom Handy lesbar.
4. J-026: Änderungen an der Schach-Coach-App und neuer Zugriff der App auf den Core.
5. Checkliste: 129 Haken, belegt höchstens 111.

## Nächste Schritte
- 26.-30.12.: T23 am Mac in Abendblöcken (ABNAHME-T23-T24.md).
- Zweige zu einem Kandidaten zusammenführen und als Ganzes prüfen (Core, HUD, Rust, Windows).
- 01.01.: T24. 03.01.: Integration nach claude/m14-team.
- Blockiert ohne Zugänge: Telegram, Mail, Disziplin-App, Notion, NVIDIA. Börsendaten: keine Quelle.
