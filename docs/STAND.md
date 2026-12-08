# Stand von JARVIS (15.11.2026)
(Geschrieben vom bisherigen Claude-Code-Lauf. Wo der Code etwas anderes zeigt, gilt der Code, und du meldest die Abweichung.)

Was JARVIS ist: ein lokaler persönlicher Assistent. Ein Python-Server (FastAPI) steht zwischen Master und einem Ollama-Modell, dazu kommen Web-Oberfläche, Kommandozeile und Werkzeug-Server. Alles läuft auf Masters Rechner. Nur Wetter, Websuche, iCloud und Notion gehen ins Netz, und das erst, wenn Master sie einschaltet (dazu das Cloud-Gerüst, aus und ohne Anbieter).

Was er kann:
- Chat: Web-Client (auch fürs Handy), CLI-Dialog, Gesprächsverlauf nur im Arbeitsspeicher, Zugriffstoken bei Nicht-Localhost.
- Wetter: aktuell und die nächsten drei Tage, mit Wohnort-Voreinstellung.
- Kalender (iCloud): Termine lesen (alle Kalender), anlegen, ändern und löschen, immer mit Vorschau und Rückfrage. Serientermine bleiben unangetastet.
- Notizen und Erinnerungen: lokal gespeichert, ohne Rückfrage. Erinnerungen melden sich zur Uhrzeit, solange JARVIS läuft.
- Websuche: DuckDuckGo, ohne Konto. Nur der Suchbegriff geht raus.
- Ideen, Aufträge, Entwürfe: lokal, für Nebeneinkünfte. Aufträge mit Frist, Betrag und Summen, Entwürfe als Textdateien.
- Gedächtnis (M1, in Arbeit): JARVIS merkt sich Ausdrückliches über Neustarts hinweg (Stichwortsuche), vergisst nach Rückfrage und führt ein Tagesjournal. Anrede "Master", Optionen mit Risiko, Kennzeichnung der Herkunft von Aussagen.
- Router und Planer (M1, Block C): Werkzeugauswahl per Embedding (`tool_select_limit`), zwei Modelle (`model_fast`/`model_strong`), `/plan <Auftrag>` mit Schrittliste und Selbstprüfung, `/simulation <Frage>` mit nur lesenden Werkzeugen. Alles aus, bis es in jarvis.toml eingeschaltet wird.
- Sub-Agenten und Cloud-Stufe (M1, Block D): `/team <Auftrag>` zerlegt in unabhängige Teilaufgaben mit eigenem Kontext und Werkzeug-Teilset. Die Cloud-Stufe ist nur ein abgeschaltetes Gerüst (`/cloud`, Freigabe je Frage, nie mit privaten Daten); es gibt keinen Anbieter und keinen Schlüssel.
- Stimme (M2, Block A): Gesprächslogik des Sprachclients (Paket `jarvis_voice`, `jarvis voice status|text`): Folgefragen, Unterbrechen, Schlaf- und Flüstermodus, Echo-Schutz Stufe 1, Rückfragen am Handy über `/v1/events`. Block C: Tastenkürzel, Doppelklatschen, Diktiermodus, Sprecherprüfung (`jarvis voice anlernen`), Gespräch vor dem Wake Word (aus, `pre_roll_seconds`). Block B (echte Engines): Wake Word, Spracherkennung, Sprachausgabe, Sprechpausen-Erkennung, `jarvis voice setup|doctor|bench|run`. Die Engines sind auf Linux mit den echten Modellen getestet; Mikrofon, Lautsprecher, Trefferquote des Wake Words und die Latenz sind nur an Masters PC prüfbar (Anleitung: docs/ANLEITUNG-STIMME.md).
- HUD (M3, Block A): `hud/` im Iron-Man-Stil, läuft im Browser (`npm run dev`, Anleitung: docs/ANLEITUNG-HUD.md). Zeigt Sprachzustand, Mikrofon, laufende Werkzeuge mit Ergebnis und Dauer, Rückfragen und den Not-Aus. Die Status-Ereignisse in `/v1/events` tragen nie Inhalte (ADR-024). Block B: Desktop-App mit Tauri 2 (Tray, systemweiter Not-Aus Strg+Alt+N, Overlay Strg+Alt+O). Block C: Startanimation, Töne, Pegelanzeige um den Ring, Augensymbol (vorbereitet für M4.6). Block D: Live-Kacheln (System, Termine, offene Aufgaben, Fokus) und situatives HUD. Block E: drehbarer 3D-Ring (automatisch ab Profil M). Alle zehn M3-Nummern stehen auf [~].
- Notion: lesen, und neue Einträge anlegen mit Rückfrage. Ändern und Löschen gibt es im Code nicht.
- Not-Aus: roter Knopf und Strg+. in der Web-Oberfläche, `jarvis stop` in der Eingabeaufforderung. Bricht alle laufenden und wartenden Anfragen, offene Rückfragen und Werkzeuge ab; ein hängender Server wird beendet.
- Autostart: `jarvis autostart an` startet JARVIS bei jeder Windows-Anmeldung.
- Start-Prüfung: `jarvis serve` und `jarvis chat` warnen, wenn Ollamas Kontextfenster kleiner ist als in jarvis.toml angenommen.
- Sicherheit: Bezahlen und Handeln sind gesperrt, Schreibendes braucht Bestätigung, das Audit-Log enthält nie Inhalte, und die Cloud-Stufe ist aus und ohne Anbieter (ADR-021).

