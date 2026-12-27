# ADR-046: Der PC ist Zentrale und Gehirn, der Mac ist Client

**Status:** angenommen (Master, 27.12.2026, verbindlich). Ersetzt ADR-032.

## Entscheidung
- Auf dem PC laufen alle zentralen Prozesse: Intelligenz, Agenten, KI-Orchestrierung,
  Aufgabenverarbeitung, Gedächtnis und Ausführung.
- Der Mac ist ausschließlich Sprach- und Anzeige-Client: Er nimmt Sprache an, spricht Antworten und
  zeigt das Gehirn (Holographic Core).
- Der Mac ist nicht die Zentrale und keine nötige Abhängigkeit für den Betrieb des PC.
- Ergänzt am 27.12.2026: Ist der PC aus oder nicht erreichbar, hat der Mac zusätzlich einen lokalen
  **Reisemodus** (Entscheidung 2 unten). Er ist eine Betriebsart desselben JARVIS, keine zweite
  Zentrale. Wo ältere Sätze in diesem Dokument dem widersprechen, gilt diese Ergänzung.

## Stand im Code (vor der Prüfung)
Heute gilt noch der Aufbau nach ADR-032: Der Mac hat einen eigenen Core mit Modell und eigenen Daten
und schickt nur Einzelaufträge an den PC (`pcnode`). Die Entscheidung ist damit **noch nicht
umgesetzt**. Prüfung und Umstellungsplan folgen als Abschnitt in diesem Dokument.

## Folgen, die vor dem Umbau zu klären sind
- Ist der PC aus, arbeitet der Mac im Reisemodus (siehe Entscheidung 2).
- Bildschirm und Kamera gibt es heute nur am Gerät selbst (ADR-036, ADR-041). Ein Client, der den PC
  benutzt, gilt als anderes Gerät.
- Daten, die heute am Mac liegen, müssen zum PC. Nichts wird gelöscht.
Sicherheitsgrenzen ändern sich nur mit Masters ausdrücklicher Freigabe.

## Technische Anforderungen (Architekt, 27.12.2026)
Alle Punkte sind Vorgaben für die Umsetzung. Nachgewiesen ist davon noch nichts.

### PC-Eigenständigkeit
- Alle zentralen Prozesse laufen auf dem PC, darunter Agenten, KI-Orchestrierung, Gedächtnis und
  Aufgabenverarbeitung.
- Der PC arbeitet ohne eingeschalteten oder verbundenen Mac.
- Fällt der Mac aus, laufen Aufgaben auf dem PC ungestört weiter.

### Mac-Client
- Mikrofon und Spracheingabe, Weckwort nach den bestehenden Freigaben.
- Sprachausgabe über die Lautsprecher des Mac.
- Holographic Core und Darstellung des Gehirns.
- Anzeige von JARVIS-Status und Agentenaktivität.
- Keine dauerhafte zweite Zentrale. Das lokale Gedächtnis des Reisemodus ist vorläufig und wird
  mit dem PC abgeglichen; der PC braucht es nicht.

### Verbindung und Abgleich
- Verbindung über die bestehende Netzarchitektur.
- Bei Verbindungsverlust arbeitet der PC weiter; der Mac zeigt eindeutig, dass er vom PC getrennt
  ist und im Reisemodus läuft.
- Nach dem Wiederverbinden übernimmt der Mac den aktuellen Stand des PC. Der PC führt.
- Verspätete oder wiederholte Nachrichten führen keine Aufgabe doppelt aus.

### Datenmigration
- Alle Daten und Abhängigkeiten des Mac-Core erfassen (Inventar).
- Jedes Element bekommt ein Ziel: auf den PC, Funktion des Clients oder begründet nicht übernommen.
- Migrationsplan mit Integritätsprüfung.
- Quelldaten bleiben unverändert, bis die Übertragung nachweislich gelungen ist.
- Nichts löschen oder überschreiben, bevor die Übertragung geprüft und ein Rückweg beschrieben ist.
  Danach bleibt für jedes Löschen Masters Freigabe nötig (CLAUDE.md).

