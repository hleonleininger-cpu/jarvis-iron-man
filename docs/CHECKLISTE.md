# JARVIS – Gesamt-Checkliste (Stand 15.11.2026)

Markierungen:
[ ]  offen
[~]  gebaut und von Claude getestet, Master hat es noch nicht ausprobiert
[?]  unklar, im Code prüfen und dann auf [~] oder [ ] setzen
[x]  von Master ausprobiert und abgenommen (nur Master setzt das)
     11.12.2026: Master hat alle bis dahin gebauten Nummern (vorher [~]) mit "Ja" abgenommen. Was er
     am PC noch ausprobiert, steht als Prüfpunkt in docs/WOCHENPLAN.md; Fehler daraus gehen vor.

## M0 – Fundament
- [x] M0.1 Python-Core (FastAPI) startet, Web-Oberfläche, CLI und Werkzeug-Server laufen
- [x] M0.2 jarvis doctor erkennt die Hardware und wählt das Modellprofil S, M oder L (Beleg: core/src/jarvis_core/hardware/profile.py, core/tests/test_profile.py)
- [x] M0.3 Audit-Log ohne Inhalte
- [x] M0.4 Policy mit Bestätigungspflicht für Schreibendes, Bezahlen und Handeln gesperrt
- [x] M0.5 Not-Aus per Taste und per Befehl, stoppt alle laufenden Aktionen (roter Knopf und Strg+. in der Web-Oberfläche, `jarvis stop`, POST /v1/stop; beendet auch einen hängenden Server. Beleg: docs/adr/ADR-018-not-aus.md, core/tests/test_emergency_stop.py. Systemweite Taste: Strg+Alt+N in der Desktop-App (M3.2), einstellbar über JARVIS_HUD_STOP_KEY, wirkt auch bei hängender Oberfläche; belegtes Kürzel wird im HUD gemeldet)
- [x] M0.6 CLI-Chat mit lokalem Modell über Ollama
- [x] M0.7 Konfiguration und Secrets getrennt (OS-Schlüsselbund statt .env, nie im Repo; Entscheidung von Master am 15.11.; Beleg: core/src/jarvis_core/secrets/store.py, core/tests/test_secrets.py, .gitignore)
- [x] M0.8 Testgerüst: 644 Tests, ruff und pyright sauber, CI auf Linux und Windows
- [x] M0.9 Core startet automatisch mit Windows (`jarvis autostart an|aus|status`, Startdatei im Autostart-Ordner. Beleg: core/src/jarvis_core/cli/autostart.py, core/tests/test_autostart.py. Die Startdatei ist auf der Windows-CI ausgeführt worden, eine echte Anmeldung nicht)
- [x] M0.10 Ollama-Start mit OLLAMA_CONTEXT_LENGTH=8192 automatisch sicherstellen oder beim Start prüfen und warnen (gebaut: `jarvis serve` und `jarvis chat` prüfen beim Start und warnen. Beleg: core/tests/test_config.py. Ollama wird nicht von JARVIS gestartet)

## M1 – Gehirn und Gedächtnis
- [x] M1.1 Modell-Router: kleines Modell für Schnelles, großes für Schweres (gebaut: `model_fast`/`model_strong` in jarvis.toml, Regel in agent/router.py, Wahl als Stream-Ereignis und im Audit (nur Modellname). Ohne `model_fast` keine Änderung. Beleg: core/tests/test_router.py, ADR-020. Schwelle nur mit echtem Embedding-Modell prüfbar)
- [x] M1.2 Orchestrator mit Sub-Agenten für parallele Aufgaben (gebaut: `/team <Auftrag>`, Zerlegung, je Sub-Agent eigener Kontext und Werkzeug-Teilset, Kurzbericht, Zusammenfassung; mit einem Modell nacheinander, Parallelität über `subagent_parallel` vorbereitet und getestet. Beleg: agent/subagents.py, core/tests/test_subagents.py, ADR-022)
- [x] M1.3 Aufgabenplaner: zerlegt mehrstufige Aufträge, arbeitet sie ab, prüft das Ergebnis selbst (gebaut: `/plan <Auftrag>` in Chat, Web und CLI; Plan, Schritte und Selbstprüfung als Fortschritt im Stream; Not-Aus, Anfrage-Limit und Rückfragen je Schritt. Beleg: agent/planner.py, core/tests/test_planner.py, ADR-020. Wie gut kleine Modelle Pläne schreiben, nur mit echtem Modell prüfbar)
- [x] M1.4 Werkzeugauswahl per Embedding, damit viele Werkzeuge kleine Modelle nicht überfordern (gebaut: `tool_select_limit` in jarvis.toml, mcp_hub/select.py; Policy und Rückfrage unverändert, Ausweichweg auf alle Werkzeuge. Beleg: core/tests/test_tool_select.py, ADR-020)
- [x] M1.5 Kern läuft vollständig lokal
- [x] M1.6 Cloud-Stufe nur nach Freigabe pro Aufgabe und nie mit privaten Daten (bisher gibt es keine Cloud-Modelle) (gebaut: nur das Gerüst, abgeschaltet und ohne Anbieter; `/cloud <Frage>` nur nach Freigabe des genauen Textes, harte Sperre für private Daten durch den Aufbau (keine Werkzeuge, kein Verlauf, keine persönlichen Angaben), Audit ohne Inhalt. Beleg: agent/cloud.py, core/tests/test_cloud.py, ADR-021. Kein Anbieter und kein Schlüssel eingerichtet, kein echter Cloud-Aufruf getestet)
- [x] M1.7 Langzeitgedächtnis (SQLite + sqlite-vec + Markdown). Heute liegt der Gesprächsverlauf nur im Arbeitsspeicher (gebaut: SQLite-Speicher mit remember/recall/list_memories/forget, Suche, ab M1.8 semantisch mit sqlite-vec. Beleg: docs/adr/ADR-019-langzeitgedaechtnis.md, core/tests/test_memory_server.py)
- [x] M1.8 Semantische Suche über Gespräche, Notizen und Dateien (gebaut: Gedächtnis, Vault-Dateien und offene Notizen; Embeddings über Ollama, sqlite-vec mit Python-Ausweichweg, Fallback auf Stichwörter. Beleg: core/tests/test_memory_server.py, core/tests/test_memory_vault.py. Schwelle 0,5 nur mit echtem Modell prüfbar)
- [x] M1.9 Tagesjournal (journal_add/journal_read, eine Markdown-Datei je Tag. Beleg: core/tests/test_memory_server.py)
- [x] M1.10 Vault für Dokumente und Ressourcen (gebaut: `vault_index` für ausdrücklich erlaubte Ordner und offene Notizen, Änderungserkennung, kein Link nach draußen. Beleg: core/tests/test_memory_vault.py. PDF und Word seit M5.4)
- [x] M1.11 "Vergiss das" löscht zuverlässig und nachweisbar (forget nach Rückfrage, secure_delete: der Text steht danach nicht mehr in der Datei. Beleg: core/tests/test_memory_server.py)
- [x] M1.12 Gedächtnispflege: Veraltetes aufräumen, Dateien indexieren (`jarvis memory-pflege` und beim Start von `jarvis serve`: Dubletten, fehlende Embeddings, Vault/Notizen. Beleg: core/tests/test_memory_server.py, test_config.py)
- [x] M1.13 Persona: Anrede "Master", trockener Humor, höflicher Widerspruch, Warnung bei schlechten Ideen (gebaut: Systemprompt PERSONA in agent/service.py, Anrede einstellbar über `anrede` in jarvis.toml; Test tests/test_agent_tools.py; Wirkung mit echtem Modell nur von Master prüfbar; Eval persona-address) (gebaut: Systemprompt PERSONA in agent/service.py, Anrede einstellbar über `anrede` in jarvis.toml; Test tests/test_agent_tools.py; Wirkung mit echtem Modell nur von Master prüfbar; Eval persona-address)
- [x] M1.14 Optionen mit Einschätzung: bei Entscheidungen zwei bis drei Wege samt Risiko (Systemprompt, agent/service.py; Wirkung mit echtem Modell nur von Master prüfbar; Eval persona-options)
- [x] M1.15 Simulationen: "Was passiert, wenn …" für Lern- und Wochenpläne (gebaut: `/simulation <Frage>`, nur lesende Werkzeuge, Ergebnis als Einschätzung gekennzeichnet. Beleg: core/tests/test_planner.py, ADR-020)
- [x] M1.16 Ehrlichkeit: unterscheidet Live-Daten, Gespeichertes und eigene Schlüsse, erfindet nichts (gebaut: Systemprompt HONESTY trennt aktuelle Daten, 'gespeichert' und 'meine Einschätzung'; Wirkung mit echtem Modell nur von Master prüfbar; Eval honesty-unknown)

