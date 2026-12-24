# Abnahme Version 1.0

Grundlage: `AUFTRAG-V1.0.md`, Abschnitte 2 und 6. Stand 24.12.2026, 16 Uhr, PC-Arbeiter.
Die Statuswerte sind Vorschläge. Abgehakt wird in `CHECKLISTE.md` erst nach Masters Test.

**Termin:** Master testet am **25.12.**, nicht am 26.12. wie im Auftrag (seine Ansage vom 24.12.).
Der 26.12. ist für Nachtests frei, der 27.12. für Korrekturen. Ablauf: T24 in `ANLEITUNG-TEST.md`.

## 1. Bestandsaufnahme

### Was wo läuft

| Ort | Stand | Bemerkung |
|---|---|---|
| PC, Core und HUD | f4d2d72 | läuft seit 24.12. 14:41, Arbeitsordner sauber |
| Mac, Core und HUD | 6ac6e93 | Angabe des Mac-Arbeiters |
| Gemeinsamer Zweig `claude/m14-team` | 82c1786 | noch nirgends eingespielt |
| `main` | 81bea19 (09.11.) | 451 Commits hinter `claude/m14-team` |

### Wie die Stände zusammenhängen

f4d2d72 (PC) ist in 82c1786 enthalten, ebenso b8f8e2d (Masters Gerätetest vom 23.12.) und 6ac6e93
(Mac). Kein lokaler Commit fehlt auf GitHub.

| Zweig | Commit | Inhalt | Nächster Schritt |
|---|---|---|---|
| `claude/pc-pilot-ansichten` | siehe `STAND.md` | Pilot über mehrere Ansichten, Wechselkurse, Betriebe ohne Webseite, Hinweis bei erfundenem Nachsehen, dieser Bericht | nach grüner Prüfung in `claude/m14-team` |
| `claude/m17-mac` | 62cfff9 | Zeiger am Mac, "Schreib in TextEdit: ...", Handstopp endet nach 5 Minuten | vom Mac-Arbeiter geprüft (3656 bestanden, 20 übersprungen), im PC-Zweig enthalten |
| `claude/m14-team-i1gguy` | 8b384ce | Auftrag für Version 1.0 | im PC-Zweig enthalten |

