# Mission 12 Stunden (Master, 18.12.2026)

Auftrag von Master: den Entwicklungs-Prompt "JARVIS OS – Ultimate Iron Man Edition" umsetzen, aber an
**unserem** JARVIS (`jarvis-iron-man`), nicht am alten `jarvis-os`. Alles, was geht, übernehmen.

- Beginn: 18.12.2026 17:07, Ende: 19.12.2026 05:07 (zwölf produktive Stunden). Danach läuft die
  Weiterentwicklung weiter; dieses Dokument ist der Fortschrittsstand für jede neue Sitzung.
- Der PC muss laufen. Ohne Strom oder Ruhezustand steht auch die Arbeit.
- Es gelten weiter `CLAUDE.md`, `docs/MASTERAUFTRAG.md` und `docs/TEAM.md`. Zusätzlich gilt aus dem
  Prompt: keine erfundenen Erfolgsmeldungen, keine Tests fälschen, Status je Funktion nur
  COMPLETE (gebaut und getestet), PARTIAL, NOT STARTED, BLOCKED oder PLANNED.
- Git: Commit und Push auf `claude/m14-team` nach grünen Tests (Freigabe Master 16.12.). Nie auf
  `main`, nie Reset, nie `git clean`, nie Branch löschen. JARVIS selbst pusht nur Zweige `jarvis/…`
  nach Masters Ja (Freigabe 18.12.).
- Keine Cloud-Modelle (ADR-003), keine Geheimnisse in Repo, Logs oder Chat. Kein Kauf, keine
  Zahlung, keine ungefragten Mails.

## Reihenfolge (Design zuerst, wie im Prompt)

| Block | Inhalt | Stunden |
|---|---|---|
| 0 | Offene Reste von heute: Testlauf, Push, Mac-Mailprobe | 0,5 |
| 1 | Design: HUD (`hud/`), Holographic Core mit sechs Zuständen, Mission Control | 3,5 |
| 2 | Alltag: "Öffne <Seite>" im Chrome, Bilder und mehrere Tabs (M10.11, M10.12) | 1,5 |
| 3 | Projekte kennen und verbessern (M10.9), Webseite bauen mit Fragerunde (M10.10) | 3 |
| 4 | Sprache natürlicher: Antwortlänge, Wortwahl, Rückfragen, Unterbrechen | 1,5 |
| 5 | Demo und Tester: Startanleitung, Demo-Ablauf, Featureliste, Einschränkungen | 1 |
| 6 | Fortschrittsstand, Messungen, Abschlussbericht | 1 |

Die Reihenfolge darf sich ändern, wenn etwas blockiert (dann steht es unten im Log).

## Was der Prompt verlangt und was es schon gibt

Stand vor der Mission. Statusangaben stehen in `docs/STAND.md` und `docs/CHECKLISTE.md`; hier nur
die Zuordnung.

| Prompt | In unserem JARVIS | Status |
|---|---|---|
| Mission Control, Holographic Core, sechs Zustände | HUD mit Orb, Hologramm, Zustandsring (`hud/src`) | PARTIAL, wird im Block 1 überarbeitet |
| Sprache, Wake Word, Push-to-Talk | `jarvis voice run`, "Hey Jarvis" (PC und Mac bestätigt) | COMPLETE, Feinschliff Block 4 |
| KI lokal, Provider austauschbar, Cloud aus | Ollama, `qwen3.5:4b`, ADR-003 | COMPLETE |
| Gedächtnis | `memory`-Server (SQLite, sqlite-vec) | COMPLETE, Ausbau später |
| Computersteuerung, Browser, Bildschirm | `pc`, `input`, `screen`, `browser`, `pcnode` | PARTIAL |
| Agenten | `/team`, Sub-Agenten; Rollen in M14 | PARTIAL, M14 später (Master 17.12.) |
| Developer Intelligence | Server `forge` (Git, Tests, `claude_task`) | PARTIAL, M10.9 |
| Hintergrundarbeit, Nachtschicht, Routinen | Nachtschicht, Routinen, Wächter | PARTIAL |
| Smartphone, Benachrichtigungen | iPhone-App, ntfy-Push, Sprechtaste | PARTIAL |
| Proaktivität | Heartbeat, Briefing, Wächter | PARTIAL |
| Vision | `screen`-Server, Foto lesen (OCR) | PARTIAL |
| Sicherheit | Policy, Audit, Rückfragen, Fremdinhalt-Regel, Token | COMPLETE |
| Alltagswünsche 18.12. | M10.11, M10.12 fertig; M10.9 gebaut, Einrichtung offen; M10.10 offen | PARTIAL |