### Sicherheit
- Die Grenzen localhost und Tailnet (ADR-003) bleiben.
- Keine neuen Ports, Berechtigungen oder Vertrauensbeziehungen ohne Freigabe.
- Anmeldung und Schutz der Verbindung zwischen PC und Mac prüfen.
- Keine persönlichen Daten oder Geheimnisse unkontrolliert übertragen oder protokollieren.

## Abnahmekriterien
Je Kriterium getrennt festhalten: automatisierter Test, Simulation (echte Prozesse auf einem
Rechner oder Attrappen), Gerätetest. Nur ein Gerätetest mit PC und Mac schließt ein Kriterium ab.

| Nr. | Kriterium | Automatisiert | Simulation | Gerät |
|---|---|---|---|---|
| 1 | Der PC startet und arbeitet ohne Mac | NOT STARTED | NOT STARTED | BLOCKED |
| 2 | Mac wird während einer laufenden PC-Aufgabe getrennt | NOT STARTED | NOT STARTED | BLOCKED |
| 3 | Die PC-Aufgabe läuft trotz Mac-Ausfall zu Ende | NOT STARTED | NOT STARTED | BLOCKED |
| 4 | Der Mac verbindet sich neu und zeigt den aktuellen Stand | NOT STARTED | NOT STARTED | BLOCKED |
| 5 | Ein PC-Neustart stellt einen stimmigen Stand wieder her | NOT STARTED | NOT STARTED | BLOCKED |
| 6 | Wiederholte Nachrichten erzeugen keine doppelten Aufgaben | NOT STARTED | NOT STARTED | BLOCKED |
| 7 | Ist der PC nicht erreichbar, zeigt der Mac eindeutig „getrennt, Reisemodus“ | NOT STARTED | NOT STARTED | BLOCKED |
| 8 | Migration durch Inventar und Integritätsprüfung belegt | NOT STARTED | NOT STARTED | BLOCKED |
| 9 | Sicherheits- und Berechtigungsgrenzen sind unverändert | NOT STARTED | NOT STARTED | BLOCKED |

BLOCKED: PC-Gerätetests sind bis auf Weiteres ausgesetzt (Testregel in CLAUDE.md).

## Abgleich mit bestehenden Entscheidungen
ADR-046 ist für die Aufteilung zwischen PC und Mac maßgeblich.

| ADR | Widerspruch oder Abhängigkeit | Nötige Anpassung |
|---|---|---|
| 032 (ersetzt) | Mac ist Zentrale mit Gedächtnis, Audit, Policy, Geheimnissen und Mac-Werkzeugen; PC-Aufträge sind Einzelaufträge über `pcnode`; bei PC aus übernimmt ein Modell am Mac | Zentrale zum PC; das Modell am Mac bleibt nur für den Reisemodus; Verbleib von Schlüsselbund-Einträgen und Mac-Werkzeugen klären |
| 034 (Vorschlag) | Spiegel läuft vom Mac zum PC und setzt voraus, dass der Mac die Aktivität erzeugt | Richtung und Zweck neu: Der Mac zeigt den Stand des PC. Das HUD spricht nach ADR-024 nur mit localhost, dafür braucht es eine eigene Lösung |
| 036 | „Bildschirm lesen an“ gilt nur am selben Rechner | Am PC unverändert. Ein Mac-Client gilt für den PC als anderer Rechner; den Mac-Bildschirm kann der PC-Core nicht lesen |
| 041 | Foto ohne Rückfrage nur im Sprachgespräch am selben Rechner; ein Client auf anderem Gerät fragt | Die Kamera sitzt am Mac, das Gehirn am PC. Ohne Masters Ja bleibt es bei der Rückfrage, und der Weg für das Bild fehlt noch |

### Betroffene Mac-Funktionen
Kamera und Weckwort-Regel, Bildschirm lesen am Mac, Lautstärke, Fenster und Apps am Mac, freie
Befehle am Mac, Benachrichtigungen und Kalender mit Geheimnissen aus dem Schlüsselbund des Mac.