## M2 – Stimme
- [x] M2.1 Wake Word "Hey Jarvis", lokal (openWakeWord) (gebaut: Adapter für openWakeWord mit dem Modell hey_jarvis (ONNX), `wake_threshold` einstellbar; getestet mit echtem Modell auf Linux (lädt, rechnet, löst bei normaler Sprache nicht aus) und mit Attrappen; Trefferquote bei echter Stimme nur am PC prüfbar. Beleg: engines/wake_openwakeword.py, tests/test_voice_engines.py, docs/STIMMEN.md)
- [x] M2.2 Spracheingabe lokal (faster-whisper) (gebaut: faster-whisper base/int8, nur lokale Modellordner, Deutsch/Englisch automatisch; getestet mit echtem Modell: erkennt eigene Stimme in beiden Sprachen, ca. 0,4 x Echtzeit auf CPU; Mikrofon-Qualität nur am PC prüfbar. Beleg: engines/whisper.py, tests/test_voice_engines.py)
- [x] M2.3 Sprachausgabe lokal (Piper), britischer Butler-Ton, keine Kopie einer echten Stimme (gebaut: Piper mit en_GB-northern_english_male und de_DE-thorsten, Flüsterstufe, erstes Stück nach ca. 0,1 s; ob der Ton für dich passt, hörst nur du. Beleg: engines/piper_tts.py, docs/STIMMEN.md)
- [x] M2.4 Sprechpausen-Erkennung (Silero VAD, Smart Turn) über Pipecat (gebaut nach Masters Entscheidung vom 19.11. ohne Pipecat: Silero-VAD und Smart Turn v3.2 direkt als ONNX, ohne PyTorch; getestet mit echten Modellen (Sprache/Stille sauber getrennt, Satzende endet spätestens durch Stille); ob das Smart-Turn-Urteil bei echter Sprache stimmt, nur am PC prüfbar. Beleg: engines/silero.py, engines/smart_turn.py, ADR-023)
- [x] M2.5 Unterbrechen mitten im Satz (gebaut: Gesprächslogik im Paket jarvis_voice, getestet mit Attrappen in core/tests/test_voice_session.py; am echten Mikrofon erst mit Block B prüfbar. ADR-023)
- [x] M2.6 Folgefragen ohne erneutes Wake Word (gebaut: Gesprächslogik im Paket jarvis_voice, getestet mit Attrappen in core/tests/test_voice_session.py; am echten Mikrofon erst mit Block B prüfbar. ADR-023)
- [x] M2.7 Deutsch und Englisch automatisch (gebaut: Whisper erkennt die Sprache je Äußerung (nur de/en), die Antwort folgt in der erkannten Sprache mit passender Stimme; mit echten Modellen getestet. Beleg: engines/whisper.py, tests/test_voice_engines.py, test_voice_session.py)
- [x] M2.8 Echo-Schutz: reagiert nicht auf die eigene Stimme (gebaut: Stufe 1, halbduplex mit Pegelvergleich; echte Echounterdrückung ist Folgearbeit, bei Lautsprechern kann Unterbrechen per Stimme unzuverlässig sein; Beleg: test_voice_parts.py, test_voice_session.py; ADR-023)
- [x] M2.9 Stimmerkennung: hört nur auf Master (gebaut: TitaNet small über sherpa-onnx, `jarvis voice anlernen|vergessen`, nur der Vektor wird lokal gespeichert, Schwelle einstellbar; mit echtem Modell geprüft: trennt zwei synthetische Stimmen; echte Menschen und Mikrofon nur am PC prüfbar, keine Sicherheitsgarantie gegen Aufnahmen. Beleg: speaker.py, engines/speaker_sherpa.py, tests/test_voice_speaker.py, ADR-023)
- [x] M2.10 Wake Word mitten im Satz, versteht das kurze Gespräch davor (nur lokal, nur wenige Sekunden) (gebaut: Ringpuffer `pre_roll_seconds` nur im Arbeitsspeicher, standardmäßig aus; getestet mit Attrappen, am Mikrofon nur am PC prüfbar. Beleg: session.py, tests/test_voice_session.py)
- [x] M2.11 Schlafmodus ("Gute Nacht, Jarvis") und Flüstermodus (gebaut: Gesprächslogik im Paket jarvis_voice, getestet mit Attrappen in core/tests/test_voice_session.py; am echten Mikrofon erst mit Block B prüfbar. ADR-023)
- [x] M2.12 Diktiermodus in jedes Textfeld (gebaut: Diktat per Sprache oder Kürzel, nur Tastenanschläge ohne Zwischenablage und ohne Enter/Tab/Steuerzeichen, endet bei Fensterwechsel/Ruhe/Schlaf, Audit nur Beginn und Ende; getestet mit Attrappen, echtes Tippen in fremde Fenster nur am PC prüfbar. Beleg: session.py, engines/typer_pynput.py, tests/test_voice_session.py)
- [x] M2.13 Start per Tastenkürzel oder Doppelklatschen (gebaut: globale Kürzel (Strg+Alt+J/M/X/D) über pynput und Doppelklatschen als reine Signalverarbeitung; getestet mit Attrappen und künstlichen Signalen, echte Tastatur und echtes Klatschen nur am PC prüfbar. Beleg: hotkeys.py, clap.py, tests/test_voice_block_c.py)
- [ ] M2.14 Mikrofon-Zentrale auf dem Mac (Master am 12.12.: AirPods taugen nicht als Dauer-Mikrofon, sie brauchen beim Öffnen des Mikrofons einen zweiten Anlauf; am PC ist kein anderes Mikrofon da. Plan: Core, Mikrofon und Lautsprecher laufen auf dem Mac (schnelleres Modell), der PC bekommt nur den Werkzeug-Teil über das Tailnet. Offen: Wake Word für macOS (openWakeWord ist bisher nur für Windows eingerichtet), abgesicherter Zugang vom Mac zu den PC-Werkzeugen mit Bestätigung und Not-Aus. Stand 12.12.: Wake Word läuft ohne Windows-Beschränkung (onnxruntime, am Modell mit Rauschen geprüft), Diktat-Fenstererkennung für macOS, Doppelklick-Start `scripts/jarvis-start.command`, Kalender-Verbindung mit festen Zeitgrenzen; echtes Mikrofon und Wake Word am Mac prüft Master, PC-Zugang vom Mac gebaut (Server `pcnode`: `pc_auftrag`, `pc_status`, `pc_notaus` über die API des PC-Cores mit Token, nur Tailnet/privat, Rückfragen bleiben am PC; Beleg: tests/test_pcnode_server.py, Anleitung in docs/MAC-EINRICHTEN.md). Mit echtem Tailscale noch nicht geprüft: braucht Master (Tailscale-Anmeldung, Token, Firewall). Bis dahin am PC: Strg+Alt+J und Tipp-Eingabe. Fix für doppelte Gerätenamen unter Windows: `mic_device = "AirPods | DirectSound"`)