## Arbeiter und Aufgabenverteilung (Stand 18.12. 22:00)

Masters Erweiterung (parallele Entwicklung mit Mac, PC und weiteren Arbeitern) gilt. Regeln daraus:
Zentrale bleibt Architekt und integriert; je Arbeiter eigene Dateien und eigener Zweig oder
Worktree; **keine Commits, Pushes, Merges oder Deployments ohne Masters ausdrückliches Ja** (strenger
als die frühere Dauerfreigabe; gilt ab jetzt, bis er etwas anderes sagt). Die Entwicklung hängt nie
am Mac.

| Arbeiter | Aufgabe | Stand |
|---|---|---|
| Zentrale (PC, diese Sitzung) | Blöcke 2 bis 6, Integration, Volltests | M10.9 bis M10.12 gebaut, Stand 0f9e077 (vor der Erweiterung gepusht) |
| MAC Arbeiter | Stand ziehen, Seiten-Befehle am Mac prüfen, Mail-Satz (3,2 s gemessen) | Nachricht gesendet, Antwort offen |
| PC Arbeiter | frei | bei Bedarf Mission-Control-Ansichten (nur `hud/`) |

Bewusst keine weiteren Arbeiter gestartet: der PC trägt Ollama, Core und den 15-Minuten-Volltest;
zusätzliche Sitzungen würden Messungen verfälschen und Dateien überschneiden. Sinnvoll parallel
wären zwei getrennte Bereiche: (1) HUD-Ansichten für "analysiere meinen Computer" (nur `hud/`),
(2) Vorschau der gebauten Webseite (nur `mcp_servers/seiten`). Start nur mit Masters Ja.

Fortsetzen nach Abbruch: diese Datei lesen, `git log`, `docs/STAND.md`; offen sind forge-Eintrag
`webseiten`, Lauf mit echtem Claude Code, Bildrate messen, Block 4 (Sprache), Abschlussbericht.

## Fortschritt

- 20.12. 19:30 Neuer Auftrag "Persönlicher Daily Assistant bis 31.12." (Master): Bestandsaufnahme gemacht, Liste unten. Zuerst Kalender-Erstellung an der Ursache behoben: das Modell übergab `2026-12-2115:00` (ohne T), weil die Werkzeugbeschreibung `JJJJ-MM-TTTHH:MM` wörtlich zeigte; jetzt Beispiel mit T, tolerante Zeitangabe (auch "morgen 15:00") im Kalender und bei Erinnerungen der Notizen. Eval `calendar-create-yes` 3 von 6 vorher, 7 von 8 nachher; `calendar-create-weekday-yes` 6 von 6 bzw. 3 von 4, `calendar-create-details-yes` 4 von 4 (Attrappen, kein echter iCloud-Termin). Nicht live am echten Kalender geprüft. Außerdem: feste Antwort bei Fragen nach dem anderen Rechner (1e2ad71, gepusht), Termine starten nur den Kalender-Server (6,7 s), Spiegel am PC eingeschaltet (Mac schlief, nichts gespiegelt gesehen).

### Offene Punkte bis 31.12. (priorisiert, Stand 20.12. 19:30)
P0 Stabilität auf Geräten: 1 HUD und Autostart nach echtem Windows-Neustart; 2 Sprachclient plus HUD mit echten Sprachbefehlen (braucht AirPods oder `mic_device`); 3 Spiegel mit wachem Mac-Core; 4 Mac schläft und wacht: Wiederverbindung; 5 PC ohne Mac voll nutzbar prüfen; 6 Mac-`pcnode` (Token macht Master).
P0 Alltag: 7 Kalender live am echten iCloud-Kalender (anlegen, ändern, absagen, doppelte verhindern); 8 Aufgaben und Erinnerungen inkl. Neustart; 9 Mail lesen, Entwurf, Versand nur mit Ja; 10 Gedächtnis über Neustarts.
P1: 11 kürzere, natürlichere Sprachantworten, keine IDs; 12 Fehlerverhalten (Ollama oder Kalender nicht erreichbar, Core-Absturz, halb ausgeführte Aktion).
Danach: ADR-033 Schritt 4, M14 und Telefonanrufe NICHT starten (Masters Auftrag).
Größte Risiken: (a) das 4B-Modell scheitert bei Werkzeugargumenten (Zeitformate), (b) nichts davon ist nach einem echten Neustart und mit echter Sprache gesehen, (c) Tempo: Anfragen mit Modell dauern 10 bis 20 s.