## Sechs Entscheidungen (27.12.2026, vom Architekten formuliert, von Master übergeben)
Sie beantworten die sechs Fragen, die hier vorher offen standen. Umgesetzt ist davon nichts. Jede
Änderung an einer Sicherheitsgrenze braucht vor dem Bau Masters ausdrückliches Ja.

### 1. Spracherkennung
- Normalbetrieb: Der Mac nimmt auf, der PC erkennt und verarbeitet. Das Weckwort darf der Mac lokal
  erkennen.
- Reisemodus: Der Mac erkennt selbst, lokal, soweit die vorhandenen Komponenten das können.
- Heute: Die Erkennung läuft im Sprachclient (`jarvis_voice/engines/whisper.py`) auf dem Gerät, auf
  dem er gestartet ist. Ton über das Netz zum PC gibt es nicht; das ist neu zu bauen.

### 2. Reisemodus auf dem Mac
- Lokales Modell, Spracheingabe und -ausgabe, ohne Internet nutzbar.
- Nur freigegebene lokale Funktionen; ein lokales Gedächtnis für diese Zeit.
- PC-Agenten, PC-Dateien und PC-Ressourcen erscheinen als „nicht verfügbar“.
- Nach dem Wiederverbinden: Aufgaben, Erinnerungen und Gedächtnisänderungen abgleichen. Konflikte
  (auch: auf einer Seite gelöscht, auf der anderen geändert) erkennen und sichtbar behandeln, nichts
  doppelt. Danach führt wieder der PC. Nichts löschen, bevor der Abgleich geprüft ist.
- Umsetzung mit den vorhandenen Speichern, kein zweites State-System (CLAUDE.md).

### 3. Der PC darf freigegebene Aktionen auf dem Mac ausführen
- Erst nach ausdrücklicher Einrichtung, nur aus einer festen Liste (etwa erlaubte Apps öffnen).
- Keine freie Fernsteuerung, keine selbst erweiterten Rechte, jede Aktion im Audit ohne Inhalte.

### 4. Kamera am Mac, Analyse auf dem PC
- Aktivierung nur nach bewusster Freigabe, sichtbare Anzeige am Mac, keine Speicherung ohne
  gesonderte Freigabe, keine dauerhafte Überwachung.
- Das Bild geht nur verschlüsselt an den PC und wird dort lokal ausgewertet, nie extern.
- Reisemodus: Auswertung lokal am Mac, mit denselben Grenzen.

### 5. Offene Rückfragen bei Verbindungsabbruch
- Der PC speichert offene Rückfragen zentral; der Mac darf den letzten bekannten Stand zeigen.
- Nach dem Wiederverbinden abgleichen, doppelte Ausführung verhindern, Veraltetes erkennen und neu
  fragen. Sichtbar ist, ob noch eine Antwort gebraucht wird.
- Heute: Rückfragen liegen nur im Arbeitsspeicher (`agent/confirmation.py`, `ConfirmationBroker`).
  Sie verfallen nicht erst beim Neustart, sondern auch beim Verbindungsabbruch (die Anfrage wird mit
  dem Chat-Strom abgebrochen, `agent/service.py` `stream`) und nach 120 s ohne Antwort (dann gilt
  Nein). Vorschlag: Eine veraltete Rückfrage gilt nie als Ja.

### 6. Eigenes Geräte-Token
- An das Gerät gebunden, sicher gespeichert (Schlüsselbund), widerrufbar und erneuerbar.
- Ohne gültiges Token keine Verbindung. Nie in Git, Logs oder ungeschützten Dateien.
- ADR-003 (localhost und Tailnet) bleibt. Die technische Lösung wird vorher auf Risiken geprüft.

