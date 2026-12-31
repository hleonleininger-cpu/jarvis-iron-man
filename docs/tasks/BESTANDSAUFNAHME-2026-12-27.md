# Bestandsaufnahme 27.12.2026: Code gegen Dokumentation

Grundlage: `claude/v1-kandidat` (b374f44). Module P1, P3, P5: `claude/p-module` (676d94e).

## Maßstab

| Status | Bedeutung hier |
|---|---|
| COMPLETE | gebaut und nachweislich geprüft; bei Gerätefunktionen am Gerät mit dem jetzigen Stand |
| PARTIAL | gebaut, aber nur automatisch oder mit Attrappen geprüft, nur an einem älteren Stand am Gerät, oder nur ein Teil |
| PLANNED | beschrieben oder eingeplant, kein Code |
| NOT STARTED | weder Code noch ausgearbeiteter Plan |
| BLOCKED | wartet auf Master, Zugang oder Gerät |

**Verbindliche Regel (Master, 27.12., über die Zentrale weitergegeben; ersetzt ADR-032):** Der PC ist
Zentrale und Gehirn (zentrale Prozesse, Agenten, KI, Aufgaben, Gedächtnis, Ausführung). Der Mac ist
nur Sprach- und Anzeige-Client und darf keine nötige Abhängigkeit des PC sein. Die Entscheidung
steht noch in keiner ADR. Die Machbarkeit im Detail wird getrennt geprüft.

Gerätetests sind ausgesetzt (`CLAUDE.md`, Testregel), PC-Gerätetests BLOCKED.

## 0. Abweichungen von der neuen Regel

| Punkt | Heute | Status | Beleg |
|---|---|---|---|
| Gedächtnis, Aufgaben, Audit am PC führend | ADR-032: Mac führt; zwei Cores mit getrennten Daten, kein Abgleich | NOT STARTED | `docs/adr/ADR-032-*.md`, `docs/architecture/MEMORY-ARCHITECTURE.md` |
| Zugänge (Kalender, Notion, Disziplin u. a.) am PC | laut ADR-032 im Schlüsselbund des Macs | NOT STARTED (Umzug), BLOCKED (Master gibt Zugänge ein) | ADR-032 |
| Mac-Sprachclient spricht direkt mit dem PC-Core | Adresse einstellbar (`voice.core_url`, nur privat oder Tailnet), Token wird mitgeschickt; nie so betrieben | PARTIAL | `config/settings.py`, `jarvis_voice/cli_parts.py` |
| Rechte des Mac am PC-Core | jede nicht lokale Anfrage gilt als "fern": kein Bildschirm, keine Kamera, keine freien Befehle; manche Rückfragen nur am PC | NOT STARTED (eigene Geräterolle); ändert eine Sicherheitsgrenze, braucht Masters Ja | `api/app.py`, `mcp_hub/hub.py` (`_away_forbids`), `test_nur_am_geraet.py` |
| Mac-HUD zeigt den PC-Core | HUD nimmt nur localhost und kann kein Token senden | NOT STARTED; Sicherheitsgrenze (ADR-024) | `hud/src-tauri/src/core.rs` |
| Kamera und Mac-Werkzeuge vom PC aus | laufen als Werkzeug-Server im Mac-Core; der PC hat keinen Weg zum Mac | NOT STARTED | `mcp_servers/camera`, `mcp_servers/pc/mac.py`, ADR-041 |
| Spiegel und `pcnode` | Richtung Mac zu PC (Spiegel und Aufträge); im Zielbild überflüssig oder umzudrehen | PARTIAL, Umbau nötig | `agent/spiegel.py`, `mcp_servers/pcnode` |
| PC ohne Mac lauffähig | eigener Core, eigenes Ollama, eigene Werkzeuge; Sprache am PC nur mit Schalter | PARTIAL (am Gerät nicht ohne Mac abgenommen) | `scripts/jarvis-start-pc.ps1` |
| Mac ohne PC | als reiner Client wäre er stumm; der PC läuft nicht dauerhaft | offene Folge der Regel, mit Master klären | `MASTER-ARCHITECTURE.md` |