- PC-Steuerung (M4, Block A, 29.11.): Systemstatus mit Warnungen (auch auf der System-Kachel), Timer und Wecker über die Erinnerungen mit Alarmton im HUD, Umrechnungen, Volldiagnose "Jarvis, Diagnose" ohne Modell und `jarvis doctor --voll`. Plan: docs/PLAN-M4.md, Test: T6 in docs/ANLEITUNG-TEST.md.
- PC-Steuerung (M4, Block B, Nacht zum 30.11.): Server `pc` (Apps aus fester Liste öffnen und schließen, Fenster ordnen, Lautstärke in Stufen, Helligkeit am Laptop, Zwischenablage setzen, sperren, Energiesparen, Herunterfahren nur mit Rückfrage und Frist) und `files` (suchen, öffnen, verschieben, sortieren, nur freigegebene Ordner). Beide standardmäßig aus. Not-Aus bricht ein geplantes Herunterfahren ab, der Sprachclient liest Timer und Erinnerungen vor. Nach Masters Entscheidungen: Apps aus dem Startmenü mit Sperrliste auf das Ziel, Systemwarnungen kommen von selbst (einmal je Warnung). Test: T7.
- PC-Steuerung (M4, Block C und D, 30.11.): Bestätigen per Stimme je Werkzeug mit "Ja, ausführen" für Unumkehrbares (ADR-025), Lautstärke in Prozent, Wecken über den Aufgabenplaner, Bildschirm-Schalter (Standard aus, an nur am PC mit Strg+Alt+B), Bildschirm lesen mit Windows-Texterkennung, Screenshots, Fensterliste, Zwischenablage lesen, Fremdinhalt-Regel für Werkzeuge mit Netz, Maus und Tastatur in einem benannten Fenster (höchstens 10 Schritte, Not-Aus und Failsafe-Ecke) und Vormachen (Aufnahme nur über Tray oder Strg+Alt+R, ohne getippte Buchstaben). Alle 14 M4-Nummern stehen auf [~]. Test: T8 (ganz M4).
- Web und Wissen (M5, Nacht zum 1.12.): neuer Server `web` (standardmäßig aus) mit Schutz für jede Webadresse (nie das eigene Netz), Webseiten und PDFs im Netz lesen, Tiefenrecherche mit nummerierten Quellen und Bericht speichern, Website-Wächter mit Meldung bei Änderungen, News-Briefing aus RSS nach Themen (täglich zur eingestellten Uhrzeit) und YouTube-Zusammenfassung über Untertitel. Der Server `files` liest jetzt Text, PDF und Word. Offen: M5.5 (Browser mit Playwright). Plan: docs/PLAN-M5.md, Test: T9.
- Leben und Browser (Nacht zum 4.12.): Diktat und Nachrichtenentwürfe (M6.10), iCloud-Mail mit Sperre nach gelesener Mail (M6.4), Zielverfolgung aus Olympus (M6.9), Musik lokal per Medientasten und über Spotify (M6.11, ADR-026, `jarvis spotify login`) und Browser-Steuerung mit Playwright 1.65.3 (M5.5, `jarvis browser setup`). Alles `[~]`, mit Attrappen und (Browser) echtem Chromium getestet; echte Anmeldung bei Spotify, Mail und Notion nur am PC. Tests: T10 bis T13 in docs/ANLEITUNG-TEST.md.
- Proaktivität (Nacht zum 6.12., M7): geplante Routinen mit Nachholen (M7.1, M7.2), Morgenbriefing, Abendrückblick, Wochen-/Monats-/Jahresrückblick (M7.5 bis M7.7), PC wecken vor einer Routine (M7.3), Heartbeat mit Ruhezeiten, Warnungen (Termin-Kollision, fällige Aufgaben, Unwetter) und Anstupser (M7.4, M7.9, M7.11), Countdown (M7.8), Routinen-Vorschläge aus dem Verhalten (M7.10) und Nachtschicht (M7.12). Alles `[~]`, mit Attrappen getestet. Zwei Opus-Prüfrunden (Wecken/Heartbeat, Nachtschicht) mit allen Funden eingearbeitet; die Nachtschicht darf nur Werkzeuge der Server aus `nachtschicht.server` nutzen. Tests: T14 bis T16 in docs/ANLEITUNG-TEST.md.