## Widersprüche, die diese Entscheidungen auslösen
| Womit | Widerspruch | Was nötig ist |
|---|---|---|
| ADR-041 | „Bewusste Freigabe“ gegen Masters Regel „nach Hey Jarvis und eigenem Kamerasatz ohne Rückfrage“; außerdem gilt sie nur am selben Rechner | Master klärt, ob Weckwort plus Kamerasatz als Freigabe zählt, auch wenn das Bild zum PC geht |
| ADR-041, ADR-036 | Ein Mac-Client ist für den PC ein anderes Gerät | Neue, eng begrenzte Vertrauensregel mit Masters Ja |
| Einstellung `phone_token = false` (Master, 17.12.) | „Keine Verbindung ohne gültiges Token“ | Klären, ob das nur für den Mac gilt oder auch für das iPhone |
| ADR-032, `pcnode` | Bisher führt nur der Mac etwas am PC aus; der Weg PC → Mac ist neu | Eigenes ADR mit Aktionsliste und Rückfrage-Regeln |
| ADR-034 | Der Spiegel überträgt nur Anzeige-Zustände, keinen Abgleich | Abgleich getrennt entwerfen, Spiegel nicht dafür erweitern |
| ADR-035 | Ist ein Cloud-Modell Hauptmodell, ist „Reisemodus vollständig lokal“ nicht von selbst erfüllt | Master klärt, ob der Reisemodus mit Internet das Cloud-Modell nutzen darf (Vorschlag: nein) |
| CLAUDE.md „keine parallelen State-Systeme“ | Eigenes Gedächtnis im Reisemodus | Gleiche Speicher und Formate, Abgleich statt zweitem System |

## Zusätzliche Abnahmekriterien
Gleiche Regel wie oben: nur ein Gerätetest schließt ab.

| Nr. | Kriterium | Automatisiert | Simulation | Gerät |
|---|---|---|---|---|
| 10 | Normalbetrieb: Ton vom Mac wird am PC erkannt | NOT STARTED | NOT STARTED | BLOCKED |
| 11 | Reisemodus: Sprache rein und raus, ohne PC und ohne Internet | NOT STARTED | NOT STARTED | BLOCKED |
| 12 | PC-Ressourcen erscheinen im Reisemodus als nicht verfügbar | NOT STARTED | NOT STARTED | BLOCKED |
| 13 | Abgleich ohne Verlust und ohne Doppelte, Konflikte sichtbar | NOT STARTED | NOT STARTED | BLOCKED |
| 14 | Der PC kann am Mac nur, was auf der Liste steht; alles steht im Audit | NOT STARTED | NOT STARTED | BLOCKED |
| 15 | Kamerabild verschlüsselt zum PC, Anzeige sichtbar, nichts gespeichert | NOT STARTED | NOT STARTED | BLOCKED |
| 16 | Offene Rückfrage überlebt Abbruch und Neustart; Veraltetes führt nichts aus | NOT STARTED | NOT STARTED | BLOCKED |
| 17 | Ohne, mit falschem oder widerrufenem Token keine Verbindung; Token nie im Log | NOT STARTED | NOT STARTED | BLOCKED |

## Umsetzungsschritte (Reihenfolge, noch nicht freigegeben)
| Schritt | Inhalt | Kriterien | Masters Ja nötig |
|---|---|---|---|
| S1 | Sicherheitsentwurf für Token, Aktionsliste und Kameraweg | 9, 17 | zum Entwurf nein |
| S2 | Geräte-Token bauen, standardmäßig aus | 17 | ja, zum Einschalten |
| S3 | Offene Rückfragen dauerhaft speichern, Doppelschutz | 6, 16 | nein, solange nur strenger |
| S4 | Mac als Client am PC-Core, PC läuft ohne Mac | 1 bis 5, 7, 10 | ja |
| S5 | Inventar, Migration mit Prüfung, Quelle bleibt liegen | 8 | ja |
| S6 | Reisemodus und Abgleich | 11 bis 13 | ja |
| S7 | Aktionen PC → Mac | 14 | ja |
| S8 | Kamerabild zum PC | 15 | ja |

## Noch offene Fragen
1. Zählt „Hey Jarvis“ plus Kamerasatz als bewusste Freigabe, auch wenn das Bild zum PC geht?
2. Darf der Reisemodus bei vorhandenem Internet das Cloud-Modell nutzen?
3. Gilt die Token-Pflicht auch für das iPhone?
4. Welche Aktionen stehen am Anfang auf der Liste für den Mac?
5. Gewinnt bei einem Abgleich-Konflikt der PC, oder wird jedes Mal gefragt (Vorschlag: fragen, beides
   behalten)?