## A. Zentrale Steuerung, HUD, API

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Core-API (Chat, Ask, Bestätigen, Not-Aus, Ereignisse) | COMPLETE | `api/app.py`, `test_chat_api.py`, `test_web_and_token.py` |
| "/neu" über `/v1/ask` | PARTIAL (Fehler 3) | nur `/v1/chat` behandelt es |
| Zustandsereignisse ohne Inhalte | COMPLETE | `status.py`, `test_status.py` |
| HUD: Zustände, Aktivität, Rückfrage, Not-Aus, Verbindungsabriss, Fehlerzustand | PARTIAL | `hud/src/state.ts`, `api/transport.ts`, 124 HUD-Tests; Kandidat am PC nie gesehen |
| Mission Control (Panels für Agenten, Aufgaben, Codeänderungen, Tests) | NOT STARTED | Kacheln nur System, Termine, offene Aufgaben, Fokus; `hud/src/components` |
| Kachel "Fokus" | PARTIAL (Stub) | zeigt immer "Noch kein aktives Projekt festgelegt" (`agent/tiles.py`) |
| Aufgaben: Notizen und Board je Agent | PARTIAL | `mcp_servers/notes`, `test_notes_server.py`; am Gerät nicht gesehen |
| Persistente Arbeitsaufgaben (P3) | PARTIAL, nicht in 1.0 | nur auf `p-module`, `test_projekte_aufgaben.py`; nichts arbeitet sie von selbst ab |
| Fehlerzustände bei Ausfällen (Modell, Werkzeug, Zeitüberschreitung) | PARTIAL | `test_ausfaelle.py`, `test_hub_lifecycle.py`; Integrationsplan führt Verbindungsabbrüche als offen |

## B. PC

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Ollama, Modell-Rückfall | PARTIAL | `test_model_fallback.py`, `test_ollama_check.py`; an älteren Ständen am PC gemessen (`STAND.md`) |
| Start von Ollama, Core, HUD | PARTIAL | `scripts/jarvis-start-pc.ps1`; älterer Stand am PC: Prozesse liefen (J-003), HUD nicht angesehen |
| Programme öffnen und schließen | PARTIAL | `mcp_servers/pc`, `test_pc_server.py`; Öffnen an älterem Stand am PC belegt, Schließen nach "Ja" nicht |
| Fenster anordnen, Lautstärke, Sperren | PARTIAL | wie oben; Lautstärke an älterem Stand belegt |
| Pilot (klicken, tippen) | PARTIAL | `mcp_servers/input`, `test_input_pilot.py`; am PC nur Teile an älteren Ständen |
| Bildschirm lesen | PARTIAL | `mcp_servers/screen`, `test_screen_server.py` |
| Neustart nach Absturz (J-023) | BLOCKED | `cli/wache.py`, `test_wache.py`, CI Windows; am PC nicht eingerichtet |
| Neustartverhalten des PC (Gedächtnis, Aufgaben, Dienste) | PARTIAL | J-002 in `WARTESCHLANGE.json` offen |
| Protokoll (Audit mit Hashkette, ohne Inhalte) | PARTIAL | `audit/log.py`, `test_audit.py`; am PC an älterem Stand geprüft (`SICHERHEITSPRUEFUNG.md`) |
| T24 | BLOCKED | |

## C. Mac

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Sprache (Weckwort, Gespräch) | PARTIAL | an älteren Ständen am Mac bestätigt (`MAC-TESTBERICHT.md`, `STAND.md`); Kandidat nicht |
| HUD am Mac | PARTIAL | wie oben; nur gegen den Mac-Core |
| Ansicht "nur Gehirn" (B2) | PARTIAL, nicht in 1.0 | `claude/b2-mac-ansicht`, nie am Mac gesehen |
| PC-Verbindung (`pcnode`) | PARTIAL | `test_pcnode_server.py`; Öffnen am PC an älterem Stand geprüft |
| Wiederverbindung | PARTIAL | `test_spiegel.py`, `hud/test/transport.test.ts`; am Gerät nicht geprüft (J-005) |
| Neustart abgestürzter Teile | PARTIAL | `scripts/jarvis-start.command`, `test_mac_start.py` (Attrappen) |
| Netzgrenze (N1, N2) | COMPLETE am Mac | Stand a6c96e5 (`ARCHITECT-BOARD.md`, A1/A2); N3 nicht gemeldet |
| T23 Rest | BLOCKED | |