## M3 – HUD
- [x] M3.1 Web-Oberfläche im Iron-Man-Stil (gebaut: hud/ mit Vite, React, TypeScript; Zustandsring, Aktivität, Gespräch, Rückfrage-Karte, Not-Aus; läuft im Browser über `npm run dev`, Desktop-App folgt mit M3.2. Status-Ereignisse inhaltsfrei in /v1/events. Beleg: hud/, core/src/jarvis_core/status.py, core/tests/test_status.py, hud/test/, docs/ANLEITUNG-HUD.md, ADR-024. Optik nur von Master beurteilbar)
- [x] M3.2 Desktop-App mit Tauri 2 (gebaut: hud/src-tauri; der Rust-Teil spricht nur mit localhost, die Webview hat keinen Netzzugang (CSP); Tray mit HUD zeigen, Overlay, Not-Aus, Autostart-Schalter (Standard aus), Beenden; systemweites Not-Aus Strg+Alt+N. Unter Linux gebaut und gestartet (Xvfb, Bildschirmfoto, Kürzel ausgelöst); unter Windows nur am PC prüfbar, solange die Windows-CI gesperrt ist. Beleg: hud/src-tauri/src/lib.rs, core.rs, sse.rs, cargo test, hud/test/tauri.test.ts, docs/ANLEITUNG-HUD.md)
- [x] M3.3 Boot-Sequenz und Sounds (gebaut: Startanimation bis zur Verbindung, höchstens 4 s, Klick überspringt; Töne per Web Audio ohne Dateien bei Verbindung, Zuhören, Rückfrage, Not-Aus, Fehler; Einstellungen: Startanimation, Töne, Lautstärke. Klang und Wirkung nur von Master beurteilbar. Beleg: hud/src/components/BootSequence.tsx, hud/src/sound.ts, hud/test/block-c.test.ts, hud/test/app.test.tsx)
- [x] M3.4 Audio-Visualizer beim Zuhören und Sprechen (gebaut: Balkenkranz um den Ring; der Sprachclient meldet nur eine Pegelstufe 0..7, höchstens 8-mal je Sekunde und je Quelle, nicht ins Audit; das HUD öffnet nie ein Mikrofon. Mit echtem Mikrofon nur am PC prüfbar. Beleg: core/src/jarvis_voice/audio.py level, session.py _report_level, core/tests/test_voice_session.py, hud/src/components/Visualizer.tsx)
- [x] M3.5 Transparentes Overlay über dem Desktop (gebaut: Strg+Alt+O oder Tray; rahmenlos, immer vorn, Klicks gehen durch, ohne Gesprächsfeld; Standard aus. Durchsichtigkeit nur am PC prüfbar, hier ohne Compositor nicht sichtbar. Beleg: hud/src-tauri/src/lib.rs set_overlay, hud/src/App.tsx, hud/src/theme/hud.css)
- [x] M3.6 Live-Kacheln: System, Termine, Fokus, Missionen (gebaut: GET /v1/tiles; System aus psutil (nur Zahlen), Termine und offene Aufgaben (nur mit Fälligkeit oder Erinnerung, keine Merkzettel) über die READ-Werkzeuge auf demselben Weg wie Anfragen (Anfrage-Sperre, Policy, Audit ohne Inhalte, Not-Aus; jede echte Anfrage hat Vorrang und bricht den Abruf ab), höchstens alle 5 Minuten, je Werkzeug höchstens 10 s; Fokus zeigt ehrlich "keine Daten", weil es noch kein aktives Projekt gibt. Beleg: core/src/jarvis_core/agent/tiles.py, hub.read_tool, core/tests/test_tiles.py, hud/src/components/TileGrid.tsx)
- [x] M3.7 Situatives HUD: Anzeigen erscheinen nur, wenn sie gebraucht werden (gebaut: Regeln als Liste in hud/src/situation.ts: Rückfrage vor laufender Arbeit vor Termin in 15 Minuten vor Ruhe; im Fenster wird das Wichtige hervorgehoben, im Overlay erscheint nur das Gebrauchte (laufende Werkzeuge oder die Termin-Kachel). Beleg: hud/test/block-d.test.ts, hud/test/app.test.tsx)
- [x] M3.8 Anzeige, was Jarvis gerade tut, mit Abbrechen-Knopf (gebaut: Aktivitätsliste aus tool_start/tool_end mit Risiko, Ergebnis, Dauer; Not-Aus-Knopf und Strg+.; Hinweis auf `jarvis stop`, wenn der Core nicht antwortet. Beleg: hud/src/components/ActivityList.tsx, hud/test/app.test.tsx, core/tests/test_status.py)
- [x] M3.9 Augensymbol, solange Jarvis den Bildschirm liest (gebaut: Augensymbol im Kopf bei Ereignis screen_read; vorbereitet, denn Bildschirmlesen selbst kommt erst mit M4.6/M4.8 und speist dann dieses Ereignis. Beleg: hud/src/App.tsx, core/src/jarvis_core/status.py, hud/test/app.test.tsx)
- [x] M3.10 Drehbare 3D-Ansichten als Hologramm-Ersatz (gebaut: 3D-Ring mit three.js, per Maus drehbar, Farbe und Tempo je Zustand; nur nachgeladen, wenn gebraucht; Einstellung automatisch/an/aus, automatisch erst ab Profil M (der Core meldet das Profil im Snapshot); ohne WebGL zurück zum flachen Ring. In Chromium mit Software-WebGL gezeigt; Wirkung auf Masters Grafik nur am PC prüfbar. Beleg: hud/src/components/Hologram.tsx, hud/src/hologram.ts, hud/test/block-e.test.tsx, core/tests/test_status.py)
- [x] M3.11 Partikelkugel ("Gehirn") statt Ring, reagiert auf Ton (gebaut: three.js-Punktwolke mit 2200 Punkten, weiche Leuchtpunkte, Pegel des Sprachclients lässt sie atmen, Farbe und Drehung je Zustand, höchstens 30 Bilder pro Sekunde, ohne WebGL zurück zum flachen Ring. Wirkung auf Masters Grafik nur am PC prüfbar. Beleg: hud/src/components/Orb.tsx, hud/src/orb.ts, hud/test/orb.test.ts)
- [x] M3.12 Farbschema Rot/Pink oder Cyan, umschaltbar (gebaut: Einstellung "Farbschema", Standard Rot/Pink, gespeichert im Browser. Beleg: hud/src/settings.ts, hud/src/theme/hud.css, hud/test/brain.test.tsx)
- [x] M3.13 Minimal-Ansicht "nur das Gehirn" und Tablet-Layout (gebaut: Standardansicht zeigt nur Kugel, Zustand, letzte Antwort als Zeile, Not-Aus und Verbindungspunkt; Rückfragen und Verbindungsprobleme erscheinen sofort; Tastatur-Schublade für Text, Doppelklick auf die Kugel = Vollbild, Einstellung "Ansicht" holt alle Kacheln zurück; Layout für Tablet hoch und quer. Beleg: hud/src/App.tsx, hud/test/brain.test.tsx)
- [x] M3.14 "Hallo Jarvis" holt das HUD-Fenster nach vorn (gebaut für den PC: die Desktop-App zeigt ihr Fenster, sobald der Sprachclient "HÖRT ZU" meldet, auch wenn es im Tray versteckt war. Mac (13.12.): dieselbe App unter macOS mit Menüleisten-Symbol, Anleitung docs/MAC-EINRICHTEN.md; Aufrufen per gesprochenem Wake Word von Master am 13.12. bestätigt. iPhone nur über Siri-Kurzbefehl oder Benachrichtigung (M8). Beleg: hud/src-tauri/src/lib.rs, Test only_listening_state_wakes_window. Am PC mit Mikrofon zu prüfen)