## Befunde am Code (27.12.2026)

Gelesen, nicht an Geräten ausprobiert; kein Kriterium gilt damit als erfüllt. Stand:
`v1-kandidat` plus `m14-team` (a39479b). Die zwei Sätze "Heute:" oben sind geprüft: Entscheidung 1
stimmt (keine Audio-Schnittstelle im Core; Telegram erkennt auf dem Rechner, auf dem sein Client
läuft), Entscheidung 5 ist berichtigt.

### Was schon passt
| Thema | Beleg |
|---|---|
| Sprachclient nutzt nur HTTP: Adresse einstellbar, Token als Bearer, Antwort als SSE-Strom | `jarvis_voice/core_client.py` (`HttpCoreClient`), `settings.py` `voice.core_url` |
| Spracherkennung, Stimme, Wake Word, Sprecherprofil, Handstopp, Diktat laufen am Client; er braucht weder Ollama noch einen Core auf demselben Rechner | `jarvis_voice/run.py` `build_parts` |
| "Stopp" schließt den Strom (Core bricht ab); "Not-Aus" ruft `POST /v1/stop` am eingestellten Core | `session.py` `interrupt`, `_cut_off`; `core_client.py` `stop` |
| Rückfragen kommen im Chat-Strom an; `/v1/events` liefert Erinnerungen an den Client | `session.py` `_handle_confirm`; `core_client.py` `reminders` |
| Core kann zusätzlich im Tailnet lauschen und bleibt lokal ohne Token | `cli/main.py` `serve` (`phone_host`), `api/app.py` `authorized`, `allowed_hosts` |
| Ein Zugriff von außen gilt als anderes Gerät: kein Bildschirm, keine Kamera, keine freien Befehle | `mcp_hub/hub.py` `_away_forbids`, `api/app.py` `/v1/screen`, `/v1/confirm` |
| Der PC-Core braucht den Mac nicht (`spiegel` und `pcnode` sind Standard aus) | `settings.py` `MirrorConfig`, `jarvis.example.toml` `[mcp_servers.pcnode]` |