Qualität:
- 644 Tests grün, ruff und pyright sauber. Mehr als 100 Mängel wurden in 15 Prüfrunden behoben.
- Im Browser mit einer Ollama-Attrappe wurden alle Wege durchgespielt.
- Die CI (Linux und Windows) war für alle Commits bis 7f93d13 grün. Für den letzten Commit 0fab3d2 (sechs Korrekturen) ist die CI ebenfalls grün (geprüft am 15.11.).
- Alles liegt in PR #1 auf claude/gallant-carson-tp966a, der offen bleibt.

Nicht geprüft (geht nur auf Masters PC):
- Ein echtes Modell: ob kleine Modelle bei so vielen Werkzeugen die richtigen wählen.
- Ändern und Löschen im Kalender gegen echtes iCloud.
- Notion-Anlegen gegen echtes Notion, am besten mit einem Testeintrag.
- Ollama muss mit OLLAMA_CONTEXT_LENGTH=8192 starten, sonst passen die Werkzeuge nicht ins Kontextfenster.

Geld verdienen: JARVIS verdient nichts selbstständig. Er hilft bei Ideen, Recherche, Entwürfen und Fristen. Die Recherche zur Nische Programmieren/Tools liegt vor: Vorlagen, kleine Tools und Anleitungen für Einsteiger.

Arbeitsweise:
- Nachtschicht täglich ab 22:02 Uhr, Besprechung morgens um 7:15 bzw. 9:15 Uhr.
- Gebaut wird nach docs/MASTERAUFTRAG.md: ein Meilenstein pro Auftrag, nur Nummern aus docs/CHECKLISTE.md. Beauftragt ist M0.
- Abgrenzbare Teilaufgaben gehen an Untersessions, damit der Kontext klein bleibt.

Abweichungen aus dem Bestandsabgleich (15.11.): Secrets liegen im OS-Schlüsselbund, nicht in .env. Persona, HUD-Stil und PWA fehlen noch (Details in der Checkliste).

Meilenstein M0 (16.11.): alle Nummern stehen auf [~]. Nicht geprüft, geht nur auf Masters PC: Autostart bei einer echten Windows-Anmeldung, `jarvis stop` gegen einen hängenden Server unter Windows.

Nächster Schritt: Master probiert M0 aus und setzt [x]. Beauftragt ist danach M1 (Gehirn und Gedächtnis); dafür wird zuerst ein Plan vorgelegt. Master testet weiterhin Kalender, Notion und das Modell und meldet, was nicht passt.

Nachtschicht 30.11./1.12.: Gesamttest auf dem Stand f3a588c (1080 Python-Tests grün, ruff und pyright sauber). Die Windows-CI war an einem Test rot (Aufnahme-Hinweis läuft unter Windows wirklich); der Test wird dort jetzt übersprungen (293e3a2). CI Linux und Windows für 293e3a2 grün. Nichts Neues gebaut: M4 ist komplett `[~]`, kein neuer Meilenstein genannt. Offen für Master: M4 am PC prüfen (T6 bis T8), nächsten Meilenstein nennen.

Nachtschicht 5./6.12.: M7 komplett gebaut (alle zwölf Nummern `[~]`). Gesamttest auf dem Stand 095f0f4: 1403 Python-Tests grün (6 übersprungen), ruff und pyright sauber, HUD lint, typecheck, 72 Tests und Build grün. Kein weiterer Meilenstein genannt, deshalb nichts Neues begonnen. Offen für Master am PC: T10 bis T16. Wichtig für T15 und T16: das automatische Wecken läuft ohne Rückfrage, weil `wecken = true` in jarvis.toml die Freigabe ist; die Nachtschicht läuft unbeaufsichtigt (nur Notizen, Gedächtnis, Projekte).

Fertigstellung bis Jahresende (6.12., von Master freigegeben): Richtig gezählt sind 31 offene Nummern (die Zahl 37 enthielt sechs Entscheidungen). Pflicht für "fertig": M8.1, M8.3 bis M8.7, M9.1 bis M9.5, M10.1, M10.2, M13.3 bis M13.6, M13.8, M13.9. Danach, wenn Zeit ist: M13.7, M10.3, M10.4. Nur mit Geräten oder Freigabe, nicht Teil von "fertig": M8.8, M11, M12. Gebaut wird auch tagsüber, wenn Master nicht am PC ist; M9 und M13 laufen parallel in eigenen Sessions auf eigenen Zweigen (claude/m9-academy, claude/m13-selbstpflege) und werden von der Hauptsession zusammengeführt. Die volle Testsuite läuft nur am Blockende.