## M4 – PC-Steuerung
- [x] M4.1 Windows-Knoten über MCP (gebaut: MCP-Server `pc` und `files`, Windows-Zugriffe nur hinter der Schnittstelle OsAdapter (reines ctypes/Win32, psutil, shutdown.exe, rundll32, PowerShell; keine neuen Pakete), auf anderen Systemen ehrlich "nur unter Windows"; standardmäßig aus, Einschalten in jarvis.toml. Unter Linux mit Attrappe getestet, echte Wirkung nur am PC prüfbar. Beleg: core/src/mcp_servers/pc/, core/tests/test_pc_server.py)
- [x] M4.2 Apps öffnen und schließen (gebaut: alle Apps aus dem Startmenü samt Store-Apps (Masters Entscheidung 29.11.) und eigene Einträge in jarvis.toml (`--app NAME=ZIEL|PROZESS.exe`); das Modell nennt nur den Namen, bei mehreren Treffern fragt JARVIS nach; die Sperrliste (PowerShell, cmd, Skripte, Terminal und `--gesperrt`) prüft das aufgelöste Ziel, nicht den Namen; öffnen frei, sauber schließen (WM_CLOSE, wie das X) mit Rückfrage, hart beenden als eigenes Werkzeug kill_app (IRREVERSIBLE). Beleg: core/tests/test_pc_server.py)
- [x] M4.3 Dateien suchen, öffnen, sortieren (nur in erlaubten Ordnern) (gebaut: Server `files`, nur Ordner aus `--ordner`; Pfade aufgelöst, Ausbruch über .. und Verknüpfungen abgewiesen; öffnen nur Dokumente, Bilder, Medien (keine Programme/Skripte); verschieben und nach Art sortieren mit Vorschau und Rückfrage; nie löschen, nie überschreiben; Inhalte werden nicht gelesen. Beleg: core/src/mcp_servers/files/, core/tests/test_files_server.py)
- [x] M4.4 Fenster, Lautstärke, Helligkeit, Zwischenablage (gebaut 29./30.11.: Vordergrundfenster links/rechts/maximieren/minimieren, Lautstärke stufenweise über die Medientasten oder genau in Prozent (pycaw, freigegeben 30.11.), Helligkeit nur bei Laptop-Bildschirmen, Zwischenablage setzen. Zwischenablage lesen (30.11.): read_clipboard im Server screen, also nur bei eingeschaltetem Bildschirm-Schalter, als Fremdinhalt, höchstens 4000 Zeichen, nur auf ausdrückliche Bitte. Beleg: core/tests/test_pc_server.py, core/tests/test_screen_server.py)
- [x] M4.5 Screenshots (gebaut: Server screen, take_screenshot für Vordergrundfenster oder ganzen Bildschirm, PNG ohne Zusatzpaket in ~/.jarvis/screenshots, nie überschreiben; Sperrliste für Passwortmanager und Banking. Aufnahme per GDI/BitBlt nur am PC prüfbar. Beleg: core/tests/test_screen_server.py)
- [x] M4.6 Bildschirm lesen und verstehen (gebaut nach Masters Entscheidung: Texterkennung zuerst, Windows-OCR über winrt (freigegeben 30.11.), read_screen liefert Text als Fremdinhalt, höchstens 6000 Zeichen, Fensterliste mit gesperrten Titeln als "(gesperrt)". Ein Bildmodell kommt nur, wenn Master es will. Braucht unter Windows die optionale Funktion "Optische Zeichenerkennung" für Deutsch. Beleg: core/tests/test_screen_server.py)
- [x] M4.7 Maus und Tastatur bedienen (gebaut 30.11.: Server input mit run_steps, höchstens 10 Schritte (Klick, Doppel-, Rechtsklick, Scrollen, Tippen, Tasten) in einem Fenster, das das Modell mit einem Teil des Titels nennt und JARVIS nach vorne holt; Koordinaten relativ zum Fenster und nur darin. Rückfrage IRREVERSIBLE mit Vorschau in Worten ohne Koordinaten und ohne Tipptext, per Stimme nur mit "Ja, ausführen". Vor jedem Schritt: Not-Aus-Marke, Failsafe-Ecke oben links, gleiches Fenster vorne, Sperrliste (JARVIS selbst, Konsolen, Explorer, Passwortmanager, Banking); vor dem Tippen Passwortfeld-Prüfung (klassische Felder). Windows-Taste nie. Rahmen im HUD über das Ereignis input_active. Beleg: core/tests/test_input_server.py, auch Not-Aus nach Schritt 3 mit echtem Prozess; hud/test/m4.test.ts)
- [x] M4.8 Privatsphäre-Schalter: Bildschirmwahrnehmung sofort aus (gebaut: Schalter nur im Arbeitsspeicher des Core, Standard aus; der Hub lässt Server mit requires = "screen" nur bei an durch; an nur am PC selbst (Tray, Strg+Alt+B), aus auch per "Bildschirm aus" ohne Modell, über das HUD und den Not-Aus; Ereignis screen_switch im HUD, Augensymbol während des Lesens. Dazu die Fremdinhalt-Regel: nach Fremdinhalt fragen Werkzeuge mit Netz nach. Beleg: core/tests/test_screen_switch.py, hud/test/m4.test.ts, hud/src-tauri/src/lib.rs)
- [x] M4.9 Systemmonitor: CPU, RAM, Akku, Speicher, Netzwerk (gebaut: MCP-Server `system`, Werkzeug system_status (READ, nur psutil, kein Netz); fehlende Werte (Temperatur unter Windows, Akku am Desktop) sind None mit Hinweis "keine Daten". Beleg: core/src/mcp_servers/system/, core/tests/test_system_server.py)
- [x] M4.10 Warnung bei vollem Speicher, heißer CPU, leerem Akku (gebaut: feste Schwellen an einer Stelle (monitor.py): Laufwerk unter 10 % und unter 5 GB frei, RAM ab 90 %, Akku bis 15 % ohne Netzteil, CPU ab 90 °C; Warnungen in system_status, auf der System-Kachel im HUD und in der Volldiagnose. Von selbst gemeldet (Masters Entscheidung 29.11.) über die Erinnerungen (`reminders = "take_warnings"`): je Warnung einmal, wieder erst nach 10 Minuten ohne sie, gemessen einmal je Minute, im HUD und per Stimme, nur solange JARVIS läuft. Beleg: core/tests/test_system_server.py, core/tests/test_system_warnings.py, core/tests/test_tiles.py, hud/test/m4.test.ts)
- [x] M4.11 Sperren, Energiesparen, Herunterfahren, Wecken (gebaut 29./30.11.: sperren frei, Energiesparen mit Rückfrage, Herunterfahren und Neustart nur mit Rückfrage am Bildschirm und mit Frist 30 bis 3600 s, abbrechen mit cancel_shutdown. Not-Aus bricht ein angekündigtes Herunterfahren ab (shutdown.exe /a). Per Stimme bestätigen mit "Ja, ausführen" nach ADR-025 (Marke voice_confirm, Sprecherprüfung nötig, Frist und Fremdinhalt-Sperre im Core; Beleg: core/tests/test_voice_confirm.py). Wecken (30.11.): set_wake legt die Aufgabe \JARVIS\Wecken im Aufgabenplaner an (eigenes Konto, WakeToRun, löscht sich beim Ausführen selbst), Uhrzeit 'HH:MM' oder mit Datum, 2 Minuten bis 7 Tage voraus, auf Wunsch gleich Energiesparen; Rückfrage mit Vorschau, cancel_wake löscht sie. Ohne Rechte sagt JARVIS das und ändert nichts. Beleg: core/tests/test_pc_server.py)
- [x] M4.12 Volldiagnose auf Zuruf: alle Dienste, Modelle, Verbindungen (gebaut: "Jarvis, Diagnose" oder /diagnose läuft ohne Modell und prüft Ollama, Haupt-, Schnell- und Embedding-Modell, Kontextfenster, jeden Werkzeug-Server, System und Warnungen; über Sprache nur Urteil und Probleme. `jarvis doctor --voll` zeigt dasselbe plus Sprachmodelle und endet mit Code 1 bei Problemen. Beleg: core/src/jarvis_core/agent/diagnose.py, core/tests/test_diagnose.py)
- [x] M4.13 Timer, Wecker, Umrechnungen (gebaut: set_timer, set_alarm, list_timers, cancel_timer im Notiz-Server über die vorhandenen Erinnerungen (Spalte kind, keine zweite Ablage); Timer zählen nicht als Aufgaben und sind nach dem Klingeln erledigt; Abholtakt 5 s; HUD spielt einen Alarmton. Klingeln nur, solange JARVIS läuft; der Sprachclient liest fällige Timer, Wecker und Erinnerungen vor, ohne eine laufende Antwort zu unterbrechen (auch im Schlafmodus, Mikrofon bleibt zu). convert_units rechnet exakt (Länge, Gewicht, Volumen, Fläche, Tempo, Zeit, Daten, Temperatur; keine Währungen). Beleg: core/tests/test_timers.py, core/tests/test_system_server.py, hud/test/m4.test.ts, core/tests/test_voice_session.py)
- [x] M4.14 Vormachen statt erklären: Ablauf aufzeichnen, Jarvis wiederholt ihn (gebaut 30.11.: Aufnahme nur über Tray oder Strg+Alt+R (Core nimmt "an" nur vom PC an, nie vom Modell), eigener Prozess mit Windows-Hooks, höchstens 2 Minuten und 10 Schritte in einem Fenster; Klicks relativ zum Fenster, Doppelklick, Mausrad, Sondertasten und Strg/Alt-Kombinationen; getippte Buchstaben nie, nur Platzhalter [Text]; Windows-Taste nie; JARVIS, gesperrte und andere Fenster werden nicht aufgenommen. Ablage als JSON in ~/.jarvis/ablaeufe, nie überschreiben. Abspielen mit play_flow über run_steps (Rückfrage, Texte für die Platzhalter erfragt), list_flows, rename_flow. Not-Aus beendet die Aufnahme und verwirft sie. Ereignis recording im HUD. Beleg: core/tests/test_flows.py, hud/test/m4.test.ts, hud/src-tauri/src/lib.rs)

