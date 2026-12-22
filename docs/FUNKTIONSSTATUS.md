# Funktionsstatus: was wirklich geht (Stand 19.12.2026, PC)

Je Funktion: **COMPLETE** (gebaut, getestet und zuletzt am genannten Tag live gesehen),
**PARTIAL** (geht teilweise oder nur unter Bedingungen), **PLANNED** (nur vorbereitet oder geplant),
**NOT STARTED**, **BLOCKED**. "Live" heißt: gegen den echten Core am PC ausgeführt und das Ergebnis
gesehen, nicht nur ein Test. Ein Test allein ergibt höchstens PARTIAL. Quelle der Wahrheit für
Meilensteine bleibt `docs/STAND.md`; hier steht, was ich am 18./19.12. selbst belegen konnte.

## Bedienung: Sprache, HUD, Gespräch

| Funktion | Status | Beleg (wann, wie) | Lücke |
|---|---|---|---|
| "Hey Jarvis", Sprechtaste, Sprachausgabe | COMPLETE | von Master am PC und Mac bestätigt (STAND.md) | Der Sprachclient startet nicht mit Windows (nur Core und Ollama) |
| HUD: Holographic Core, sechs Zustände | COMPLETE | 93 HUD-Tests, `tsc`, `eslint`, Build; Demo-Modus `?demo` am 18.12. gesehen | Bildrate nicht gemessen |
| HUD live mit echtem Core | PARTIAL | HUD-Code und Tests; vom Core-Anschluss habe ich nichts live gesehen (Token gehört Master) | Zusammenspiel Stimme, HUD, Core nur von Master prüfbar |
| Gespräch mit Verlauf | PARTIAL | Verlauf je Sitzung im Arbeitsspeicher | Nach einem Core-Neustart ist der Verlauf weg (eine laufende Fragerunde müsste neu beginnen) |
| Mission-Control-Ansichten per Sprache ("Analysiere meinen Computer", "Zeig mir meine Termine/Aufgaben", "Mission Control", "Schließ die Ansicht") | PARTIAL | 20.12. live am Core: alle fünf Sätze antworten ohne Modell aus echten Daten. Server-Ereignis `view` (nur der Name), HUD-Regel "Ansicht" mit 30 s Anzeigedauer und hervorgehobener Kachel: Tests grün (94 HUD-Tests, Build) | Das Aufleuchten im echten HUD habe ich nicht gesehen (Token ist deins); bitte einmal mit Stimme und HUD ausprobieren |

## KI und feste Befehle (ohne Modell)

| Funktion | Status | Beleg | Lücke |
|---|---|---|---|
| Lokales Modell `qwen3.5:4b`, freie Fragen | COMPLETE | 19.12. live: Router-Frage in einem Satz richtig beantwortet | kleines Modell, bei freien Aufgaben unzuverlässiger |
| Uhrzeit, Wetter, Timer anzeigen, Tagesübersicht, Umrechnen, Termine lesen | COMPLETE | 19.12. live, Antworten richtig | Zeiten nicht neu gemessen (frühere Messung: Wetter etwa 2,5 s) |
| Wie viel Speicher ist frei? (Systemstatus per Frage) | PARTIAL | 19.12. live: "Das weiß ich nicht". Ursache: der Server `system` steht nicht in der PC-Konfiguration | Eintrag in `core/jarvis.toml` (braucht dein Ja); Kachel "System" läuft |
| Mail an mich (Entwurf, Rückfrage, Senden nie ohne Ja) | PARTIAL | Mac 18.12. bestätigt; am PC kein Mail-Server: seit 19.12. ehrliche Meldung statt erfundenem Entwurf (Test) | am PC nicht eingerichtet |
| Notizen, Timer, Gewohnheiten, Gedächtnis | COMPLETE | Test-Core 19.12. live (Timer gestellt, Daten im Testordner); Gedächtnis laut STAND.md | |
| Musik (Spotify) | PARTIAL | laut STAND.md und DEMO bestätigt; am 19.12. nicht neu geprüft | braucht aktives Spotify-Gerät |