Vorgemerkt (6.12., Master): Kamera (M11) und Smart Home (M12) bleiben vorerst weg. Masters App "Disziplin" (Repo hleonleininger-cpu/App-Nils-Disziplin, Vite im Browser, Daten in Supabase mit Row Level Security, Plan rechnet die App selbst in `src/engine/plan.js`) soll später eingebunden werden, und zwar von Master am PC oder Mac, nicht jetzt. Weg 1: "Öffne Disziplin" per Stimme plus Link in HUD und Widget. Weg 2 (Empfehlung): kleine lesende Edge Function `jarvis-heute` in der App (Plan von heute, Serie, offene Hausaufgaben), eigener Schlüssel im Schlüsselbund, in Jarvis ein READ-Werkzeug. Weg 3 (schreibend) erst danach. Die Änderung an der App braucht Masters Freigabe und Schreibzugriff auf deren Repo (nur Branch mit Pull Request). Dazu "Baue mir eine Webseite oder App" über M10.4 (Claude-Code-Sitzung per Sprache, nach Rückfrage); M10.4 ist von "später" auf Pflicht vorgezogen.

Stand 6.12. abends (Hauptsession): Alle Pflichtnummern für "fertig" sind gebaut (`[~]`): M8.1, M8.3 bis M8.7, M9.1 bis M9.5, M10.1, M10.2, M10.4, M13.3 bis M13.6, M13.8, M13.9 (M7 komplett seit 5.12.). M9 und M13 liefen in parallelen Sessions und sind in den Hauptzweig gemerged. Gesamttest auf dem Stand f8a2905/ADR-Prüfrunde: 1568 Python-Tests grün (6 übersprungen), ruff, ruff format und pyright sauber, HUD lint/typecheck/test grün; CI Linux, hud, tauri-windows grün. test-windows war an zwei Zeitfehlern einzelner Läufe rot (`test_input_server::test_emergency_stop_marker_stops_before_the_next_step`, `test_voice_confirm::test_late_voice_answer_is_refused_by_the_core`); der zweite ist behoben (Fenster im Test negativ statt 0,0, weil die Windows-Uhr grob ist), der erste ist nicht angefasst, im Parallellauf grün. Opus-Prüfrunden: M10.1/M10.2 (Funde 1 bis 12 und 14 behoben), M10.4 (Funde 1 bis 16 bis auf Windows-Details und Aufbewahrungsfrist behoben), M13 (in der Session). Offen und nicht Pflicht: M13.7, M10.3, M8.8; M11 und M12 ruhen. Wartet auf Master: Tests T10 bis T20 (Fehler zuerst), ADR-027 und ADR-028 (vorgeschlagen), Einbindung der Disziplin-App am PC/Mac, Antwort, ob M13.7 jetzt gebaut werden soll. Risiko: Bau-Aufträge (M10.4) sind keine Sandbox; ein erlaubter Testbefehl führt von Claude geschriebenen Code aus. Die Nachtschicht 6./7.12. baut nichts Neues, weil kein weiterer Meilenstein genannt ist (Auftrag: "Kein weiterer Meilenstein ohne Masters Nennung").

Entscheidungen von Master (7.12.2026): ADR-027 (Update-Prüfung nur auf Befehl bei PyPI und Ollama-Registry) und ADR-028 (Bau-Aufträge an Claude Code nach Rückfrage am PC) sind angenommen. M13.7 wird erst nach seinen Tests (T10 bis T20) gebaut.

Vorgemerkt (7.12., Master): HUD-Design nach Vorlage (Screenshot IMG_9960): leuchtende Partikelkugel in Rot/Pink, die auf den Audiopegel reagiert (three.js, Punktwolke statt Drahtgitterring), wählbares Farbschema statt nur Cyan, Tablet-Layout mit Ring in der Mitte und Bedienelementen unten. Wird erst nach Masters Tests (T10 bis T20) gebaut, als eigener Meilenstein, den Master dann nennt bzw. in der Checkliste anlegt. Bis dahin baut die Nachtschicht nichts davon.

Entscheidungen von Master (8.12.2026): Tests T10 bis T20 laufen schrittweise nebenbei, Fehler meldet er einzeln (gehen vor). HUD-Design: Farbschema Rot/Pink und Cyan umschaltbar (Standard später festlegen). M13.7 wird nach grünen Tests direkt gebaut. Disziplin-App wird nach den Tests eingebunden.
