# Ultron und JARVIS im Vergleich (Stand 24.12.2026)

Grundlage: OpenUltron, Commit `0c8f905` (gelesen am 23.12.) und die 17 Commits danach bis `3371dcd`
(24.12.). Nur auf GitHub gelesen, nichts heruntergeladen oder ausgeführt. Die Handy-App von Ultron
bleibt außen vor (Masters Auftrag: später). "Gebaut" heißt: mit automatischen Tests geprüft; was am
echten Gerät noch fehlt, steht in `ABNAHME-V1.0.md`.

## Prüfung nach Auftrag V1.0, Abschnitt 3

| Frage | Ergebnis |
|---|---|
| Quelle | `github.com/codeWithNitish01/OpenUltron`, angelegt am 28.11.2026, 3689 Sterne, 596 Forks |
| Lizenz | Apache 2.0, Nutzung mit Herkunftsangabe erlaubt. Baut auf OpenJarvis (Stanford, Apache 2.0) auf. Der 3D-Kopf (CC BY 3.0) und das Stimmmodell WeSpeaker (CC BY 4.0) müssten einzeln genannt werden; beides nutzen wir nicht |
| Wartung | aktiv, letzter Stand vom 24.12.2026, 89 offene Meldungen. 77 Commits stammen von einer Person, das ist ein Risiko |
| Abhängigkeiten | über 20 Python-Pakete im Kern, dazu Rust und React. Das Projekt meldet selbst zwei auffällige Pakete (setuptools, diskcache) |
| Cloud | Vorgabe ist ein Cloud-Modell (OmniRoute). Angebunden sind unter anderem OpenRouter, OpenAI, Google, Anthropic, Groq, DeepSeek und NVIDIA |
| Datenübertragung | Pilot und Kamera schicken Bilder an ein Cloud-Bildmodell, Mailtexte gehen an das gewählte Modell. Beides verbietet unsere ADR-035 für Mails, und Bildschirmbilder bleiben bei uns lokal |
| Telemetrie | PostHog ist eingebaut, aber abgeschaltet: Die Prüffunktion gibt immer "nein" zurück, im HUD sind die Aufrufe leer (im Code nachgesehen) |
| Berechtigungen | der Server hört nur auf 127.0.0.1; Mikrofon, Kamera, Maus und Tastatur wie bei uns |
| Windows und macOS | Hauptziele sind Windows und Android; macOS und Linux gehen mit eigener Einrichtung |
| Auffällig | Das Paket enthält ein Modul zum Schürfen von Kryptowährung ("Pearl"). Es startet nur auf Befehl. Es wird nie übernommen |

**Entscheidung:** Kein Paket, kein Skript und kein Programm aus Ultron kommt in den Hauptzweig.
Funktionen bauen wir im vorhandenen Core nach. Übernommen ist bisher nur die Aufteilung des HUD
(`hud/src/theme/ultron.css`), Herkunft und Lizenz stehen in `hud/NOTICE` und `hud/licenses/`.

**Neu bei Ultron seit dem 23.12. und was wir damit machen:**

| Neu | Bei uns |
|---|---|
| Klicken in Fenstern ohne lesbare Knöpfe, über Texterkennung | fehlt. Sinnvoll, aber erst nach Version 1.0, mit unserer eigenen Texterkennung |
| Tagessumme der Bildschirmzeit | Der dort behobene Fehler kommt bei uns nicht vor |
| Klarere Gründe, wenn etwas scheitert | vorhanden (J-016), heute um erfundenes Nachsehen ergänzt |
| Prüfung von Mikrofon und Cloud in `doctor` | `jarvis voice doctor` gibt es; die Cloud ist ohne Schlüssel nicht prüfbar |
| Ansicht für Barrierefreiheit und ADHS | fehlt, nicht für Version 1.0 geplant |
| Sicherheitsupdates von Paketen | betrifft uns nicht, wir nutzen den Code nicht |

## Was wir haben