### Abweichungen
| Nr. | Abweichung | Beleg |
|---|---|---|
| A1 | Mac-Starter verlangt Ollama und startet immer einen Core auf 127.0.0.1; die Einrichtung lädt ein Modell | `scripts/jarvis-start.command` (`CORE_URL`, Schritte 1 und 2), `scripts/mac-einrichten.sh` (`ollama pull`) |
| A2 | Gedächtnis, Notizen, Erinnerungen, Projekte, Audit und Geheimnisse liegen am Mac; Routinen, Heartbeat, Nachtschicht, iPhone-Zugang laufen an seinem Core | ADR-032, `docs/MAC-EINRICHTEN.md` |
| A3 | Das Tauri-HUD spricht nur mit localhost und kann kein Token senden | `hud/src-tauri/src/core.rs` (`LOCAL_HOSTS`, `local_base`) |
| A4 | Der Spiegel ist für Mac -> PC gedacht; er trägt nur Zustände, keine Rückfragen, kein `show` | ADR-034, `agent/spiegel.py` `MIRRORED` |
| A5 | Die Anleitung setzt am PC `host = <Tailnet-IP>`. Dann erreicht das PC-HUD (localhost) den Core nicht, und auch der PC selbst gilt dort als fern. Richtig: `host = 127.0.0.1` plus `phone_host` | `docs/MAC-EINRICHTEN.md` "PC-Zugriff vom Mac", `api/app.py` `token_required` |
| A6 | Am PC-Core wird "am Mac" bei Aktionen nicht abgefangen: "Öffne Safari am Mac" sucht am PC die App "Safari am Mac" und geht sonst ans Modell; "Stell am Mac die Lautstärke auf 30" geht ans Modell. Nur Systemwerte, Sperren und Ausschalten sagen ab | `agent/befehle.py` `_other_device`, `_here` in `agent/service.py` |
| A7 | Mac-Werkzeuge (Apps, Lautstärke, Fenster, freie Befehle, Pilot, Kamera, Apple-Notizen/-Erinnerungen/-Kontakte, SMS) gibt es vom PC aus nicht. Es gibt keinen Weg PC -> Mac | `mcp_servers/pc/mac.py`, `input/mac.py`, `camera/mac.py`, `apple`; `pcnode` geht nur Mac -> PC |
| A8 | Vom Mac aus sind PC-Bildschirm, PC-Kamera, freie Befehle, Aufnahme und Buchsätze gesperrt. Berichtigung zur Zeile ADR-041 oben: Ein anderes Gerät bekommt bei der Kamera keine Rückfrage, sondern eine Absage | `mcp_hub/hub.py` `_only_here`, `_CAMERA_TOOLS`, `AWAY_MESSAGE`; `agent/service.py` `_quote_turn` |
| A9 | Kommt der Not-Aus nicht an (PC aus, Netz weg, Token falsch), sagt der Sprachclient nichts. `jarvis stop` am Mac trifft nur den Mac | `core_client.py` `stop` (Fehler unterdrückt), `cli/main.py` `_post_stop` |
| A10 | Der PC läuft laut Zeitplan nur 14:00 bis 22:30; außerhalb hat der Mac keine Antworten | `scripts/jarvis-start-pc.ps1` (`$StartUhr`, `$StoppUhr`) |
| A11 | Antwortsprache richtet sich nach `voice.language` des Cores, nicht des Clients | `agent/service.py` (`voice_language=`) |
| A12 | Es gibt ein einziges `api_token` für alle Geräte, nicht je Gerät widerrufbar; der Sprachclient nimmt immer diesen Eintrag, der am Mac heute dem Mac-Core gehört. Mit `phone_token = false` braucht kein Gerät im Tailnet ein Token; `/health` und die Web-Dateien sind immer offen (Kriterium 17) | `jarvis_voice/cli_parts.py` `core_client`, `api/app.py` `authorized`, ADR-011 |
| A13 | Schließt der Client den Chat-Strom (Mac getrennt, "Stopp"), bricht der Core die laufende Anfrage ab. Nur Hintergrundläufer (Bau-Aufträge, Nachtschicht) laufen weiter. Widerspricht Kriterien 2 und 3 | `agent/service.py` `stream` (`finally`: `task.cancel()`) |
| A14 | `/v1/chat` und `/v1/ask` haben keine Anfrage-Nummer; wird dieselbe Nachricht noch einmal geschickt, läuft sie noch einmal. Der Client wiederholt heute nicht von selbst (Kriterium 6) | `api/app.py` `ChatRequest`, `AskRequest` |
| A15 | Nach dem Wiederverbinden kommen Status (`snapshot`) und offene Rückfragen, verpasste Erinnerungen nicht; hört das PC-HUD zu, gelten sie als zugestellt (Kriterium 4) | `api/app.py` `events_stream`, `agent/reminders.py` `_deliver`, `recent` |
| A16 | "getrennt, Reisemodus" wird nirgends gezeigt: Die Stimme meldet den Ausfall erst auf eine Anfrage, der Spiegel setzt bei Abbruch "WARTET" (Kriterium 7) | `jarvis_voice/session.py` `core_down`, `agent/spiegel.py` `reset` |
| A17 | Gesprächsverlauf und offene Rückfragen leben nur im Arbeitsspeicher; ein PC-Neustart verwirft sie (Kriterium 5) | ADR-009, `agent/confirmation.py` |
| A18 | Reisemodus: Die Speicher nummerieren je Rechner fortlaufend und haben keine Änderungszeit für einen Abgleich; Vergessen löscht hart, ohne Merker. Gleiche Nummern würden kollidieren, "gelöscht gegen geändert" ist nicht erkennbar (Kriterium 13) | `mcp_servers/memory/store.py` (`AUTOINCREMENT`, `DELETE FROM memories`), `notes/store.py` |
| A19 | Kamera: Aufnehmen geht nur am Mac, und die Bildauswertung nimmt nur ein Modell auf demselben Rechner; einen Weg, ein Bild an den Core zu schicken, gibt es nicht (Kriterium 15) | `mcp_servers/camera/server.py` (`vision.LOOPBACK`, `darwin`), `api/app.py` |