## M5 – Web und Wissen
- [x] M5.1 Websuche (heute DuckDuckGo ohne Konto, nur der Suchbegriff geht raus). Umstellung auf SearXNG nur nach Masters Entscheidung
- [x] M5.2 Tiefenrecherche mit Bericht und Quellen (gebaut 30.11./1.12.: Server `web` mit `research` (bis 3 Suchbegriffe, 5 Seiten, nummerierte Auszüge), `read_webpage`, `save_report` nach ~/.jarvis/berichte. Beleg: core/tests/test_web_server.py)
- [x] M5.3 YouTube-Videos zusammenfassen (Transkript, sonst Whisper) (gebaut: `youtube_summary_source` über Untertitel, Deutsch vor Englisch. Ohne Untertitel ehrliche Absage; der Whisper-Weg braucht `yt-dlp` und Masters Freigabe. Beleg: core/tests/test_web_server.py)
- [x] M5.4 PDFs und Dokumente lesen und zusammenfassen (gebaut: `read_file` im Server `files` für txt, md, csv, log, json, pdf, docx, in Teilen zu 8000 Zeichen; PDFs im Netz über `read_webpage`. Verschlüsselte PDFs und Scans werden ehrlich abgelehnt. Beleg: core/tests/test_files_server.py)
- [x] M5.5 Browser-Automation mit sichtbarem Browser (Playwright 1.65.3; öffnen, lesen, klicken, tippen mit Rückfrage; Passwortfelder gesperrt, eigenes Netz gesperrt; mit lokalem Testserver und echtem Chromium getestet, am Windows-PC ungetestet)
- [x] M5.6 SSRF-Schutz für alle Webzugriffe (gebaut: `mcp_servers/web/netguard.py`, nur http/https auf 80/443, alle aufgelösten Adressen müssen öffentlich sein, Verbindung an die geprüfte IP, jede Weiterleitung neu geprüft, 3 MB und 15 s. Gilt für jede Adresse, die Modell oder Seite nennt; feste Adressen (Wetter, Suche, Kalender) bleiben wie bisher. Beleg: core/tests/test_netguard.py)
- [x] M5.7 Tägliches News-Briefing nach Masters Themen (gebaut: RSS/Atom-Feeds und Themen aus jarvis.toml, `news_briefing`, täglich zur Uhrzeit von `--briefing` als Meldung in HUD und Stimme. Beleg: core/tests/test_web_server.py)
- [x] M5.8 Wetter: aktuell und nächste drei Tage, mit Wohnort-Voreinstellung
- [x] M5.9 Website-Wächter: meldet Änderungen (Vertretungsplan, Preise, neue Uploads) (gebaut: `watch_site`, `unwatch_site`, `list_watches`, höchstens 20 Seiten, Prüfung etwa alle 30 Minuten im Hintergrund, Meldung über die Erinnerungen ohne Seiteninhalt. Beleg: core/tests/test_web_server.py)

## M6 – Leben
- [x] M6.1 iCloud-Kalender: lesen (alle Kalender), anlegen, ändern, löschen, immer mit Vorschau und Rückfrage; Serientermine bleiben unangetastet. Ändern und Löschen noch nicht gegen echtes iCloud geprüft
- [x] M6.2 Notion lesen (bekannte Namen: Mission Control, Academy, Forge, Olympus, Vault; Titan Bible geht über NOTION_DB_<NAME>, ist aber ungetestet; mit Attrappe getestet sind Mission Control und Academy)
- [x] M6.3 Notion: neue Einträge anlegen mit Rückfrage. Noch nicht gegen echtes Notion geprüft, am besten mit einem Testeintrag
- [x] M6.4 Mails lesen, sortieren, Entwürfe schreiben; Senden nur nach Bestätigung (iCloud, nur Text; Senden nur Entwurf per ID mit Vorschau, nie per Stimme; Sperre nach gelesener Mail bis /neu; echtes Konto prüft Master, T11)
- [x] M6.5 Aufgabenverwaltung (Priorität, Kategorie, Wiederholung, Verschieben, Ansichten heute/Woche/überfällig; mit Attrappe getestet)
- [x] M6.6 Gewohnheiten und Routinen tracken (anlegen, abhaken, Serie, Wochenübersicht, Neustart nach Pause; mit Attrappe getestet)
- [x] M6.7 Befehle: Status, Now, Focus, Suit Up, Arc Reactor (ohne Modell, per Sprache, /status usw. oder Tasten im HUD-Gespräch; mit Attrappen getestet)
- [x] M6.8 Match Mode, Gym Mode, School Mode (plus Focus; Modus ändert nie Rechte; Erinnerungen werden zurückgehalten und danach zugestellt; HUD zeigt ihn; mit Attrappen getestet)
- [x] M6.9 Zielverfolgung: langfristige Ziele aus Olympus vorantreiben (JARVIS liest Olympus, nennt Stand und höchstens drei nächste Schritte; Aufgaben nur nach Ja, Kategorie = Ziel; das Seitenschema von Olympus ist noch ungetestet)
- [x] M6.10 Nachrichten diktieren und als Entwurf vorbereiten (save_message_draft: lokaler Entwurf, nie gesendet; als Mail-Entwurf mit create_mail_draft, M6.4)
- [x] M6.11 Musiksteuerung (lokal über Medientasten: control_media; "was läuft" und Suche über Spotify, ADR-026: spotify_search/play/pause/next/previous/volume/now, Anmeldung `jarvis spotify login`; mit Attrappe getestet, echte Anmeldung nur am PC)
- [x] M6.12 Disziplin-App einbinden, lesend (gebaut: Server `disziplin` mit Werkzeug disziplin_heute (Tageslog, Serie, Hausaufgaben) über die neue Edge Function `jarvis-heute`; Adresse und Geheimnis im Schlüsselbund (`jarvis secrets set disziplin`). Die Änderung an der App liegt als Branch claude/jarvis-heute im Repo App-Nils-Disziplin (Pull Request macht Master). Schreiben (10.12.): disziplin_hausaufgabe und disziplin_wasser über die Edge Function `jarvis-schreiben` (Branch claude/jarvis-schreiben in der App), jedes Mal mit Rückfrage. Der Tagesplan selbst wird im Browser der App berechnet und ist nicht dabei. Beleg: core/src/mcp_servers/disziplin/server.py, core/tests/test_disziplin_server.py)
- [x] M1.17 Schnelle feste Befehle ohne Modell (gebaut: "Was steht heute an?", "Was habe ich heute vor?", "Wie sieht mein Tag aus?", "Tagesübersicht" liefern den Tagesstart aus Wetter, Terminen, Aufgaben ohne Modell; Wetter und Timerliste kommen darin vor. Beleg: core/src/jarvis_core/agent/befehle.py, core/tests/test_befehle.py)
- [~] M1.18 Modellentscheidung (Master 16.12.: qwen3.5:4b-16k bleibt, PC als zweites Gehirn zurückgestellt): Eval-Lauf qwen2.5:7b gegen qwen3.5:4b (Master hat den Download freigegeben, 9.12.)

## M7 – Proaktivität
- [x] M7.1 Scheduler für geplante Routinen
- [x] M7.2 Verpasste Läufe werden nachgeholt
- [x] M7.3 Routinen dürfen den PC aus dem Energiesparmodus wecken
- [x] M7.4 Heartbeat: prüft regelmäßig, ob etwas ansteht, und schweigt sonst; mit Ruhezeiten
- [x] M7.5 Morning Briefing
- [x] M7.6 Evening Review
- [x] M7.7 Weekly, Monthly, Yearly
- [x] M7.8 Erinnerungen (melden sich zur Uhrzeit, solange JARVIS läuft); Countdown zu Klausuren und Spielen per Befehl "Countdown" (Stichworte in `countdown_stichworte`)
- [x] M7.9 Warnungen von sich aus: Termin-Kollision, Deadline, Wetter
- [x] M7.10 Mustererkennung: schlägt Routinen aus Masters Verhalten vor
- [x] M7.11 Anstupser bei Untätigkeit
- [x] M7.12 Nachtschicht: Aufträge über Nacht, Bericht am Morgen