## D. Sprache

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Gesprächslogik (Unterbrechen, Folgefragen, Schlaf, Flüstern, Diktat) | PARTIAL | `jarvis_voice/session.py`, `test_voice_session.py` |
| Erkennung und Ausgabe lokal | PARTIAL | `test_voice_engines.py`; in diesem Lauf ohne Sprachmodelle teils übersprungen |
| Stimmerkennung | PARTIAL | `speaker.py`, `test_voice_speaker.py`; nicht angelernt |
| "Hey Ultron", weitere Sprachen, tiefe Stimme | PARTIAL | Hindi und Portugiesisch ungehört |
| Antwortzeit | PARTIAL, Ziel verfehlt | Messungen an älteren Ständen über dem Ziel (`MAC-TESTBERICHT.md`, `STAND.md`) |

## E. Agentensystem und Autonomie

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Rollen heute: Jarvis, Astra, Neon, Qwen | PARTIAL | `agent/rollen.py`, `test_team_rollen.py`; nie mit echtem Modell |
| Sub-Agenten, Planer | PARTIAL | `agent/subagents.py`, `agent/planner.py`; nur auf Zuruf |
| ATHENA (Recherche) | PARTIAL, nicht in 1.0 | nur `p-module`: `web/athena.py`, `test_athena.py`; ein Werkzeug, keine Rolle; aus; nie mit echtem Netz und Modell |
| FORGE (Entwicklung) | PARTIAL, keine Rolle | `mcp_servers/forge`, `test_forge_claude.py`; immer mit Rückfrage |
| GUARDIAN (Sicherheit) | PARTIAL, als Code vorhanden, kein Agent (so gewollt) | `policy/engine.py`, `mcp_hub/hub.py` |
| CIPHER (Testen) | NOT STARTED als Rolle; Bausteine da | `jarvis_core/evals`, CI; P5-Vergleich nur auf `p-module` |
| ORACLE (Planung, Gedächtnis) | NOT STARTED als Rolle; Bausteine da | Planer, `memory`, `notes`, `projekte` |
| NEXUS (Geräte) | NOT STARTED als Rolle; Bausteine da | `pcnode`, Spiegel |
| Pipeline Recherche bis Entwicklungsaufgabe (P2), Koordination (P4) | NOT STARTED | `ARCHITECT-BOARD.md` |
| Autonomie: Routinen, Heartbeat, Nachtschicht | PARTIAL | `test_routinen.py`, `test_heartbeat.py`, `test_nachtschicht.py`; nur lesen und lokal schreiben, kein selbstständiges Bauen |
| Verbesserungsvorschläge im Briefing (B3) | NOT STARTED | |

## F. Sicherheit

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Policy (FINANCIAL und Unbekanntes gesperrt), Rückfragen | COMPLETE | `test_policy.py`, `test_confirm_flow.py`, `test_mcp_gate.py` |
| Nur localhost und Tailnet, Token | COMPLETE (Code), am Gerät nur N1/N2 Mac | `test_config.py`, `test_web_and_token.py` |
| iPhone-Sperre, Rückfragen am iPhone (E5) | PARTIAL | `test_nur_am_geraet.py`; am iPhone offen |
| Adressschutz Web (SSRF) | COMPLETE | `test_netguard.py` |
| Mail-Sperre, Mail nie in die Cloud | PARTIAL | `test_mail_lock.py`, `test_cloud_main.py`; ohne echtes Konto. Webmail am Bildschirm wird nicht erkannt |
| Secrets im Schlüsselbund | COMPLETE (Code) | `test_secrets.py` |
| Not-Aus | PARTIAL | `test_emergency_stop.py`; erreicht den PC vom Mac aus nicht von selbst (Fehler 4) |
| Gesamtreview Pilot, Guardian, Bestätigungen | PLANNED | `INTEGRATIONSPLAN-V1.md` |
| Cloud-Hauptmodell (ADR-035) | BLOCKED | kein Schlüssel, nie echt aufgerufen |

## Gedächtnis