Bei PC aus (heute): Der Client startet trotzdem, sagt je Anfrage "Der Kern ist nicht erreichbar."
und verbindet den Erinnerungsstrom selbst neu. Fällige Erinnerungen und Timer kommen in der Zeit
nicht. Einen Reisemodus gibt es nicht; der heutige Mac-Core mit eigenem Modell ist seine Grundlage.

Kein Ersatzweg: Den Core-Port nie per `tailscale serve`, SSH-Tunnel oder Portweiterleitung auf das
localhost des PCs legen. Fremde Geräte gälten dann als "am Gerät" (Bildschirm an, Kamera, freie
Befehle, ohne Token).

## Umstellungsplan zu S1 bis S8

Ergänzt die Tabelle "Umsetzungsschritte" um Teilschritte, Abnahme und Rückweg. Nummern und
Freigaben dort gelten; nichts davon ist umgesetzt oder freigegeben. Kriterien schließen erst am
Gerät ab (BLOCKED). Vor S4 und S5: an Mac und PC `jarvis backup jetzt` und `jarvis backup pruefen`.

| Schritt | Teilschritte (aus den Befunden) | K | Abnahme des Schritts | Rückweg | Masters Ja |
|---|---|---|---|---|---|
| S1 | Entwurf für Token je Gerät, Aktionsliste, Kameraweg und Tonweg zum PC; Weg der Anzeige (A oder B, unten); Verhalten bei Verbindungsabbruch | 9, 17 | Entwurf mit Risiken liegt vor | nur Dokument | nein |
| S2 | Token je Gerät, widerrufbar; Eintrag für den Sprachclient getrennt von `api_token` (A12) | 17 | Tests: ohne, falsch, widerrufen -> 401; Token nie im Log; aus = wie bisher | Schalter aus | ja, zum Einschalten |
| S3 | Rückfragen dauerhaft speichern, veraltet = nie Ja; Anfrage-Nummer gegen Doppelausführung (A14, A17) | 6, 16 | Tests: Neustart behält die offene Frage; gleiche Nummer -> ein Lauf | Commit zurück | nein, solange nur strenger |
| S4 | a) angenommene Aufgabe läuft bei Abbruch weiter, "Stopp" bricht ausdrücklich ab (A13); b) Not-Aus ohne Bestätigung ansagen, "getrennt" zeigen, "am Mac" am PC absagen, verpasste Meldungen nachholen (A6, A9, A15, A16); c) PC allein: Autostart, Neustart, Laufzeit (A10); d) PC `host = 127.0.0.1` plus `phone_host` mit Token, kein `pcnode` am PC (A5); e) Ton vom Mac zum PC samt Sprecherprüfung; f) Probe mit zweiter Konfiguration (`JARVIS_CONFIG`); g) Anzeige | 1 bis 5, 7, 10 | Tests und Simulation mit echten Prozessen (Client töten, Ergebnis liegt vor); vom Mac ohne Token 401; PC-HUD läuft weiter | `phone_host` entfernen; Mac normal starten | ja |
| S5 | Inventar, Übertragung nach den Migrationsregeln (unten) | 8 | Zählungen und Prüfsummen belegt, Stichprobe durch Master | PC aus Backup; Mac unverändert | ja |
| S6 | Reisemodus auf dem vorhandenen Mac-Core: feste Funktionsliste, PC-Werkzeuge "nicht verfügbar"; vorher stabile IDs, Änderungszeit und Lösch-Merker in den Speichern (A18) | 11 bis 13 | Tests: beide Seiten ändern und löschen -> nichts verloren, nichts doppelt, Konflikt sichtbar | Schalter aus; Sicherung | ja |
| S7 | Feste Aktionsliste PC -> Mac, eigenes ADR (A7) | 14 | Tests: nicht gelistet -> abgelehnt; jede Aktion im Audit ohne Inhalte | Schalter aus | ja |
| S8 | Bild verschlüsselt zum PC, Anzeige am Mac, nichts speichern (A8, A19) | 15 | Tests: ohne Freigabe kein Bild; nach der Auswertung keine Datei | Schalter aus | ja |