## M8 – iPhone und Kanäle
- [x] M8.1 Web-Oberfläche als PWA auf dem Home-Bildschirm (Manifest, Symbole, iOS-Meta; Beleg: api/web/manifest.webmanifest, tests/test_pwa.py. Nicht auf einem iPhone geprüft, T19)
- [x] M8.2 Zugriff nur im Tailscale-Netz (Server bindet nur an localhost/private/Tailnet-Adressen, Token-Pflicht außerhalb von localhost, Host-Prüfung; Beleg: config/settings.py is_private_host, tests/test_web_and_token.py. Nicht mit echtem Tailscale geprüft)
- [x] M8.3 Kurzbefehl auf der Aktionstaste als Sprechtaste (POST /v1/ask: Text hinein, Antwort heraus, Rückfragen abgelehnt; Beleg: api/app.py, tests/test_pwa.py. Kurzbefehl selbst nur als Anleitung, T19)
- [x] M8.4 Push-Nachrichten (ohne fremden Push-Server wegen ADR-003: GET /v1/meldungen, Kurzbefehl zeigt lokale Mitteilung; Beleg: agent/reminders.py, tests/test_pwa.py. Kein echter Push, T19)
- [x] M8.5 Orts- und Zeit-Auslöser über Kurzbefehle (iOS-Automationen rufen /v1/ask mit festem Befehl; Anleitung T19, nicht auf einem iPhone geprüft)
- [x] M8.6 Homescreen-Widget (GET /v1/widget: Kurztext aus den Kacheln; Beleg: agent/tiles.py widget_lines, tests/test_pwa.py. Anzeige per Scriptable/Kurzbefehl, T19)
- [x] M8.7 Gleicher Gesprächskontext auf PC und iPhone (Sitzung "haupt" für Web, HUD, API; /neu für alle; Beleg: api/app.py, tests/test_pwa.py, hud/test/app.test.tsx)
- [ ] M8.8 Messenger-Kanal, z. B. Telegram (optional, braucht Masters Freigabe)

## M9 – Academy
- [x] M9.1 Lernzettel aus Masters Material (Beleg: mcp_servers/akademie/, tests/test_akademie_server.py, Test T17)
- [x] M9.2 Abfragen per Stimme und Karteikarten
- [x] M9.3 Klausurplan mit Lernphasen
- [x] M9.4 Erklärmodus Schritt für Schritt
- [x] M9.5 Tafelbilder und Arbeitsblätter abfotografieren und auswerten

## M10 – Forge
- [x] M10.1 Git, Tests, Code-Review, Build-Status per Sprache (Server mcp_servers/forge: git_status, git_log, git_diff, run_tests mit Rückfrage, build_status; nur eingetragene Projekte, kein Commit/Push; Beleg: tests/test_forge_server.py. Mit echtem Modell nicht geprüft, T20)
- [x] M10.2 Jarvis schreibt sich neue Fähigkeiten selbst (mit Tests und Masters Freigabe) (propose_skill, show_skill, test_skill nach Rückfrage mit Quelltext, activate_skill nur bei bestandenen Tests für genau diesen Quelltext, liefert nur den jarvis.toml-Block; keine Sandbox; Beleg: mcp_servers/forge/skills.py, tests/test_forge_skills.py, T20)
- [ ] M10.3 Iron Legion: mehrere Agenten parallel, mehrere Geräte-Knoten (Windows, macOS)
- [x] M10.4 Claude-Code-Sitzungen per Sprache starten (braucht ein Claude-Abo) (claude_task nach Rückfrage mit vollem Auftrag, eigener Worktree und Zweig jarvis/<id>, kein Push und Netz, claude_status, claude_stop; ADR-028 vorgeschlagen; Beleg: mcp_servers/forge/claude_tasks.py, tests/test_forge_claude.py. Mit echtem Claude Code nicht geprüft, T20)
- [x] M10.5 Kunden-Pipeline (gebaut: Server `kunden`, lokal in SQLite: add_prospect, list_prospects, update_prospect mit Stand gefunden bis kunde, prospect_auftrag erzeugt den Bau-Auftrag für claude_task und die Versandschritte; Recherche über web_search/read_webpage, Bauen über claude_task, Versand nur durch Master. Zum Einschalten den Block `[mcp_servers.kunden]` aus jarvis.example.toml in die jarvis.toml kopieren. Beleg: core/src/mcp_servers/kunden/server.py, core/tests/test_kunden_server.py)

- [~] M10.9 Projekte kennen und verbessern ("Mach Euro-Wellness besser"): Projektliste (Name, GitHub, Vercel-Projekt, Seite, Ordner), bei Bedarf Klonen nach Rückfrage, Auftrag an Claude Code (claude_task) im eigenen Worktree, Push nur auf Zweige jarvis/..., nie auf den Hauptzweig; Commit und Push nur nach Masters Ja, nachdem er das Ergebnis gesehen hat (Freigabe 18.12.2026, ADR-028 und M10.4 vorher anpassen). Projekte 18.12.: euro-wellness, fitness-pro, app-nils-disziplin, schach-coach, knisterabend bei Vercel; jarvis-os, jarvis-iron-man, Geld-Verdienen lokal; YoutubeGTA6, Roblox-Spiele nur GitHub (Stand 18.12.: claude_push gebaut und getestet, ADR-028 ergänzt, die fünf Web-Projekte liegen geklont unter ~/jarvis-projekte; offen: forge-Block in jarvis.toml mit Masters Ja, Projektliste für Sprache, Test mit echtem Claude Code)
- [~] M10.10 "Bau mir eine Webseite über …": JARVIS stellt 5 bis 10 Fragen (eine Runde, Antworten sammeln), recherchiert im Netz (Websuche, Vorbilder), fasst alles zu einem Auftrag zusammen, zeigt ihn zur Rückfrage und baut die Seite per Claude Code in einem neuen Ordner auf einem eigenen Zweig; Vorschau lokal im Browser; Veröffentlichen (GitHub, Vercel) nur nach Masters Ja (Wunsch Master 18.12.2026) (Stand 18.12.: Fragerunde mit 8 Fragen als fester Befehl, der Verlauf ist der Zustand; danach Websuche, Auftrag mit Antworten und Material, Rückfrage mit vollem Text, Claude Code baut im Zweig jarvis/<id> des Projekts webseiten; getestet bis zur Rückfrage; offen: Eintrag `--repo webseiten=...` in jarvis.toml mit Masters Ja, Vorschau-Öffnen, Test mit echtem Claude Code)
- [ ] M10.11 "Öffne <Seite>" im normalen Chrome: eigene Liste in jarvis.toml (Schach-App = chess.com, Netflix = netflix.com), feste Befehle ohne Modell, der Browser öffnet mit Masters Profil, kein Klicken und keine Anmeldung durch JARVIS (Wunsch Master 18.12.2026)
- [ ] M10.12 Fragen mit Bildern und mehreren Tabs: Antwort aus der Websuche, "zeig Bilder" öffnet die Bildersuche, "Such 5 Autos für 5.000 €" öffnet 5 Tabs mit je einem Inserat; Seiten nur öffnen, nichts kaufen, nichts senden (Wunsch Master 18.12.2026)
## M11 – Sehen
- [ ] M11.1 Webcam: Anwesenheit erkennen
- [ ] M11.2 Gestensteuerung
- [ ] M11.3 Masters Gesicht als Entsperrung (nur lokal, nur das eigene)
- [ ] M11.4 Dokumente über die Kamera scannen

## M12 – Smart Home (optional, braucht Geräte)
- [ ] M12.1 Home Assistant über MCP
- [ ] M12.2 Licht, Steckdosen, Heizung
- [ ] M12.3 Szenen wie "Lernmodus" oder "Gute Nacht"
- [ ] M12.4 Wächter fürs eigene Heimnetz: meldet unbekannte Geräte

