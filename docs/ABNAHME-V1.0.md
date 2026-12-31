# Abnahme Version 1.0

## Freigabe 31.12.2026

**Version 1.0.0 ist von Master freigegeben**, nach eigenem Test (Klatschstart und eine Frage).
Die Empfehlung des Architekten war, erst nach zwei Belegen freizugeben; Master hat anders
entschieden. Beide sind offen:

1. Sprecherprüfung am Mac ist aus: Jede Stimme in Hörweite kann Privates abfragen und den PC
   bedienen (Einzelheiten: `tasks/NACHBERICHT-1.0.md`).
2. Lange Aufgabe bei getrenntem Mac ist am Gerät nicht nachgewiesen.

## Stand 31.12.2026

**Am Gerät bestanden:** Teammeeting mit Athena; "Athena, was steht heute an?"; nach PC-Neustart kommt JARVIS von selbst wieder, die offene Rückfrage hat nichts ausgeführt
(im PC-Audit bestätigt); WLAN-Trennung während der Antwort ohne Abbruch und Doppeltes.

**Nur teilweise oder offen:** Wecken per Name am Mac (noch nicht eingespielt), lange Aufgabe ohne Mac, "getrennt"-Anzeige am Mac, Reisemodus, Umzug und
Abgleich (Probelauf), Foto, iPhone (zurückgestellt), Inhalte von Astra, Neon und Qwen, Vinted
(nicht eingeschaltet). Einzelheiten: `tasks/TESTPLAN-ABNAHME.md`, `CHECKLISTE.md`.

Alles Weitere unten ist der Stand vom 24.12.

Grundlage: `AUFTRAG-V1.0.md`, Abschnitte 2 und 6. Stand 24.12.2026, 16 Uhr, PC-Arbeiter.
Die Statuswerte sind Vorschläge. Abgehakt wird in `CHECKLISTE.md` erst nach Masters Test.

**Termin:** Master testet am **25.12.**, nicht am 26.12. wie im Auftrag (seine Ansage vom 24.12.).
Der 26.12. ist für Nachtests frei, der 27.12. für Korrekturen. Ablauf: T24 in `ANLEITUNG-TEST.md`.

## 1. Bestandsaufnahme

### Was wo läuft

| Ort | Stand | Bemerkung |
|---|---|---|
| PC, Core und HUD | 699bade | eingespielt 24.12. 23:11, nach Masters Ja; Core geprüft (/health), HUD noch nicht von Master; `kurse` und `kunden` eingeschaltet |
| Mac, Core und HUD | 699bade | seit 25.12. 19:09 (Angabe des Mac-Arbeiters) |
| Gemeinsamer Zweig `claude/m14-team` | 699bade | gleich mit dem PC, bleibt bis nach T23 und T24 so |
| `claude/pc-v1` | 699bade, dazu Overlay (2d7a673) und Mac-Platz (0c3d449) | nur Zweig, nach dem Test zusammenführen |
| `main` | 81bea19 (09.11.) | 451 Commits hinter `claude/m14-team` |

### Wie die Stände zusammenhängen

f4d2d72 (PC) ist in 82c1786 enthalten, ebenso b8f8e2d (Masters Gerätetest vom 23.12.) und 6ac6e93
(Mac). Kein lokaler Commit fehlt auf GitHub.

| Zweig | Commit | Inhalt | Nächster Schritt |
|---|---|---|---|
| `claude/pc-pilot-ansichten` | siehe `STAND.md` | Pilot über mehrere Ansichten, Wechselkurse, Betriebe ohne Webseite, Hinweis bei erfundenem Nachsehen, dieser Bericht | in `claude/m14-team` enthalten |
| `claude/m17-mac` | a40d9b9 (am Mac läuft 5b4ed57) | Zeiger am Mac, "Schreib in TextEdit: ...", Handstopp endet nach 5 Minuten, vorderste App sicher erkannt | vom Mac-Arbeiter geprüft (3752 bestanden, 22 übersprungen, 0 rot), derselbe Stand wie der PC-Zweig |
| `claude/m14-team-i1gguy` | 8b384ce | Auftrag für Version 1.0 | im PC-Zweig enthalten |