Reihenfolge, die beim Bauen zu beachten ist:
- S4a gehört zu den Kriterien 2 und 3 und berührt S3. Eine Aufgabe ohne Zuhörer weiterlaufen zu
  lassen ist nicht "nur strenger" und braucht Masters Ja.
- S4 kommt vor S5: Bis zur Migration kennt der PC Notizen und Gedächtnis des Mac nicht. S4 deshalb
  nur als rücknehmbare Probe; dauerhaft umschalten (Mac-Starter ohne eigenen Alltags-Core, iPhone,
  Routinen, Heartbeat, Meldungen auf den PC) erst nach S5 (A1, A2).
- Der Mac-Core, sein Modell und seine Daten werden nicht entfernt: S6 baut darauf auf.

Anzeige am Mac (S4g):
- **Weg A, ohne neuen Code:** reiner Anzeige-Core am Mac (ohne Werkzeug-Server) mit
  `[spiegel] aktiv = true`, `mac_spiegel` zeigt auf den PC (Feld `token` von Hand). Grenzen: keine
  Rückfrage-Knöpfe, kein "getrennt" (A16), der Not-Aus-Knopf im Mac-HUD trifft nur den
  Anzeige-Core. Bestätigt wird an der Web-Oberfläche des PCs. Nur als Übergang.
- **Weg B:** Das Tauri-HUD darf genau eine Tailnet-Adresse ansprechen und sendet ein Token aus dem
  Schlüsselbund. Ändert ADR-024, ist der saubere Endzustand (Vorschlag).

Migrationsregeln für S5:
1. Erst Inventar aller Daten und Abhängigkeiten; jedes Element bekommt ein Ziel: PC, Funktion des
   Clients oder begründet nicht übernommen. Zum Inventar gehören auch, was nicht im Backup ist
   (`~/.jarvis/faehigkeiten`, `claude-auftraege`, `forge.json`, `nutzung.json`), die
   Schlüsselbund-Einträge, `jarvis.toml` und das Sprecherprofil (bleibt am Mac, Funktion des Clients).
2. Mac-JARVIS beenden, `jarvis backup jetzt`, Zip privat übertragen, Prüfsummen vergleichen.
3. Am PC **nicht** `jarvis backup wiederherstellen --ueberschreiben`: Das ersetzt PC-Daten und
   `jarvis.toml`. In einen eigenen Ordner entpacken. Was am PC fehlt, wird kopiert; was beide
   haben, führt ein noch zu bauender Import zusammen (Probelauf, nur anfügen, Zählungen vorher und
   nachher, Tests zuerst).
4. Audit-Protokolle nie mischen (Hash-Kette); das Mac-Audit bleibt als Archiv.
5. Geheimnisse tippt Master am PC neu; sie stehen in keinem Backup und keinem Protokoll.
6. Die Quelldaten am Mac bleiben unverändert, bis die Übertragung nachweislich gelungen ist. Nichts
   wird gelöscht oder überschrieben, bevor die Prüfung bestanden und der Rückweg beschrieben ist;
   danach braucht jedes Löschen Masters Freigabe.

## Entscheidung zum Umfang von Version 1.0 (Master, 27.12.2026)
Version 1.0 (Abnahme 06.01.2027) enthält den Umbau auf die PC-Zentrale.
- Gebaut wird auf einem eigenen Zweig (`claude/v1-zentrale`). `claude/v1-kandidat` bleibt der
  lauffähige Rückweg, bis der Umbau am Gerät geprüft ist.
- Die Entscheidung legt den Umfang fest. Sie ist keine Freigabe für die einzelnen Änderungen an
  Sicherheitsgrenzen (S2 Einschalten, S4 bis S8).
- Risiko: PC-Gerätetests sind zurzeit ausgesetzt. Was bis zur Abnahme nicht am Gerät geprüft ist, wird
  als PARTIAL ausgewiesen.