## M13 – Sicherheit und Selbstpflege
- [x] M13.1 Policy-Engine vollständig: Riskantes nur mit Bestätigung (Beleg: policy/engine.py, tests/test_policy.py, tests/test_confirm_flow.py; jedes Werkzeug braucht eine deklarierte Risikoklasse)
- [x] M13.2 Private Daten bleiben lokal, Audit-Log ohne Inhalte
- [x] M13.3 Automatische Backups
- [x] M13.4 Wiederaufbau auf einem neuen PC mit einem Befehl
- [x] M13.5 Messsystem: feste Testfragen zeigen, ob Jarvis mit jeder Version besser wird
- [x] M13.6 Eigene Fehlerlogs auswerten und Verbesserungen vorschlagen
- [x] M13.7 Lernen aus Masters Korrekturen (gebaut: Gedächtnisart "regel"; sagt Master, wie JARVIS etwas künftig tun soll, merkt er es mit remember, und die zehn neuesten Regeln stehen bei jeder Anfrage in der Systemanweisung. Löschen wie jede Erinnerung mit "Vergiss das". Beleg: core/src/jarvis_core/agent/service.py, core/src/mcp_servers/memory, core/tests/test_agent_tools.py)
- [x] M13.8 Updates für Modelle und Abhängigkeiten
- [x] M13.9 Wächter für den PC: meldet Auffälliges

## M14 – Agenten-Team (von Master genannt am 13.12.2026; Plan: docs/PLAN-M14.md)
Vier Rollen: Jarvis (Chef), Astra (GTA-6-Clip-Kanal), Neon (Kunden, Geld, Vinted), Qwen (Schule und Disziplin-App, nur der Agentenname). Kein Agent sendet, bezahlt oder postet allein; Agenten laufen nacheinander.
- [~] M14.1 Tempo: Gehirn auf einem anderen Rechner im Tailnet (`ollama_base_url`), Tokens pro Sekunde messen, Eval-Lauf qwen2.5:7b gegen qwen3.5:4b; nur Messung und Bericht (Messwerkzeug `jarvis evals tempo` gebaut, Messung an PC und MacBook offen)
- [ ] M14.2 Rollen als Konfiguration: Name, Auftrag, erlaubte Werkzeug-Teilmenge, Farbe, Stimme (Aufbau auf /team)
- [ ] M14.3 Board: Feld "agent" an Notizen und Aufgaben, feste Befehle ("Was hat Astra offen?"), HUD-Kachel "Nächste Aufgaben" mit einer Spalte je Agent
- [ ] M14.4 Morgenmeeting als Routine um 7:15: jeder Agent meldet 1 bis 2 Sätze, Jarvis liest vor, je Agent eine Stimme, Text auch ins Journal
- [ ] M14.5 Meeting-Ansicht im HUD: vier Kugeln in eigenen Farben, die sprechende pulsiert, Board daneben
- [ ] M14.6 Übergaben zwischen Agenten nur über das Board, Absender und Empfänger (nur Namen) im Audit-Log
- [ ] M14.7 Eval-Aufgaben fürs Team (richtige Rolle gewählt, nichts ohne Rückfrage versendet) in evals/tasks.toml
- [ ] M14.8 Vinted-Verkauf (Neon): lokaler Server vinted_bestand, Inserat-Entwurf als Textdatei, Board-Aufgaben, Antwortvorlagen; kein Bot, Master lädt hoch und schickt ab; beginnt nach M14.3

## M15 – JARVIS sauber (Woche 14. bis 20.12.2026, Masters Auftrag vom 13.12.)
Ziel: JARVIS führt aus, was Master sagt, und meldet ehrlich, was nicht ging. Was er nicht direkt
kann, schlägt er vor und tut es nach Masters Ja (ADR-029). Nie kaufen oder bezahlen.
- [~] M15.1 Messsatz: 40 echte Aufträge von Master (Apps, Disziplin, Kalender, Notizen, Fragen), automatisch gegen den laufenden Core; misst Werkzeugwahl, Erfolg, Dauer (Messwerkzeug `jarvis evals live` gebaut, Ausgangsmessung offen)
- [~] M15.2 Ehrlichkeit: JARVIS sagt "erledigt" nur, wenn das Werkzeug ok meldet; sonst den Grund (gebaut: Erfolgsmeldung ohne Werkzeug bekam schon einen Hinweis, neu: Erfolgsmeldung nach einem Werkzeug mit ok=false zeigt dessen Grund; Probe mit echtem Fehler offen)
- [~] M15.3 Rückfragen zuverlässig: Master bestätigt am iPhone (Handy-Adresse mit Token gebaut, Probe am Gerät offen)
- [~] M15.4 Mac steuern: Apps schließen, Fenster, Lautstärke, Safari-Seiten, Kurzbefehle, Mitteilungen (gebaut im Mac-Teil von `pc`: Apps schließen und beenden, Fenster anordnen, Lautstärke, Wiedergabe Spotify/Musik, Zwischenablage, Sperren, Ruhezustand; Safari-Seiten `open_page`, Kurzbefehle `run_shortcut` und Mitteilungen `show_notification` gebaut, Beleg: core/tests/test_pc_macextras.py; die Freigabe der Werkzeuge in der Mac-jarvis.toml und die Probe am Mac fehlen)
- [~] M15.5 Freie Befehle mit Erlaubnis (ADR-029): Vorschlag, Erklärung, Sperrfilter, Rückfrage (gebaut: Werkzeug `run_mac_command` im Server `pc`, `freecmd.py` mit Sperrfilter, Vorschau mit Erklärung vor dem Befehl, Klasse IRREVERSIBLE nur am Bildschirm; Beleg: core/tests/test_pc_freecmd.py; Probe am Mac und Eintrag in der Mac-jarvis.toml offen)
- [~] M15.6 Disziplin-App vollständig: Schreibaktionen Hausaufgabe anlegen, abhaken, löschen und Wasser gebaut (Beleg: tests/test_disziplin_server.py, Funktion `jarvis-schreiben` Version 3); Aktualisieren-Knopf in der App gemerged; Probe am Mac und Quelltext-Abgleich im App-Repo offen. Tagesplan-Blöcke (Sport, Lesen, Verspätung) bewusst nicht dabei: sie rechnet die App im Browser.
- [~] M15.7 Tempo: Modellvergleich auf dem Mac (8 GB), kürzerer Systemprompt, Ziel unter 15 s. Entscheidung 15.12.: Prompt kürzen bringt nur 2 bis 4 s, Flash-Attention nichts; stattdessen mehr feste Befehle (Wetter, Timer, Timer-Liste, Hausaufgaben, Wasserstand gebaut, belegt in test_befehl_wetter.py und test_befehl_nachschlagen.py), freie Fragen mit Werkzeug bleiben bei 20 bis 35 s. Probe am Mac offen.
- [~] M15.8 Recherchebericht: was gute lokale Assistenten anders machen, umgesetzt oder begründet verworfen

## M16 – Mac als Bedienung, PC als Gehirn (Master 13./14.12., ADR-032)
Ziel: Master spricht am Mac und bekommt dort die Antworten. Das Modell und PC-Aufgaben (Öffnen,
Suchen, Downloads) laufen auf dem PC (16 GB RAM, RX 570 mit 8 GB VRAM). Der Mac bleibt Zentrale
mit Gedächtnis, Audit und Geheimnissen; der PC-Zugang ist `pcnode` aus M2.14.
- [~] M16.0 PC-Daten (Master 14.12.): Ryzen 5 3600, 16 GB DDR4, RX 570 8 GB, Windows 11; Ollama läuft zu 100 % auf der GPU (gemessen: qwen3.5:4b 18,7 Tok/s, qwen2.5:7b 20,8 Tok/s)
- [ ] M16.1 PC-Core im Tailnet: `host` = Tailnet-IP, Token (`jarvis secrets generate api_token`), Firewall nur fürs Tailnet, Energiesparen aus, Start beim Anmelden. Stand 14.12.: PC-Ollama vom Mac aus erreichbar, PC-Core Port 8765 nicht erreichbar
- [~] M16.2 Mac-Core nutzt das PC-Modell: `ollama_base_url` auf die Tailnet-IP (Master ändert die Mac-jarvis.toml), Rückfall auf das Mac-Modell, wenn der PC nicht antwortet (gebaut: `ollama_fallback_url` und `model_fallback`, `FallbackModel`; Beleg: core/tests/test_model_fallback.py mit totem Primärserver; Probe mit abgeschaltetem PC und Eintrag in der Mac-jarvis.toml offen)
- [~] M16.3 "Öffne/suche ..." läuft auf dem PC (gebaut in M2.14: `pcnode`, Tests grün; Probe mit echtem Tailnet offen)
- [~] M16.4 Downloads für JARVIS laufen über den PC (gebaut: `download_file` im Server `web`, `--downloads ORDNER`, höchstens 50 MB, keine Programme; Beleg: core/tests/test_web_download.py; Eintrag in der PC-jarvis.toml und Probe offen)
- [~] M16.5 Disziplin-App und JARVIS verschmelzen: JARVIS liest die Hausaufgaben und meldet neue und fällige von selbst (Heartbeat gebaut; Probe mit echter App offen, Feldnamen `subject`, `title`, `due`, `done` am 14.12. im Quelltext der ausgerollten Funktionen `jarvis-heute` und `jarvis-schreiben` bestätigt)
- [~] M16.6 JARVIS meldet sich beim Handy (ADR-030: neutrale ntfy-Meldung, Tipp öffnet die JARVIS-Seite; kein echter Anruf möglich; Probe am iPhone und Spracherkennung im Safari offen)