| Punkt | Status | Beleg / Bemerkung |
|---|---|---|
| Merken, Suchen, Vergessen, Journal, Vault | PARTIAL | `test_memory_server.py`, `test_memory_vault.py`; Neustartprobe an älterem Stand |
| Backup und Wiederaufbau | PARTIAL | `test_backup.py`, `test_wiederaufbau.py` |
| Gemeinsames Gedächtnis (am PC) | NOT STARTED | siehe Abschnitt 0 |
| Herkunft gespeicherter Einträge | NOT STARTED | `MEMORY-ARCHITECTURE.md` |
| Verträglichkeit mit alten Datenbanken und `jarvis.toml` | PLANNED | `INTEGRATIONSPLAN-V1.md` |

## Teststatus

| Art | Ergebnis | Aussagekraft |
|---|---|---|
| Automatisch, diese Sitzung (Linux, Kandidat) | pytest 4005 bestanden, 58 übersprungen (Mac, Windows, Sprachmodelle, Live-Dienste), 0 rot; ruff, Format, pyright sauber; HUD Lint, Typen, 124 Tests grün; Rust hier nicht gebaut (GTK fehlt) | Logik |
| GitHub CI | Kandidat b374f44 und `p-module` (letzter Codestand) grün, Linux und Windows. macOS nicht in der CI | Logik, Windows-Pfade |
| Attrappen | Modell, Mail, Kalender, Notion, Spotify, Tailnet, Kamera, Maus und Tastatur, Claude Code | beweist nicht, dass es mit dem echten Dienst oder Gerät geht |
| `p-module` | laut `STAND-FUER-ARCHITEKT.md` (Zweig `m14-team`) 4016 bestanden, 54 übersprungen; hier nicht nachgestellt | Attrappen |
| Mac-Gerät, Kandidat | Core, HUD, Rust grün, N1 und N2 bestanden (a6c96e5); sonst nichts. J-020 und Satzrunde kamen danach | sehr wenig |
| PC-Gerät, Kandidat | nichts; BLOCKED (PC hat laut Doku 699bade) | keine |

**Haken in `CHECKLISTE.md`:** 129 `[x]`, 52 `[~]`, 14 offen. `[x]` heißt nicht COMPLETE nach obigem
Maßstab: viele dieser Zeilen nennen selbst "nur mit Attrappen" oder "nur am PC prüfbar"
(`ABNAHME-V1.0.md`: höchstens 111 belegt, und das an älteren Ständen).

## Beim Lesen gefundene Fehler

| Nr. | Fehler | Folge | Beleg |
|---|---|---|---|
| 1 | Die Bestätigung aus J-020 ruft das Abholwerkzeug erneut auf. `take_updates` (Server `web`) kennt `bestaetigt` nicht, leert seine Liste und die Antwort wird verworfen | Wächter-Meldung oder Briefing, das zwischen beiden Aufrufen eintrifft, geht verloren (kleines Zeitfenster) | `agent/reminders.py` (`_confirm`), `web/server.py`; mit dem echten Werkzeug nachgestellt |
| 2 | "Angesagt" wird gemeldet, sobald die Erinnerung in der Warteschlange der Zuhörer liegt, nicht nach dem Vorlesen. Auch ein nur per Abfrage bekanntes Handy gilt als Zuhörer | Scheitert das Vorlesen oder endet der Core danach, ist die Erinnerung trotzdem abgehakt | `agent/reminders.py` (`_poll_once`), `jarvis_voice/run.py` (`announce_reminders`); aus dem Code gelesen |
| 3 | "/neu" wirkt über `/v1/ask` nicht, der Text geht ans Modell | Die Mail-Sperre der Sitzung von `pcnode` und Kurzbefehlen lässt sich so nicht lösen | `api/app.py`; mit Testmodell nachgestellt |
| 4 | Not-Aus am Mac wird nicht an den PC weitergereicht; `pc_notaus` ist nur ein Werkzeug, das das Modell wählen muss | Ein laufender PC-Auftrag kann weiterlaufen | `agent/service.py` (`emergency_stop`); aus dem Code gelesen |
| 5 | Das öffentliche Repository enthält eine Projektkennung eines Datendienstes und Adressen eigener Apps | widerspricht `SECURITY-ARCHITECTURE.md` | `docs/STAND.md`, `core/jarvis.example.toml` u. a. (Werte hier nicht wiederholt) |
| 6 | Veraltet: `STAND.md` und `CHECKLISTE.md` nennen J-020 bzw. J-023/J-027 noch als nicht im Kandidaten oder Zweig; Board A1 nennt a6c96e5 | falsches Bild vom Stand | Kopf der Dateien |