Neue Einträge oben. Jede Zeile: Zeit, was, Beleg.

- 20.12. 15:30 Weiter nach Liste: (2) HUD-Release-Build und Autostart im Skript (nicht gestartet, um Master nicht zu stören), (5) Tempo: Ursache der 5 s bei festen Befehlen am Mac gefunden (Hub startet bei jeder Anfrage alle Server), Befehle ohne Server brauchen ihn nicht mehr. Volltest 1935 bestanden, 25 übersprungen, 1 Ausreißer (`test_live_weather`, Live-Modell; allein grün). Push 22c5316 erledigt, MAC Arbeiter hat die festen Befehle am Mac bestätigt.
- 20.12. 15:00 Abstecher auf Masters Wunsch (Architekt hat Vorrang): Variante A "Gehirn auf beiden Geräten" als Spiegel (ADR-034, `agent/spiegel.py`): der PC-Core liest den Statusstrom des Mac-Cores und gibt nur Zustand, Mikrofon, Pegel, Denken und Ansicht an das PC-HUD weiter; HUD unverändert (localhost, kein Token, ADR-024). Der Sprachclient startet am PC nicht mehr automatisch (`-MitStimme`). Live mit Test-Core geprüft, am Mac offen.
- 20.12. 14:40 Masters Antworten umgesetzt (Git weiter nur mit Ja). (1) Webseite mit echten, öffentlichen Daten des Goethe-Gymnasiums Dortmund gebaut (Auftrag 42ddf653, 118 s) und im Browser angesehen; Platzhalter für Logo, Fotos, Impressum, Datenschutz, Tag der offenen Tür. (2) Mit Masters Ja `jarvis.toml` ergänzt (Sicherung `jarvis.toml.bak-20261220-zeitplan`: `claude_list`, Server `system`; live geprüft: Speicher, Umrechnen, Auftragsliste), Tagesfenster 14:00 bis 22:30 über zwei geplante Aufgaben, Stop-Skript, Sprachclient im Startskript. Offen: echter Windows-Neustart (Masters Zeitpunkt), AirPods als Mikrofon, HUD-Autostart.
- 20.12. Dritte Runde nach Masters Liste (Bericht geprüft, Git weiter nur mit Ja). Gebaut und geprüft: (4) Ansichten per Sprache (fester Befehl `Befehl.VIEW`, Ereignis `view`, HUD-Regel "Ansicht"); live am Core alle fünf Sätze ohne Modell. (5) Sprachtext: Mail-Antwort ohne Nummer, Listenstriche und Kennungen nicht vorgelesen. (3) HUD-Bildrate gemessen von PC Arbeiter: 60 fps, GPU 7 bis 11 % (Browser-Pane, kein Tauri). (6) `claude_list` und Bereichssperre im Forge (ADR-033 Schritte 1 und 2). Offen: (1) Webseite mit echten Angaben (braucht Masters Schuldaten), (2) echter Windows-Neustart und Autostart von HUD und Sprachclient (Masters Zeitpunkt und Ja für die Konfiguration).
- 19.12. 15:10 Zweite Runde nach Masters sieben Ergänzungen (Git nur noch mit Ja je Vorgang). (1) Webseiten-Auftrag real getestet, Testlauf mit erfundenen Angaben ("Musterschule Aplerbeck", Auftrag 4d603537): bis zur geöffneten Seite erlebt; Fund beim echten Test: Seite lag im Unterordner, Vorschau suchte nur im Hauptordner, behoben. (2) Neustart: Autostart-Verknüpfung vorhanden, Core mitten im Bau-Auftrag beendet und per Autostart-Skript neu gestartet, Läufer lief weiter; echter Windows-Neustart offen (beendet diese Sitzung, braucht Masters Ja); Sprachclient und HUD starten nicht mit. (3) ADR-033 (Vorschlag) Entwicklungsagenten. (4) Sicherheitsprüfung `docs/SICHERHEITSPRUEFUNG.md`: `/docs` und `/openapi.json` ohne Token abgeschaltet, Tests schrieben die echte Not-Aus-Marke (behoben), Ollama im Tailnet ohne Anmeldung (ACL empfohlen). (5) Test-Core `scripts/tester-core.*`. (6) Zusammenspiel: Smoke-Serie gegen den echten Core, Lücken: `system` am PC nicht eingetragen, Mail am PC nicht eingerichtet (jetzt ehrliche Meldung). (7) `docs/FUNKTIONSSTATUS.md`. Nichts committet seit 811c96b.
- 19.12. 11:00 Vorschau der gebauten Seite: Werkzeug `open_preview` im Server `seiten` (nur `index.html` in Auftragsordnern, Nummer achtstellig, Seiten mit `package.json` ohne `dist` melden "braucht erst einen Build"), fester Befehl "Zeig mir die Vorschau" (letzter Auftrag aus `claude_status`, ohne Modell). Live: Euro-Wellness-Auftrag meldet ehrlich den fehlenden Build (9 s). `jarvis.toml` (Sicherung `jarvis.toml.bak-20261219-vorschau`): `--vorschau-ordner` und `open_preview = "READ"`. Abschlussbericht: `docs/ABSCHLUSSBERICHT-12H.md`. Nicht gemacht: Bildrate messen (braucht sichtbares Fenster), Block 4 Sprache (nichts geändert, Sende-ohne-ID ungeprüft).
- 18.12. 23:10 Bau-Aufträge laufen am PC zum ersten Mal wirklich: Fehler gefunden (Läufer starb mit dem Werkzeug-Server, weil dessen Job beim Schließen alle Kinder beendet; jetzt Start über WMI außerhalb des Jobs, Fehlerdatei, `psutil`-Pfad, neue Regelsyntax von Claude Code). Claude Code am PC angemeldet (Master). Echter Auftrag "Mach Euro-Wellness besser" (d124152e): fertig in rund 2 Minuten, 15 Dateien, drei Verbesserungen (Lazy Loading, Handy-Menü, Beratungsformular verschickte nichts), Ergebnis im Zweig `jarvis/d124152e` des lokalen Klons, nichts hochgeladen. Volltest 1894 bestanden.
- 18.12. 21:50 M10.10 gebaut bis zur Rückfrage: "Bau mir eine Webseite über meine Schule" stellt 8 Fragen, Masters Antwort löst Recherche und den Auftrag an Claude Code aus (mit voller Vorschau). Live am PC geprüft bis "Unbekanntes Projekt 'webseiten'": das lokale Projekt liegt unter `~/jarvis-projekte/Webseiten`, der Eintrag in `jarvis.toml` braucht Masters Ja. M10.9 gepusht (9364a25), `forge`-Block mit Masters Ja eingetragen (Sicherung `jarvis.toml.bak-20261218-forge`), "Mach Euro-Wellness besser" zeigt die Rückfrage mit vollem Auftragstext.
- 18.12. 17:50 Block 2 fertig und am PC echt geprüft (6c33bf9): Server `seiten` mit `open_site`, `open_tabs`, `open_images` (nur http/https, nichts Lokales, höchstens 8 Tabs), feste Befehle "Öffne die Schach-App" (chess.com), "Zeig mir Bilder von ...", "Such mir 3 Autos raus für 5.000 €" (Suche, ein Treffer je Seite, Tabs). Am PC mit dem echten Core: Seite offen in 9 s, Bilder in 9 s, 3 Tabs in 10,6 s. Block `seiten` in `core/jarvis.toml` mit Masters Ja eingetragen (Sicherung `jarvis.toml.bak-20261218-seiten`).
- 18.12. 18:05 Block 3 begonnen (M10.9): `claude_push` (nur Zweig `jarvis/<id>` eines fertigen Auftrags, feste Refspec, nie main, Rückfrage, nie per Stimme), fester Befehl "Mach <Projekt> besser" (Rückfrage mit vollem Auftragstext), ADR-028 ergänzt, Windows-Wettlauf beim Lesen der Statusdatei behoben (zwei Forge-Tests waren im Volllauf sporadisch rot). Die fünf Web-Projekte liegen geklont unter `~/jarvis-projekte`. Offen: forge-Block in `jarvis.toml` (braucht Masters Ja), Test mit echtem Claude Code.
- 18.12. 17:25 Block 0 fast fertig: Voll-Lauf 1863 bestanden, gepusht (670e75a, Mail an mich fest, Sprachtest-Hänger behoben).
- 18.12. 17:25 Block 1 Design: neuer Kern (Grafikkarten-Shader, Leuchtkern, Bogenringe, Skalenring, goldene Funken, Abtastlinie), sechs Zustände (neu: FÜHRT AUS gold, FEHLER rot), Cyan/Gold als Standard, Demo-Modus `?demo`. HUD: 93 Tests, tsc, eslint, Build grün. Bildrate noch nicht auf echter Hardware gemessen (Browser-Fenster im Hintergrund zeigt nur 30).
- 18.12. 17:07 Mission begonnen.