## Zusätzlich vorhanden (nicht in der ursprünglichen Liste)
- [x] N1 Notizen, lokal gespeichert, ohne Rückfrage
- [x] N2 Ideen, Aufträge (mit Frist, Betrag und Summen) und Entwürfe als Textdateien, für Nebeneinkünfte, alles lokal
- [~] N3 Notion-Einrichtungshelfer: `jarvis notion discover` listet die Datenbanken der Integration und erzeugt den jarvis.toml-Block (nur lesende Suche, ADR-008 ergänzt; Probe mit echtem Token offen)

## M17 – Ultron und JARVIS ein Assistent (Masters Auftrag vom 23.12.2026)

- [~] M17.1 NVIDIA als Hauptmodell, lokales Modell als Rückfall, Mail bleibt lokal, Anzeige des Modells (ADR-035; mit Attrappen getestet, mit echtem Schlüssel und NVIDIA noch nicht)
- [~] M17.2 Vergleich mit Ultron: docs/ULTRON-VERGLEICH.md
- [~] M17.3 Sofortbefehle wie Ultron (Helligkeit, Apps, Lautstärke ohne Modell) und "Was ist auf meinem Bildschirm?" mit lokalem Bildmodell (Stand 23.12.: Helligkeit, Sperren, "Lautstärke 30" ohne Modell; Bildschirm- und Ablagefragen bleiben beim lokalen Modell; Apps schließen ohne Modell gebaut (am PC freigeschaltet, mit Rückfrage; Explorer und JARVIS selbst sind gesperrt). Bildmodell: read_screen beschreibt mit --bildmodell über Ollama auf 127.0.0.1, fester Befehl ohne Sprachmodell, am Mac gebaut und mit Testbild geprüft, 30 s; in jarvis.toml noch nirgends eingeschaltet)
- [~] M17.4 PC-Pflege: App-Nutzungszeit, Autostart-Programme zeigen und abschalten, alte Temp-Dateien löschen, alles Ändernde mit Rückfrage
- [ ] M17.5 Mac zu PC über Tailscale am echten Gerät prüfen (M16)
- [~] M17.6 Pilot Windows: selbstständig klicken, scrollen, tippen, Knopfnamen lesen, Stopp mit 2x Esc oder Mausbewegung, Rückfrage vor Senden, Kaufen, Löschen; bei Mail nur das lokale Modell
- [~] M17.7 Pilot Mac (gebaut über die Bedienungshilfen, ohne neue Abhängigkeit; an einem eigenen TextEdit-Fenster echt getestet: Elemente lesen, Klick ins Feld, Tippen mit Umlauten, Cmd+S, Rückfrage bei Cmd+W; noch nicht eingeschaltet, Stopp mit 2x Esc, Browserseiten und Systemabfragen nicht echt getestet; minimierte Fenster und Menüleiste sieht er nicht)
- [~] M17.8 Gmail (lesen und Entwürfe, nie senden), Google-Kalender, Morgen-Briefing, Erinnerungen (gebaut: Briefing und Nachrichten ohne Modell; offen: Gmail und Google-Kalender, brauchen Masters Konten)
- [~] M17.9 Telegram mit Text und Sprachnachrichten (von Master am 23.12. freigegeben)
- [~] M17.10 Kamera-Fragen zu Bildern, offene Hand stoppt die Ausgabe (Befehl und Grenzen im Core; Kamera-Server am Mac in claude/m17-mac; Handgeste offen)
- [~] M17.11 Oberfläche wie Ultron (Master 23.12.: das HUD soll genau so aussehen wie bei Ultron, unseres ist ihm zu lahm): Kugel, Gesicht (humanoid), Vollbild, schwebende Kugel; übernommene Teile mit Herkunft in NOTICE (Stand 23.12.: Staubkugel aus Open Ultron, eigenes Gesicht aus Lichtpunkten, Aufteilung und Rot wie dort, kleine Kugel im Overlay, Herkunft in hud/NOTICE; im Browser mit Demo-Daten geprüft, Desktop-App am Gerät noch nicht; schwebende Kugel inzwischen verschiebbar) Die schwebende Kugel lässt sich mit der Maus verschieben (nur dort nimmt das Overlay Klicks an); die Stelle bleibt. Am Gerät noch nicht geprüft.
- [~] M17.12 Tiefere Stimme, Stimmerkennung einschalten, weitere Sprachen
- [~] M17.13 Name Ultron (Master 23.12., erst wenn alles andere fertig ist): hört auf "Hey Ultron" und weiter auf "Hey Jarvis", nennt und zeigt sich als Ultron. Ultron erkennt seinen Namen über die Spracherkennung, ein eigenes Weckwort-Modell braucht es dafür nicht Der Name wird auch im Zuhörfenster abgeschnitten (hey/hi/ei Ultron). Rechenlast bei Gespräch im Raum auf dem M1: etwa 1,3 Kerne statt 0,03, je Prüfung rund 1 s.
- [~] M17.14 Weitere Quellen: Drive, Kontakte, Aufgaben, Apple-Notizen, Nachrichten-Feeds, GitHub-Meldungen, Outlook, Dropbox, Obsidian, Strava, Oura (Master 23.12.: alles, was Ultron kann)
- [ ] M17.15 Weitere Kanäle: WhatsApp, Discord, Signal, SMS; Senden nur mit Rückfrage
- [~] M17.16 Suche über eigene Dateien und Anhänge (Stand 23.12.: find_files sucht auch im Inhalt von Text, PDF und Word in freigegebenen Ordnern; Mail-Anhänge offen; am PC ist der Datei-Server nicht eingerichtet)
- [ ] M17.17 Eigenen Code auf Zuruf erweitern (über Forge, eigener Zweig, mit Rückfrage)
- [~] M17.18 Befehle und Code am Windows-PC ausführen, nur mit Rückfrage am Bildschirm (run_windows_command mit Sperrfilter, ADR-029; am PC noch nicht freigeschaltet)
- [ ] M17.19 Handy-App und Kopplung (später)
- [ ] M17.20 Bug-Bounty-Werkzeuge, nur für ein Programm, das Master das Testen erlaubt
- [~] M17.21 Gehirn links, geöffnete App rechts (Master 23.12., Vorlage-Bild): am Mac daneben oder auf dem zweiten Bildschirm, "Öffne X am PC" vom Mac, Gehirn als dichtes Fadengeflecht. Am Gerät noch nicht geprüft; am Mac fehlen die Bedienungshilfen-Freigabe und der Abschnitt [mcp_servers.pcnode]

## Offene Entscheidungen von Master
- [x] Dauerläufer-Gerät: nein (Master 12.12.: der Mac ist die Zentrale; für PC-Zugriff läuft der PC bei Bedarf mit, kein Zusatzgerät)
- [ ] Messenger-Kanal ja oder nein
- [ ] Smart-Home-Geräte anschaffen ja oder nein
- [ ] Websuche bei DuckDuckGo lassen oder auf SearXNG umstellen
- [ ] Cloud-Budget später neu entscheiden
- [ ] Welches Jarvis-Gerät: Windows-PC oder MacBook