| Funktion | Stand bei JARVIS |
|---|---|
| Sprechen und tippen, Wake Word ohne Hände | "Hey Jarvis", Whisper lokal, Piper |
| Nur auf die eigene Stimme hören | Stimmerkennung (TitaNet), am PC aus und nicht angelernt |
| Cloud-Modell mit lokalem Rückfall | NVIDIA nach ADR-035, noch ohne Schlüssel |
| Wetter, Websuche, Erinnerungen, Timer, Gedächtnis | vorhanden |
| Kalender | iCloud; Google nur lesend gebaut, ohne Zugang |
| Mail lesen und Entwürfe | iCloud und Gmail gebaut, am PC ohne Zugang; Gmail sendet nie |
| Morgen-Briefing | Wetter, Termine, Nachrichten, Anzahl ungelesener Mails; auch zur festen Zeit |
| Musik, Lautstärke, Helligkeit, Apps öffnen und schließen, Sperren | PC und Mac, meist ohne Modell |
| Dateien, Zwischenablage, Webseiten öffnen und lesen | vorhanden |
| "Was ist auf meinem Bildschirm?" | lokales Bildmodell, am PC eingetragen, noch nicht abgenommen |
| PC-Pflege | Nutzungszeit läuft; Autostart und Temp-Dateien mit Rückfrage gebaut |
| Telegram | Text und Sprachnachrichten gebaut, wartet auf Masters Bot |
| Kamera-Fragen, offene Hand stoppt | am Mac gebaut, nie mit echter Kamera gelaufen |
| Aussehen des HUD | nach Ultron und Masters Videovorlage neu gebaut, schwebende Kugel verschiebbar |
| Offline nutzbar | Ollama lokal |
| Farben | 19 Farben per Sprache (Ultron: 7) |
| Rückfrage vor Senden, Kaufen, Löschen | vorhanden, Zahlungen gesperrt |

## Was schwächer ist

| Funktion | Ultron | JARVIS heute |
|---|---|---|
| Pilot (selbst klicken, scrollen, tippen) | bis zu 8 Ansichten, klickt neuerdings auch per Texterkennung | mehrere Ansichten, eigener Zeiger, Stopp mit 2× Esc, Mausbewegung, Not-Aus oder Ecke; höchstens 10 Schritte je Aufruf und 8 Modellrunden je Auftrag; nur Fenster mit lesbaren Knöpfen; am PC noch nicht geprüft |
| Tempo ohne festen Befehl | Cloud-Modell | das lokale Modell braucht deutlich länger; Zeiten misst Master am 25.12. |
| Stimme | tief, metallisch | Piper Thorsten |

## Was wir anders machen oder nicht übernehmen

- **Ein System:** Funktionen kommen als Werkzeuge und feste Befehle in den vorhandenen Core. Kein
  zweiter Server, kein OmniRoute, keine Kopie ganzer Module.
- **Mail:** Ultron schickt Mail-Fragen ans gewählte Cloud-Modell. Bei uns bleiben Mail-Inhalte
  lokal (ADR-035). Das gilt auch für den Pilot in Gmail: Dort plant nur das lokale Modell.
- Übernommener Code wird mit Herkunft gekennzeichnet (`NOTICE`, Apache 2.0).

## Nachtrag: "ALLES, was Ultron kann" (Master, 23.12.)

Der erste Vergleich folgte dem README. Im Code steckt mehr (das meiste aus OpenJarvis, auf dem
Ultron aufbaut). Es kommt nach den Etappen oben dran:

| Funktion | Bei uns | Braucht | Punkt |
|---|---|---|---|
| Quellen: Drive, Kontakte, Aufgaben, Apple-Notizen, Nachrichten-Feeds, GitHub-Meldungen, Outlook, Dropbox, Obsidian, Strava, Oura | Notion, Kalender, Mail, Spotify, Wetter, Apple-Notizen, Nachrichten, GitHub, Obsidian; der Rest fehlt | Konten von Master | M17.14 |
| Kanäle: WhatsApp, Discord, Signal, SMS und weitere | Telegram, Discord, WhatsApp und SMS vorbereiten gebaut; Signal fehlt | Bots und Freischaltung | M17.15 |
| Suche über eigene Dateien und Anhänge | gebaut | Ordner und Mailkonto | M17.16 |
| Eigenen Code auf Zuruf erweitern | gebaut über Forge, nie mit Ja gelaufen | Rückfrage, eigener Zweig | M17.17 |
| Befehle und Code am Windows-PC ausführen | gebaut, am PC eingeschaltet, bisher nur mit Nein geprüft | Rückfrage am Bildschirm | M17.18 |
| Handy-App mit Kopplung | iPhone-Seite | Master: später | M17.19 |
| Bug-Bounty-Werkzeuge | nein | ein Programm, das Master das Testen erlaubt (meist ab 18) | M17.20 |

## Name (Masters Wunsch vom 23.12., ganz am Ende)

Der Assistent heißt dann **Ultron** und hört weiter auch auf "Hey Jarvis". Ultron erkennt sein
Aufwachwort über die Spracherkennung (Whisper) statt über ein eigenes Weckwort-Modell; so lässt
sich "Hey Ultron" ohne Training ergänzen.

## Neue Abhängigkeiten, die vorher Masters Ja brauchen

- Etappe 4: `uiautomation` (Windows). Etappe 5: `pyobjc` (Mac).
- Etappe 8: MediaPipe (Handerkennung). Etappe 9: keine oder wenige (three.js ist schon da).
- Etappe 6 und 7: Zugänge, die Master selbst anlegt (Google-Anmeldung, Telegram-Bot).