Auf dem PC gibt es außerdem den Arbeitsordner `wip/team` (1539777) und einen Git-Stash ("PC:
tasklist-Bytes…") aus früheren Sitzungen. Beides ist unangetastet.

**Was wartet auf ein Ja?** Die Korrekturen vom Abend. Sie liegen nur im gemeinsamen Zweig und kommen
nach dem Testtag auf die Rechner:

- Gesprochenes "Abbrechen" beendet die Fragerunde zur Webseite (d5c9c58).
- Getrennte AirPods: Das HUD zeigt "Mikrofon aus", JARVIS sucht sie alle 2 s neu (216c05e, 285bced). Nur mit
  Attrappen geprüft; das Neueinlesen der Geräte lief an beiden Rechnern mit der echten Bibliothek.
- "Was ist auf meinem Bildschirm?" sieht hinter das HUD, das "Hey Jarvis" als Vollbild nach vorne holt.
  Vorher beschrieb er sich selbst. Am PC mit eigenen Testfenstern geprüft, nicht mit echten Programmen.
- Der PC merkt nach 45 s, wenn der Mac verstummt, und verbindet neu (0f6a3c5).
- Stürzt am Mac der Core oder die Sprachsteuerung ab, startet das Startskript sie neu (8bbe46d). Am PC
  gibt es das nicht (J-023).
- Ist der PC aus oder schläft er, sagt der Mac das nach 5 statt bis zu 80 s (cd3379a).
- Die Handy-Seite merkt nach 45 s, wenn die Verbindung verstummt, und verbindet neu (J-022). Mit
  nachgestellter Verbindung geprüft, nicht am iPhone.
- Der Pilot fragt vor dem Tippen, wenn er kein Eingabefeld erkennt (J-021, Masters Ja vom 24.12.). Es
  könnte ein Bezahlfeld sein. Bei erkannten Feldern tippt er wie bisher ohne Rückfrage. Zellen in
  Tabellenprogrammen meldet Windows nicht als Feld, dort fragt er also auch. Am PC zählte
  bisher eine ganze Webseite als Feld, das ist mit behoben. Nur mit Attrappen geprüft.

**Ein Test konnte die echte Maus und Tastatur bekommen.** Im Volltest um 19:26 Uhr wurde ein
Pilot-Test einmal rot. Der Esc-Wächter eines früheren Tests lief im Hintergrund weiter und holte sich
die echte Windows-Steuerung, der nächste Test arbeitete damit statt mit der Attrappe. Er suchte ein
Fenster "TextEdit", fand keins und brach ab. Im Betrieb kommt das nicht vor. Behoben: Der Wächter holt
sich nie selbst eine Steuerung und endet mit seinem Test.

**CI war rot.** Seit dem Zeiger (b11fbc4) scheiterte auf GitHub der Linux-Teil an zwei Typangaben in
`tests/test_input_pointer.py`; die Linux-Tests liefen deshalb nicht mehr. Der Windows-Teil und das
HUD waren grün. Lokal fiel es nicht auf, weil pyright unter Windows nur Windows prüft.

### Checkliste

129 fertig, 52 gebaut, 14 offen (davon 5 Entscheidungen). Die Belege der 129 fertigen Punkte sind
maschinell geprüft: Alle genannten Commits liegen im Zweig, alle genannten Dateien gibt es, mit einer
Ausnahme (M3.10 nennt `Hologram.tsx`, das HUD wurde seitdem neu gebaut). Bei 47 fertigen Punkten
steht kein Beleg in der Zeile. Alle 47 haben automatische Tests, und die liefen heute am
zusammengeführten Stand durch:

| Punkte | Tests |
|---|---|
| M0.1, M0.3, M0.4, M0.6 | `test_chat_api`, `test_audit`, `test_policy`, `test_confirm_flow`, `test_ollama_check`, `test_live_ollama` |
| M0.8 | der ganze Lauf, ruff, pyright, CI |
| M1.5, M1.16, M13.2 | `test_netguard`, `test_agent_tools`, `test_audit` |
| M5.1, M5.5, M5.8 | `test_websearch_server`, `test_live_websearch`, `test_browser_server`, `test_weather_server`, `test_live_weather` |
| M6.1 bis M6.4 | `test_calendar_server`, `test_notion_server`, `test_mail_server`, `test_mail_lock` |
| M6.5 bis M6.9 | `test_notion_server`, `test_befehle`, `test_modi` |
| M6.10, M6.11 | `test_nachricht_vorbereiten`, `test_spotify_server` |
| M7.1 bis M7.3, M7.5 bis M7.7 | `test_routinen`, `test_briefing`, `test_heartbeat` |
| M7.4, M7.9, M7.11 | `test_heartbeat` |
| M7.8, M7.10, M7.12 | `test_reminders`, `test_befehle`, `test_muster`, `test_nachtschicht` |
| M8.5 | `test_web_and_token` |
| M9.2 bis M9.5 | `test_akademie_server`, `test_lernstand`, `test_camera_scan` |
| M13.3 bis M13.6, M13.8, M13.9 | `test_backup`, `test_wiederaufbau`, `test_evals_run`, `test_evals_verlauf`, `test_fehler`, `test_updates`, `test_waechter` |
| N1, N2 | `test_notes_server`, `test_kunden_server` |

Ein grüner Test ersetzt keinen echten Lauf.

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
| J-012 Restaurant ohne Webseite | PARTIAL | Suche, Auswahl und Fragerunde am 24.12. am laufenden PC-JARVIS durchlaufen (50 s, als Text). Per Stimme und bis zur Vorschau fehlt |
| J-013 Börsendaten lesen | PARTIAL | Wechselkurse der EZB laufen am PC (als Text geprüft). Aktien und DAX: keine freie Quelle ohne Konto gefunden |
| J-015 Modellsteuerung | PARTIAL | Plan steht (`PLAN-MODELLSTEUERUNG.md`), Messung am 25.12. |

## 2. Die 72 übersprungenen Tests

Gezählt am PC, 24.12. abends, am zusammengeführten Stand samt Behebung unten: 71 automatische und 1
Live-Test. Letzter voller Lauf am PC (b983cb0, 24.12. abends; danach kam nur b60556c vom Mac dazu, dort 3789 bestanden, 22 übersprungen, 0 rot): 3660 Tests bestanden, 71 übersprungen, 0 rot.
Von den 7 Live-Tests bestanden 6, einer braucht den Notion-Token. Dazu 120 HUD-Tests vom Nachmittag, am
HUD hat sich seitdem nichts geändert.

| Anzahl | Tests | Grund | Wo sie laufen |
|---|---|---|---|
| 29 | `test_mac_skripte`: Variablen in AppleScript | braucht `osascript` | nur am Mac |
| 4 | `test_mac_skripte`: Skripte übersetzen | braucht `osacompile` | nur am Mac |
| 12 | `test_camera_scan` (7), `test_camera_server` (4), `test_apple_server` (1) | braucht `/bin/sh` | Mac, Linux-CI |
| 4 | `test_voice_hand` | braucht `/bin/sh` | Mac, Linux-CI |
| 3 | `test_input_mac_pointer` | braucht eine Shell (2) oder den Übersetzer vom Mac (1) | Mac, 2 davon auch Linux-CI |
| 7 | `test_akademie_server` (3), `test_memory_vault` (2), `test_backup`, `test_files_server` | Windows erlaubt Verknüpfungen nur mit Adminrechten oder Entwicklermodus | Linux-CI |
| 3 | `test_mac_start` | braucht `bash` (Startskript vom Mac) | Mac, Linux-CI |
| 1 | `test_input_mac` | fragt am echten Mac ab, ob er gesperrt ist | nur am Mac |
| 2 | `test_flows`, `test_heartbeat` | prüfen das Verhalten außerhalb von Windows | Linux-CI |
| 5 | `test_voice_doctor`, `test_voice_speaker` (3), `test_telegram_bot` | Sprachpakete nicht im Prüfordner | am PC nachgeholt, bestanden |
| 1 | `test_voice_engines` (ganze Datei) | wie oben | am PC nachgeholt, 2 Fälle rot (siehe unten) |
| 1 | `test_live_notion` | kein Notion-Token | erst mit Masters Token |

**Ein übersprungener Test hat einen Fehler verdeckt.** Zwei Tests in `test_hub_lifecycle` prüfen, ob
die Werkzeug-Server nach einer Anfrage beendet sind. Sie liefen nur unter Linux. Am 24.12. fielen am
laufenden PC 72 übrig gebliebene Prozesse auf: Bricht der Client die Verbindung ab (etwa beim
Unterbrechen einer Sprachanfrage), blieben alle 18 Server liegen, je Abbruch 36 Prozesse und knapp
1 GB zugesagter Speicher, bis zum Neustart. Ursache: Der Abbruch wurde in jeder Runde neu an die laufende
Anfrage weitergereicht und störte ihr Aufräumen. Behoben, mit drei neuen Tests; die zwei alten laufen
jetzt auch unter Windows und am Mac. Am PC nach dem Einspielen nachgemessen: 44 Prozesse während der
Antwort, nach zwei Abbrüchen jedes Mal wieder 4 wie vorher.

**Browser:** Vier Tests mit echtem Browser waren bis heute auch übersprungen und laufen jetzt am PC mit.
Sie suchten das Chromium, das eine frühere Sitzung am 9.12. geladen hat. Es
liegt nur im privaten Bereich der Claude-App und startet von dort nicht. Das laufende JARVIS ist
nicht betroffen, es benutzt Edge.

**Sprache:** Mit den Paketen und Modellen des PCs liefen am Abend 118 Tests: 116 bestanden, 2
scheitern, weil die englische Stimme (`en_GB-northern_english_male-medium`) nicht geladen ist. Einer
öffnet ihre Datei direkt. Im anderen liest deshalb die deutsche Stimme einen englischen Satz vor, und die
Erkennung schwankt (einmal grün, einmal rot). Dieser Test war außerdem rot, weil als Sprache fest
Deutsch eingestellt ist; das ist in bfe9b8c berichtigt. Für Deutsch fehlt nichts; englische Antworten
liest der PC bis dahin mit der deutschen Stimme vor. Nachladen (63 MB, kostenlos):
`uv run jarvis voice setup` im Ordner `core`.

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
| M17.3 Sofortbefehle, Bildschirm beschreiben | PARTIAL | "Was ist auf meinem Bildschirm?" am PC (T24), mit dem eingespielten Stand nur nach "Öffne ..." |
| M17.11 Oberfläche wie Ultron | PARTIAL | schwebende Kugel verschieben, Desktop-App ansehen |
| M17.13 Name Ultron | PARTIAL | "Hey Ultron" mit echter Stimme; Master entscheidet über den Namen |

### B. Voice und Kamera

| Punkt | Status | Was fehlt |
|---|---|---|
| M11.2 Gesten | PARTIAL | nur der Handstopp ist gebaut, nie mit echter Kamera |
| M11.4 Blatt scannen | PARTIAL | nie mit echter Kamera, nicht eingeschaltet (T23) |
| M14.4 Teammeeting mit Stimmen | PARTIAL | anhören |
| M15.7 Tempo | PARTIAL | Zeiten per Stimme messen (T22, T24) |
| M17.10 Kamera-Fragen, Handstopp | PARTIAL | nie mit echter Kamera (T23); getippt im HUD geht ein Foto auch ohne "Hey Jarvis", immer mit Rückfrage; das bleibt so (Master am 24.12. im Mac-Chat, Angabe des Mac-Arbeiters) |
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
| M17.1 NVIDIA als Hauptmodell | BLOCKED | Schlüssel fehlt, das lokale Modell antwortet. Der Testzugang schließt Dauerbetrieb aus (ADR-035) |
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