Falle beim Umbau: `host` am PC auf die Tailnet-Adresse zu setzen (M16.1) sperrt das PC-HUD aus, weil
es nur localhost ohne Token kann. Richtig wäre `host` lokal lassen und `phone_host` nutzen.

## Restarbeiten bis 01.01. (ohne Geräte)

| Aufgabe | Prio | Wo | Abhängigkeit | Ergebnis |
|---|---|---|---|---|
| ADR "PC ist Zentrale" (ersetzt ADR-032), E1 nachführen | A | Cloud | Masters Entscheidung liegt vor | eine gültige Grundlage, kein Widerspruch in `docs/` |
| Rechte des Mac-Clients festlegen (Token, Geräterolle, was gilt "fern") | A | Cloud, Master | neue ADR | schriftliche Entscheidung mit Masters Ja |
| Fehler 1 bis 4 beheben | A | Cloud | Fehler 4 passt sich an den Umbau an | je ein Test, erst rot, dann grün |
| Sprachclient gegen entfernten Core automatisch prüfen (Erinnerung, Rückfrage, Not-Aus, Abriss, Neuverbinden) | A | Cloud | Rollenentscheidung | Test mit zwei Prozessen grün |
| Sicherheitsreview Pilot, Guardian, Bestätigungen | A | Cloud | keine | Funde behoben oder begründet offen |
| Alte `jarvis.toml` und Datenbanken gegen den Kandidaten | A | Cloud | keine | Test mit alten Schemata |
| Fehler 5 und 6 bereinigen | B | Cloud | Masters Ja, falls die Historie betroffen sein soll | keine privaten Kennungen im Stand |
| Umzugsplan Daten und Zugänge Mac zu PC | B | Cloud | ADR | Schritte mit Sicherung und Rückweg, ohne zweites Datensystem |

## Restarbeiten bis 06.01.

| Aufgabe | Prio | Wo | Abhängigkeit | Ergebnis |
|---|---|---|---|---|
| HUD: entfernten Core und Token unterstützen | A | Cloud | Rollenentscheidung | Mac-HUD zeigt den PC-Zustand, Tests grün |
| PC-Core im Tailnet, Zugänge und Daten auf den PC | A | PC, Master | Gerät frei, Umzugsplan | PC beantwortet alles selbst |
| Mac als Client einrichten, ohne eigenen Core | A | Mac | PC-Core erreichbar | Sprache und Anzeige über den PC |
| T24 am PC (einschließlich Betrieb ohne Mac) | A | PC | BLOCKED bis Master testet | Ergebnis je Schritt |
| T23 am Mac gegen den PC-Core | A | Mac, PC | T24-Grundlagen | Ergebnis je Schritt |
| Neustart nach Absturz einrichten (J-023) | B | PC | Masters Ja | Prozess kommt wieder |
| Stand taggen, Rückweg proben (B4) | B | Cloud, PC | T23, T24 | Rückrollen einmal durchgeführt |
| Ansicht "nur Gehirn" am Mac (B2) | C | Cloud, Mac | HUD gegen PC-Core | am Mac gesehen |

Der Umbau auf die neue Regel ist im Kandidaten nicht enthalten. Schaffen Umbau und Gerätetests den
06.01. nicht, sollte 1.0 den heutigen Aufbau offen als PARTIAL ausweisen oder der Termin verschoben
werden; das entscheidet Master.

## Spätere Version

P1 ATHENA, P2 Pipeline, P3 Aufgabenabarbeitung, P4 Rollen, P5 Messung, Mission-Control-Panels (C2),
Spezialisten als Rollen (C1), Herkunft im Gedächtnis, Cloud-Modell im Dauerbetrieb, Handy-App, Smart
Home, Schach-Coach, Alexa, weitere Quellen mit Konten, Bug-Bounty-Werkzeuge.