Auf dem PC gibt es außerdem den Arbeitsordner `wip/team` (1539777) und einen Git-Stash ("PC:
tasklist-Bytes…") aus früheren Sitzungen. Beides ist unangetastet.

**Warum wartet 82c1786 auf ein Ja?** Die Zusammenführung nicht, sie ist erledigt. Offen ist nur das
Einspielen auf dem PC. Das ist ein Neustart von Masters laufendem JARVIS und braucht nach
`CLAUDE.md` seine eigene Freigabe.

**CI war rot.** Seit dem Zeiger (b11fbc4) scheiterte auf GitHub der Linux-Teil an zwei Typangaben in
`tests/test_input_pointer.py`; die Linux-Tests liefen deshalb nicht mehr. Der Windows-Teil und das
HUD waren grün. Lokal fiel es nicht auf, weil pyright unter Windows nur Windows prüft.

### Checkliste

129 fertig, 52 gebaut, 14 offen (davon 5 Entscheidungen). Die Belege der 129 fertigen Punkte sind
maschinell geprüft: Alle genannten Commits liegen im Zweig, alle genannten Dateien gibt es, mit einer
Ausnahme (M3.10 nennt `Hologram.tsx`, das HUD wurde seitdem neu gebaut). Bei 47 fertigen Punkten
steht kein Beleg in der Zeile (vor allem M6, M7, M9, M13). Das heißt nicht, dass sie nicht gehen,
aber sie sind heute nicht neu geprüft.

**Als fertig markiert, aber nach der Definition im Auftrag noch nicht COMPLETE.** 26 der 129 Punkte
schreiben in ihrer eigenen Zeile, dass sie nur mit Attrappen liefen oder ein echter Lauf fehlt. Für 8
davon gibt es inzwischen einen echten Lauf (Audit des PCs, ohne Inhalte, oder `STAND.md`):

| Punkt | Beleg für den echten Lauf |
|---|---|
| M2.1 Wake Word | am Mac, `STAND.md` 12.12. |
| M4.1 Windows-Knoten | open_app 7-mal, set_volume 7-mal erfolgreich, zuletzt 23.12. |
| M5.5 Browser | browser_open 5-mal, browser_click einmal; browser_read noch nie erfolgreich |
| M6.1 Kalender | Anlegen 5-mal, Ändern einmal, Löschen 5-mal, zuletzt 22.12. Welcher Kalender es war, steht dort nicht |
| M6.6 Gewohnheiten | Anlegen und Abhaken je einmal, 8.12. |
| M6.8 Modi | 18 Wechsel, zuletzt 22.12. |
| M6.11 Musik | Pause, Suche und "Was läuft" erfolgreich; spotify_play noch nie bestätigt |
| M8.1 iPhone | T19 Punkt 1 bestanden, 17.12. |

Die anderen 18 zählen bis zu einem echten Lauf als PARTIAL: M1.13, M1.14, M1.16 (Wirkung mit echtem
Modell), M2.5, M2.6, M2.10 bis M2.13 (Stimme), M3.1, M3.3 (Masters Urteil zu Optik und Klang), M6.2,
M6.3, M6.5, M6.9 (Notion), M6.4 (Mail), M6.7 (Befehle wie "Suit Up"), M8.5 (iPhone-Automationen).
COMPLETE sind damit höchstens 111 von 129. Die Haken in der `CHECKLISTE.md` sind nicht geändert.

**Offen (9):** M2.14 Mikrofon-Zentrale am Mac, M11.1 und M11.3 (werden so nicht gebaut, ADR-041),
M12.1 bis M12.3 Smart Home, M16.1 PC-Core im Tailnet, M17.19 Handy-App (später), M17.20 Bug-Bounty.

**Entscheidungen von Master (5):** Messenger-Kanal (mit Telegram seit 23.12. praktisch entschieden),
Smart-Home-Geräte, Websuche DuckDuckGo oder SearXNG, Cloud-Budget, welches Gerät.

### Warteschlange

| Nr. | Status | Stand |
|---|---|---|
| J-012 Restaurant ohne Webseite | PARTIAL | Suche, Auswahl und Fragerunde gebaut, aus. Ein Durchlauf bis zur Vorschau fehlt |
| J-013 Börsendaten lesen | PARTIAL | Wechselkurse der EZB gebaut, aus. Aktien und DAX: keine freie Quelle ohne Konto gefunden |
| J-015 Modellsteuerung | PARTIAL | Plan steht (`PLAN-MODELLSTEUERUNG.md`), Messung am 25.12. |

## 2. Die 70 übersprungenen Tests

Gezählt am PC, 24.12. abends, am zusammengeführten Stand 23e9bd8 (69 automatische und 1 Live-Test).
Derselbe Lauf: 3576 Tests bestanden, keiner rot, dazu 6 von 7 Live-Tests und 120 HUD-Tests. Kein übersprungener Test verdeckt einen
bekannten Fehler.

| Anzahl | Tests | Grund | Wo sie laufen |
|---|---|---|---|
| 29 | `test_mac_skripte`: Variablen in AppleScript | braucht `osascript` | nur am Mac |
| 4 | `test_mac_skripte`: Skripte übersetzen | braucht `osacompile` | nur am Mac |
| 12 | `test_camera_scan` (7), `test_camera_server` (4), `test_apple_server` (1) | braucht `/bin/sh` | Mac, Linux-CI |
| 4 | `test_voice_hand` | braucht `/bin/sh` | Mac, Linux-CI |
| 3 | `test_input_mac_pointer` | braucht eine Shell (2) oder den Übersetzer vom Mac (1) | Mac, 2 davon auch Linux-CI |
| 2 | `test_hub_lifecycle` | Prozessliste über `/proc` | Linux-CI |
| 7 | `test_akademie_server` (3), `test_memory_vault` (2), `test_backup`, `test_files_server` | Windows erlaubt Verknüpfungen nur mit Adminrechten oder Entwicklermodus | Linux-CI |
| 2 | `test_flows`, `test_heartbeat` | prüfen das Verhalten außerhalb von Windows | Linux-CI |
| 5 | `test_voice_doctor`, `test_voice_speaker` (3), `test_telegram_bot` | Sprachpakete nicht im Prüfordner | am PC nachgeholt, bestanden |
| 1 | `test_voice_engines` (ganze Datei) | wie oben | am PC nachgeholt, 2 Fälle rot (siehe unten) |
| 1 | `test_live_notion` | kein Notion-Token | erst mit Masters Token |

**Browser:** Vier Tests mit echtem Browser waren bis heute auch übersprungen und laufen jetzt am PC mit.
Sie suchten das Chromium, das eine frühere Sitzung am 9.12. geladen hat. Es
liegt nur im privaten Bereich der Claude-App und startet von dort nicht. Das laufende JARVIS ist
nicht betroffen, es benutzt Edge.

**Sprache:** Mit den Paketen und Modellen des PCs liefen 112 Tests: 110 bestanden, 2 scheitern, weil
die englische Stimme (`en_GB-northern_english_male-medium`) nicht geladen ist. Für
Deutsch fehlt nichts; englische Antworten liest der PC bis dahin mit der deutschen Stimme vor. Nachladen
(63 MB, kostenlos): `uv run jarvis voice setup` im Ordner `core`.

## 3. Die 52 gebauten Punkte

COMPLETE heißt: gebaut, getestet, am Zielgerät geprüft, kein kritischer Fehler. BLOCKED heißt: Es
fehlt etwas, das nur Master geben kann. T22 bis T24 stehen in `ANLEITUNG-TEST.md`.

| Gruppe | Punkte | COMPLETE | PARTIAL | BLOCKED |
|---|---|---|---|---|
| A Start und Oberfläche | 8 | 3 | 5 | 0 |
| B Voice und Kamera | 6 | 0 | 6 | 0 |
| C Werkzeuge und Schnittstellen | 15 | 0 | 9 | 6 |
| D Agenten und Pilot | 15 | 4 | 10 | 1 |
| E Guardian und Geräteverbindung | 8 | 2 | 5 | 1 |
| zusammen | 52 | 9 | 35 | 8 |

### A. Start und Oberfläche

| Punkt | Status | Was fehlt |
|---|---|---|
| M10.11 "Öffne <Seite>" | COMPLETE | am PC gelaufen (18.12., zuletzt 23.12.) |
| M10.12 Bilder und mehrere Tabs | COMPLETE | am PC gelaufen (18.12., je ein Lauf); kurz wiederholen |
| M17.21 Gehirn links, App rechts | COMPLETE | von Master am 23.12. an Mac und PC geprüft |
| M14.3 Board je Agent | PARTIAL | im HUD ansehen |
| M14.5 Meeting-Ansicht | PARTIAL | im HUD ansehen |
| M17.3 Sofortbefehle, Bildschirm beschreiben | PARTIAL | "Was ist auf meinem Bildschirm?" am PC (T24) |
| M17.11 Oberfläche wie Ultron | PARTIAL | schwebende Kugel verschieben, Desktop-App ansehen |
| M17.13 Name Ultron | PARTIAL | "Hey Ultron" mit echter Stimme; Master entscheidet über den Namen |

### B. Voice und Kamera

| Punkt | Status | Was fehlt |
|---|---|---|
| M11.2 Gesten | PARTIAL | nur der Handstopp ist gebaut, nie mit echter Kamera |
| M11.4 Blatt scannen | PARTIAL | nie mit echter Kamera, nicht eingeschaltet (T23) |
| M14.4 Teammeeting mit Stimmen | PARTIAL | anhören |
| M15.7 Tempo | PARTIAL | Zeiten per Stimme messen (T22, T24) |
| M17.10 Kamera-Fragen, Handstopp | PARTIAL | nie mit echter Kamera (T23); getippt im HUD geht ein Foto auch ohne "Hey Jarvis", mit Rückfrage |
| M17.12 Stimme, Stimmerkennung, Sprachen | PARTIAL | Stimmerkennung ist am PC aus und nicht angelernt |

### C. Werkzeuge und Schnittstellen

| Punkt | Status | Was fehlt |
|---|---|---|
| M8.8 Messenger-Kanal | BLOCKED | wie M17.9 |
| M17.9 Telegram | BLOCKED | Bot, Token und `chat_id` von Master (T24) |
| M17.15 WhatsApp, SMS, Discord | BLOCKED | Freischaltung am Mac; für Discord Bot und Token |
| M15.6 Disziplin-App schreiben | BLOCKED | Zugang ist am PC nicht gesetzt; vier Abrufe scheiterten (21. und 22.12.) |
| M16.5 Disziplin-App und JARVIS | BLOCKED | wie M15.6 |
| N3 Notion-Helfer | BLOCKED | Notion-Token von Master |
| M14.8 Vinted-Bestand | PARTIAL | in keiner `jarvis.toml` eingeschaltet |
| M15.4 Mac steuern | PARTIAL | Freischaltung und Probe am Mac |
| M15.5 Freie Befehle am Mac | PARTIAL | Freischaltung und Probe am Mac |
| M16.4 Downloads über den PC | PARTIAL | nicht eingeschaltet |
| M17.4 PC-Pflege | PARTIAL | Nutzungszeit läuft; Autostart und Temp-Dateien nie mit Ja ausgeführt |
| M17.8 Gmail, Google-Kalender, Briefing | PARTIAL | Briefing läuft (5 Aufrufe); Gmail und Google-Kalender ohne Zugang |
| M17.14 Weitere Quellen | PARTIAL | GitHub-Meldungen laufen; der Rest braucht Masters Konten |
| M17.16 Suche in Dateien und Anhängen | PARTIAL | Datei-Server am PC und Mailkonto nicht eingerichtet |
| M17.18 Befehle am PC mit Rückfrage | PARTIAL | eingeschaltet; bisher nur mit Nein geprüft |

### D. Agenten und Pilot

| Punkt | Status | Was fehlt |
|---|---|---|
| M1.18 Modellentscheidung | COMPLETE | gemessen und entschieden (`STAND.md`, 14. bis 16.12.) |
| M14.1 Tempo auf anderem Rechner | COMPLETE | an PC und MacBook gemessen (`STAND.md`, 14.12.) |
| M15.8 Recherchebericht | COMPLETE | `RECHERCHE-ASSISTENTEN.md`; ohne Live-Quellen geschrieben |
| M17.2 Vergleich mit Ultron | COMPLETE | `ULTRON-VERGLEICH.md`, heute ergänzt |
| M17.1 NVIDIA als Hauptmodell | BLOCKED | Schlüssel fehlt, das lokale Modell antwortet. Der Testzugang verlangt Volljährigkeit und schließt Dauerbetrieb aus (ADR-035) |
| M10.3 "Frag das Team" | PARTIAL | nie mit echtem Modell |
| M10.9 Projekte verbessern | PARTIAL | ein Lauf mit Claude Code von Anfang bis Ende |
| M10.10 "Bau mir eine Webseite" | PARTIAL | Testlauf am 19.12. bis zur geöffneten Seite; ein echter Auftrag fehlt |
| M14.2 Rollen | PARTIAL | nie mit echtem Modell |
| M14.6 Übergaben | PARTIAL | am Gerät ansehen |
| M14.7 Eval-Aufgaben fürs Team | PARTIAL | nie mit echtem Modell gelaufen |
| M15.1 Messsatz mit 40 Aufträgen | PARTIAL | Ausgangsmessung |
| M17.6 Pilot Windows | PARTIAL | an echten Fenstern (T24), das Wichtigste morgen |
| M17.7 Pilot Mac | PARTIAL | an echten Fenstern (T23) |
| M17.17 Eigenen Code erweitern | PARTIAL | Auftrag wurde gezeigt, mit Ja nie gelaufen |

### E. Guardian und Geräteverbindung

| Punkt | Status | Was fehlt |
|---|---|---|
| M16.0 PC-Daten | COMPLETE | gemessen am 14.12. |
| M17.5 Mac zu PC über Tailscale | COMPLETE | von Master am 23.12. geprüft |
| M16.6 Meldung am Handy | BLOCKED | ntfy ist am PC nicht eingerichtet; Probe am iPhone |
| M12.4 Wächter fürs Heimnetz | PARTIAL | nicht eingeschaltet, lernt danach drei Tage |
| M15.2 Ehrliche Erfolgsmeldung | PARTIAL | heute um erfundenes Nachsehen erweitert; Probe mit echtem Fehler fehlt |
| M15.3 Bestätigen am iPhone | PARTIAL | Probe am Gerät |
| M16.2 Mac nutzt das PC-Modell | PARTIAL | Probe mit ausgeschaltetem PC, Eintrag am Mac |
| M16.3 "Öffne/suche" am PC | PARTIAL | Öffnen am 23.12. von Master geprüft, Suchen nicht |
