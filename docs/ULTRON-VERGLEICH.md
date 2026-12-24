# Ultron und JARVIS im Vergleich (Stand 23.12.2026)

Grundlage: OpenUltron, Commit `0c8f905` (Apache 2.0), README und Code gelesen, nichts ausgeführt.
Die Handy-App von Ultron bleibt außen vor (Masters Auftrag: später). "Haben" heißt: gebaut und
getestet, oft nur mit Attrappen; was am echten Gerät fehlt, steht in `STAND.md`.

## Was wir schon haben

| Funktion | Stand bei JARVIS |
|---|---|
| Sprechen und tippen, Wake Word ohne Hände | "Hey Jarvis", Whisper lokal, Piper |
| Nur auf die eigene Stimme hören | Stimmerkennung (TitaNet), auf dem PC gerade aus |
| Cloud-Modell mit lokalem Rückfall | NVIDIA nach ADR-035, noch ohne Schlüssel |
| Wetter, Websuche, Erinnerungen, Timer, Gedächtnis | vorhanden |
| Kalender | iCloud (nicht Google) |
| Mail lesen und Entwürfe, Senden nur mit Rückfrage | iCloud (nicht Gmail) |
| Musik, Lautstärke, Helligkeit, Apps öffnen und schließen, Sperren | PC und Mac |
| Dateien, Zwischenablage, Webseiten öffnen und lesen | vorhanden |
| Offline nutzbar | Ollama lokal |
| Farben | 19 Farben per Sprache (Ultron: 7) |
| Rückfrage vor Senden, Kaufen, Löschen | vorhanden, Zahlungen gesperrt |

## Was schwächer ist

| Funktion | Ultron | JARVIS heute | Etappe |
|---|---|---|---|
| Pilot (selbst klicken, scrollen, tippen) | plant selbst über bis zu 8 Ansichten, liest Namen der Knöpfe (UI Automation), eigener Zeiger, Stopp mit 2× Esc oder Mausbewegung | höchstens 10 Schritte, liest Namen der Knöpfe; seit 24.12. eigener Zeiger, Stopp mit 2× Esc, Mausbewegung, Not-Aus oder Ecke; arbeitet über mehrere Ansichten weiter (nennt nach den Schritten selbst, was neu im Fenster ist, höchstens 8 Modellrunden je Auftrag); am PC noch nicht geprüft | 4, 5 |
| Sofortbefehle | etwa 0,1 s ohne Modell, auch Helligkeit und Apps | viele feste Befehle, aber weniger Fälle; Rest dauert lokal 30 bis 50 s | 3 |
| "Was ist auf meinem Bildschirm?" | lokales Bildmodell erklärt das Bild | nur Texterkennung | 3 |
| Morgen-Briefing | Wetter, ungelesene Mails, Termine, Erinnerungen, Nachrichten, zur festen Zeit | "Was steht heute an" und Routinen, ohne Mails und Nachrichten | 6 |
| Aussehen des HUD | Kugel, Gesicht, Vollbild | Master findet unseres lahm (23.12.): soll genau wie Ultron aussehen | 9 |
| Schwebende Kugel | eigenes kleines Fenster immer oben | Overlay des HUD (Strg+Alt+O) | 9 |
| Stimme | tief, metallisch | Piper Thorsten | 10 |

## Was fehlt

| Funktion | Etappe |
|---|---|
| PC-Pflege: App-Nutzungszeit, Autostart-Programme zeigen und abschalten, alte Temp-Dateien löschen (mit Rückfrage) | 3 |
| Gmail (lesen, Entwürfe, nie senden) und Google-Kalender | 6 |
| Telegram mit Text und Sprachnachrichten | 7 |
| Kamera: Fragen zu dem, was man zeigt | 8 |
| Offene Hand stoppt die Ausgabe | 8 |
| Gesicht (humanoider Look) und Vollbild-Ansicht | 9 |
| Weitere Sprachen | 10 |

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
| Quellen: Drive, Kontakte, Aufgaben, Apple-Notizen, Nachrichten-Feeds, GitHub-Meldungen, Outlook, Dropbox, Obsidian, Strava, Oura | Notion, Kalender, Mail, Spotify, Wetter | Konten von Master | M17.14 |
| Kanäle: WhatsApp, Discord, Signal, SMS und weitere | iPhone, Kommandozeile, HUD, Sprache | Konten, teils Kosten | M17.15 |
| Suche über eigene Dateien und Anhänge | Dateien lesen, Gedächtnis | nichts Neues | M17.16 |
| Eigenen Code auf Zuruf erweitern | Forge (für andere Projekte) | Rückfrage, eigener Zweig | M17.17 |
| Befehle und Code am Windows-PC ausführen | am Mac mit Rückfrage | Rückfrage am Bildschirm | M17.18 |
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