## Computer und Browser

| Funktion | Status | Beleg | Lücke |
|---|---|---|---|
| Webseiten öffnen ("Öffne die Schach-App") | COMPLETE | 19.12. live: "Schach-App ist offen"; 18.12. Netflix am PC und Mac | öffnet nur, kein Anmelden |
| Bilder zeigen, mehrere Tabs | COMPLETE | 18.12. live (Bilder 9 s, 3 Tabs 10,6 s) | Trefferqualität hängt an der Websuche |
| Apps öffnen, Fenster, Maus und Tastatur, Bildschirm lesen | PARTIAL | Server `pc`, `input`, `screen` mit Tests; Windows-Probe von PC Chat am 14.12. | am PC in der Konfiguration nicht aktiv, heute nicht live geprüft |
| Foto lesen (Texterkennung) | PARTIAL | Befehl und Tests | heute nicht live geprüft |

## Entwicklung und Hintergrund

| Funktion | Status | Beleg | Lücke |
|---|---|---|---|
| "Mach Euro-Wellness besser" | COMPLETE | 18.12. live: Rückfrage, echter Claude-Code-Lauf (2 min, 15 Dateien) | Qualität beurteilt Master |
| Webseite bauen (Fragerunde, Recherche, Auftrag, Vorschau) | COMPLETE | 19.12. live, **Testlauf mit erfundenen Angaben** ("Musterschule Aplerbeck", jede Seite als Testlauf gekennzeichnet): 8 Fragen, Recherche, Rückfrage, Bau in 86 s, Seite im Chrome geöffnet, Handy-Ansicht geprüft | 20.12. zusätzlich mit **echten öffentlichen Daten** des Goethe-Gymnasiums Dortmund (Auftrag 42ddf653, 118 s, sechs Seiten, ohne Lehrkräftenamen): Seite im Browser angesehen (Handy-Breite), alle Unterseiten erreichbar, keine externen Dienste; offen bleiben Fotos, Logo, Impressum und Datenschutz (als Platzhalter markiert, nichts erfunden) und der Tag der offenen Tür (Termin unbekannt; die genannte Anmeldefrist ist vorbei). Nichts hochgeladen |
| Vorschau ("Zeig mir die Vorschau") | COMPLETE | 19.12. live: Chrome-Fenster "Musterschule Aplerbeck … (Testlauf)". Fund beim echten Test: Seite lag im Unterordner, behoben | Vite-Projekte brauchen erst einen Build (ehrliche Meldung) |
| Hochladen eines fertigen Zweigs | COMPLETE | 18.12. live, `jarvis/d124152e`, nach Masters Ja, nie `main` | |
| Bau-Auftrag übersteht Core-Neustart | COMPLETE | 19.12. live: Core mitten im Auftrag beendet und über das Autostart-Skript neu gestartet, Läufer lief weiter | |
| Spiegel: PC-HUD zeigt Mac-Core (ADR-034, Abstecher) | PARTIAL | 20.12. gebaut und mit Test-Core als Quelle live geprüft (Zustand "Denkt" kam im Status-Bus an, Hardware-Profil blieb draußen); 10 Tests, Standard aus | 20.12. abends am PC eingeschaltet (Masters Ja, Backup `jarvis.toml.bak-20261220-spiegel`, `mac_spiegel` gesetzt, `[spiegel] aktiv = true`); der Core versucht die Verbindung (Log `spiegel_disconnected`), weil der Mac schlief; echte Spiegelung mit dem Mac-Core noch nicht gesehen |
| Kalender: Termin anlegen und löschen | PARTIAL | 21.12. live gegen iCloud (mit Masters Ja), zweimal: anlegen nach Rückfrage, löschen nach Rückfrage, Kontrolle: morgen leer. Nach der Reparatur: Löschen und Ändern finden den Termin über Titelteil und Zeitraum (ein Werkzeugaufruf, keine Kennung nötig), Antwort ist der nüchterne Satz ohne falsche Zusätze; Tests grün | per Text, nicht per Stimme; weiter langsam (anlegen 46 s, löschen 54 s: das Modell braucht etwa 30 s, bis es das Werkzeug wählt); Ändern und Verschieben nicht live geprüft |
| Kalender: fester Befehl „Trage … den Termin … ein" | PARTIAL | 22.12. gebaut: Tag und Uhrzeit ohne Modell, gewohnte Rückfrage; Tests mit Beispielsätzen | noch nicht live, Zeit nicht gemessen |
| YouTube: Suche und neuestes Video eines Kanals | PARTIAL | 22.12. gebaut: feste Befehle und Werkzeug `youtube_open`; bei unsicherem Kanal nur die Suche, ehrlich gesagt; Tests ohne Netz | noch nicht live; braucht `youtube_open = "READ"` in jarvis.toml; Stoppen/Fortsetzen nicht gebaut |
| Erinnerung ("Erinnere mich morgen um 18 Uhr daran ...") | PARTIAL | 20.12.: Modell nahm `set_alarm` (Wecker, klingelt nur solange JARVIS läuft) statt Notiz mit Erinnerung, Eval 1 von 3; jetzt bekommt es bei "Erinnere mich ..." nur `add_note` (`befehle.is_reminder`), Eval 4 von 4, Test belegt Erkennung | nicht live am Core und nicht über einen Neustart geprüft; Alltags-Evals gleichzeitig: Kalender ändern 3/3, löschen 3/3, Gedächtnis speichern 3/3 und abrufen 3/3, Systemstatus 3/3; "Was steht heute an? Ich bin in Dortmund." ruft ohne festen Satz kein Werkzeug auf (0/3 im Eval): jetzt fester Befehl mit kurzem Zusatz (`_day_overview`), live am PC-Core 8,0 s mit echtem Wetter, Terminen, Aufgaben und Systemwarnung |
| Sprachantworten und Fehler gesprochen | PARTIAL | 20.12.: Sprachstil im Systemprompt verschärft (ein Satz bei einfachen Fragen, keine Kennungen, Rückfrage bei Unklarem); fällt das Modell aus, sagt JARVIS per Stimme nur "Mein Sprachmodell antwortet gerade nicht. Versuch es gleich noch einmal." statt Adresse und Befehl (Test belegt, Text bleibt am Bildschirm unverändert); live am PC-Core mit `voice: true`: Antworten 1 bis 3 Sätze | Befund live: dasselbe Modell braucht für "Hauptstadt von Australien" 26 s, für Frankreich 4,2 s; eine Antwort erfand dazu "Sydney und Melbourne sind keine Städte" (Qualität des 4B-Modells); Echtsprache am Mikrofon nicht geprüft |
| Antwortzeit bei Gespräch und Allgemeinwissen | PARTIAL | 20.12.: Ursache der 25 bis 33 s gefunden und gemessen: Grafikkarte Radeon RX 570 verarbeitet nur rund 130 Prompt-Tokens je Sekunde (ohne `think` und mit `reasoning_effort=none` ist das Modell selbst schnell, 0,6 s); Systemprompt (rund 900 Tokens) plus 10 angebotene Werkzeuge kosten je Antwort gut 20 s. Reines Gespräch und Allgemeinwissen (`befehle.is_small_talk`, klares Eröffnungswort, kein Bezug auf eigene Daten, Aktuelles oder Aktionen) bekommt jetzt keine Werkzeuge: live am PC-Core 9 bis 15 s statt 25 bis 33 s; Evals Gespräch 12 von 14 | Wissensfragen mit Werkzeug (Wetter in Köln, Kalender) brauchen weiter 20 bis 35 s; die Ähnlichkeitsbewertung der Werkzeuge trennt Gespräch nicht von Aufträgen (0,58 bis 0,73 bei beiden); Qualität: einzelne Antworten des 4B-Modells sind schwach ("Photosynthese" Unsinn, "Sydney und Melbourne sind keine Städte"); Hebel danach: kürzerer Systemprompt, kürzere Werkzeugtexte, schnellere Grafikkarte oder größeres Modell nur mit Master |
| Wetter jetzt, morgen, übermorgen ohne Modell | COMPLETE | 21.12. live am PC-Core mit Ort: jetzt 6,2 s, übermorgen 3,6 s (vorher 37,9 s mit falschem Wochentag) | "am Freitag" geht weiter ans Modell |
| "Einen Moment." bei langsamen Antworten | PARTIAL | 21.12.: nach 3 s ohne Antwort, Test mit Attrappen | nicht am Mikrofon gehört; Sprachclient muss neu gestartet werden |
| Gedächtnis und Erinnerung nach Neustart | PARTIAL | 20./21.12. live am PC-Core: Fakt und Erinnerung überleben den Neustart; "Was ist mein X?" und "Wie heißt mein X?" werden jetzt ohne Modell aus dem Gedächtnis beantwortet (`befehle.memory_topic`, nur eigene Einträge, keine Dateien), live zweimal richtig, 13 bis 15 s | Andere Fragewörter gehen weiter ans Modell; 13 s kommen vom Start der Werkzeug-Server; Testeinträge "Zitronenbaum42" und "JARVIS-Persistenztest löschen" liegen noch vor |
| Disziplin-App lesen über jarvis-api | PARTIAL | 21.12.: Werkzeug `disziplin_lesen` (woche, ziele, klausuren, training, schlaf, karten, tagesbericht), nur lesend, mit Attrappen getestet; in `jarvis.example.toml` als READ | Nie gegen die echte Function gelaufen: auf dem PC ist kein Zugang hinterlegt (`jarvis secrets set disziplin`); am 21.12. mit Masters Ja in `jarvis.toml` eingetragen (nur `disziplin_heute`, `disziplin_lesen`), Core ruft `disziplin_heute` auf und meldet "nicht eingerichtet" |
| Frage nach dem anderen Rechner | PARTIAL | 20.12.: "Wie viel Speicher ist am Mac frei?" am PC-Core (und umgekehrt) antwortet fest und ohne Modell: Werte des anderen Rechners liegen hier nicht vor; Test belegt Erkennung und dass der Hub nicht startet | Nur Systemwörter (Speicher, RAM, CPU, Akku, Festplatte) mit "am/auf dem Mac/PC"; Live-Test am laufenden Core steht aus; echter Zugriff aufs andere Gerät (pcnode am Mac) fehlt weiter |
| Tempo fester Befehle | PARTIAL | 20.12.: Uhrzeit, Datum und die Ansichten "ruhe" und "system" starten die Werkzeug-Server nicht mehr, Ansichten holen nur, was sie zeigen; PC gemessen (inkl. 3,8 s CLI-Start): "Schließ die Ansicht" 14,7 auf 5,9 s, Uhrzeit 11,1 auf 6,0 s; Test belegt, dass der Hub nicht startet | Ursache war der Hub, der bei jeder Anfrage alle Server neu startet (Absicht gegen Prozess-Lecks); 20.12. abends: "Zeig mir meine Termine" startet nur den Kalender-Server (`hub_tools`), PC 6,7 s statt 9 bis 13 s (Rest ist das Netz zu iCloud), "Zeig mir meine Aufgaben" 1,4 s; am Mac nicht neu gemessen |
| Zusammenführungs-Vorschau (ADR-033 Schritt 3) | PARTIAL | 20.12.: `claude_merge_preview` listet gemeinsam geänderte Dateien zweier Aufträge (nur lesen, nur Namen); Tests mit Fake-Claude grün | mit echten Aufträgen noch nicht benutzt; in Masters `jarvis.toml` nur mit seinem Ja eintragen |
| HUD-Autostart (PC) | PARTIAL | 20.12.: Tauri-Release-Build ohne Installer (`npm run tauri build -- --no-bundle`, 3:49 min); Start-/Stop-Skript starten und beenden `jarvis-hud.exe` (Schalter `-OhneHud`); mit Masters Ja `host = 127.0.0.1` + `phone_host` (Tailnet) in `jarvis.toml` (Sicherung `.bak-20261220-hud-lokal`), vorher konnte das HUD den nur im Tailnet lauschenden Core nicht erreichen; HUD verbunden (grüner Punkt, BEREIT), "Mission Control" über die API öffnet die SYSTEM-Kachel (Fenster-Screenshot); Mac erreicht den PC weiter (200, ohne Token 401) | 20.12. 15:45: Kacheln im Gehirn-Modus jetzt festes Feld unten links (vorher lief die Seite über, Bildlaufleiste); HUD-Tests 94 grün, Fenster-Screenshot geprüft; Termine und Missionen erschienen erst bis zu 75 s nach "Mission Control" (der erste Ladeversuch wird von der eigenen Anfrage abgebrochen); Wiederholung jetzt nach 10 s (`CANCEL_RETRY_SECONDS`), live gemessen: 12 s; `jarvis chat` erreicht das HUD nicht (eigener Prozess, nur API/Sprache); Verhalten nach Neustart noch nicht geprüft |
| Autostart und Tagesfenster 14:00 bis 22:30 | PARTIAL | 20.12.: Skripte `jarvis-start-pc.ps1` (Core, Ollama, Sprachclient) und `jarvis-stop-pc.ps1`; geplante Aufgaben "JARVIS Start" 14:00 und "JARVIS Stop" 22:30 eingerichtet (nächster Lauf angezeigt); Anmelde-Verknüpfung startet nur im Fenster; Zyklus Stop, Start live: Core oben nach 6 s | **20.12. 14:38 echter Windows-Neustart:** nach der Anmeldung liefen Core (/health 200, Log 14:40) und Ollama von selbst, Aufgaben und Verknüpfung blieben erhalten; Aufgaben laufen nur bei angemeldetem Benutzer; Sprachclient stieg aus, weil das Mikrofon "Airpods" nicht verbunden war; HUD startet nicht mit |
| Zustand nach Neustart | PARTIAL | Notizen, Gedächtnis, Akademie, Projekte (SQLite), Nachtschicht und Routinen (Dateien), Aufträge (Ordner) bleiben; Verlauf nicht | siehe oben |
| Nachtschicht, Routinen, Wächter, Heartbeat | PARTIAL | Code und Tests (STAND.md) | in dieser Mission nicht live geprüft |
| Test-Core für Informatiker | COMPLETE | 19.12. live: eigener Core Port 8799, Uhrzeit und Timer, Daten nur im Testordner, echte Notizen unverändert | Wetter braucht Netz, freie Fragen ein eigenes Ollama |

## Langfristig

| Funktion | Status | Anmerkung |
|---|---|---|
| Arbeitsteilung Entwicklungsagenten (Mac, PC, weitere) | PARTIAL | `docs/adr/ADR-033-entwicklungsagenten-arbeitsteilung.md` (Vorschlag); Schritte 1 und 2 gebaut (Liste, Bereichssperre) | Schritte 3 und 4 offen |
| Assistenten-Agenten Astra, Neon, Qwen (M14) | PLANNED | `docs/PLAN-M14.md`, nicht beauftragt |
| Echte Telefonanrufe | NOT STARTED | |
| Bildrate und Last des Kerns | PARTIAL | 20.12. von PC Arbeiter gemessen im sichtbaren Fenster (Demo-Schleife, 88 s): 60 fps (min 59), GPU etwa 7 bis 11 %, Claude-Prozesse etwa 25 % eines Kerns. Ryzen 5 3600, RX 570, 1920x1080 | Es war das Browser-Pane der Claude-App, nicht das Tauri-Fenster (WebView2); die Last ist die des ganzen Prozessbündels; BEREIT und FEHLER nicht gemessen |
| Mehrere Bau-Aufträge parallel mit Bereichssperre, `claude_list` | PARTIAL | 20.12. Tests: höchstens ein Auftrag je Bereich (auch Unterbereich), Liste ohne Auftragstext | `claude_list` fehlt in der PC-`jarvis.toml` (Masters Ja); Zusammenführungs-Vorschau fehlt |
