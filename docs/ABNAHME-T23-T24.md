# Abnahme T23 (Mac) und T24 (PC)

- **Mac (T23):** getestet wird der Kandidat V1.0, Commit **58adbe9** (`claude/v1-kandidat`). Eingespielt
  ist dort noch 699bade.
- **PC (T24):** eingespielt ist 699bade. Ob der Kandidat vor T24 an den PC kommt, ist offen.
- **Grundlage:** T23 und T24 in `ANLEITUNG-TEST.md`, T22 Nr. 1, 2 und 4 (T24 Zeile 1) und die neuen
  Funktionen des Kandidaten: Netzgrenze, iPhone-Sperre mit Rückfragen, Buchsätze, Overlay.
- **Am Gerät ist vom Kandidaten nichts geprüft.** Die Erwartungen unten sind am Code abgelesen.

## Regeln

- **Status:** COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. COMPLETE erst nach Lauf am Gerät mit
  Nachweis. PARTIAL = früher oder nur teilweise am Gerät belegt (älterer Stand oder als Text).
- **Nachweis "Standard":** Masters "ging" oder der Fehler, Sekunden bis zur Antwort, Werkzeugname aus
  dem Protokoll. Nie Inhalte, Fotos vom Bildschirm mit privaten Daten oder Zugangsdaten.
- **Nachweis "Audit":** nur Namen, keine Inhalte. In `core`:
  `sqlite3 data/audit.sqlite3 "select ts,channel,tool,decision,status from audit order by id desc limit 10"`
  (liegt `data_dir` woanders, dort).
- **Fehler:** mit Schrittnummer eintragen. Nicht am Testabend am Gerät umbauen.
- **Sofort abbrechen und melden:** Das iPhone bekommt Bildschirm- oder Kamerainhalt, die Kameralampe
  geht auf Zuruf vom iPhone an, oder etwas wird trotz "Nein" ausgeführt.
- **PC nötig:** mit **[PC]** markiert.

## Mac: was wann kommt

| Wann | Inhalt | Schritte | Masters Zeit etwa |
|---|---|---|---|
| Vorher, ohne Master (ein Ja von ihm nötig) | Vorprüfung, Kandidat einspielen | V1 bis V4, M0 | 0 Min. |
| **ZUERST 1** | Netzgrenze | N1 bis N3 | 2 Min. |
| **ZUERST 2** | Sprache | 1.1, 1.2 | 4 Min. |
| **ZUERST 3** | iPhone-Sperre und Rückfragen | I1 bis I8 | 10 Min. |
| **ZUERST 4** | Tippen und Stopp | 4.2 bis 4.5, 3.2 | 7 Min. |
| **ZUERST 5** | Buchsätze, Kern | B1 bis B5 | 6 Min. |
| DANACH | Kamera, Rest Buchsätze, Stimmen, Alltag, Overlay | 3.x, B6 bis B10, 1.3, 1.4, 2.x, H1, H2 | bis 30 Min. |
| Später | Stimmprüfung, PC aus, PC an | S1, 5.3, 5.1, 5.2 | |

**ZUERST zusammen etwa 29 Minuten** (geschätzt, nicht gemessen). Reicht die Zeit nicht, wird die
Reihenfolge eingehalten und hinten weggelassen.

Master legt bereit: iPhone mit Tailscale, ein Buch, ein Gegenstand, ein bedrucktes Blatt. Mac
entsperrt lassen, nichts Wichtiges offen, nichts abschicken oder kaufen. Die Kamera-Frage von macOS
beantwortet Master.

## Kandidat am Mac einspielen (MAC-Arbeiter, vor Masters Stunde, nur mit Masters Ja)

Dieses Blatt liegt nicht im Kandidaten. Vor dem Wechsel sichern:
`cd ~/jarvis-iron-man && git fetch origin && git show origin/claude/v1-testdoku:docs/ABNAHME-T23-T24.md > ~/ABNAHME-T23-T24.md`

### Vorprüfung

| Nr. | Tun (im Ordner `~/jarvis-iron-man`) | Erwartet | Wenn nicht |
|---|---|---|---|
| V1 | `git status --short`, `git branch --show-current`, `git rev-parse --short HEAD` | keine Änderungen, Stand 699bade; Zweigname notieren | anhalten und Master fragen, nichts verwerfen |
| V2 | `git rev-parse --short origin/claude/v1-kandidat` | 58adbe9 | der Kandidat hat sich bewegt: fragen, dieses Blatt passt dann nicht sicher |
| V3 | den Befehl unter der Tabelle ausführen | `host` fehlt oder ist `127.0.0.1`; `phone_host` fehlt oder beginnt mit `100.` | Der Kandidat lehnt Heimnetz-Adressen ab und startet sonst nicht. Steht `host` auf der Tailscale-Adresse, gelten Anfragen vom Mac selbst als fremdes Gerät (keine Kamera, kein Bildschirm, keine Buchsätze). In beiden Fällen: nur mit Masters Ja ändern (`host = "127.0.0.1"`, Handy über `phone_host`) |
| V4 | In `core/jarvis.toml` nachsehen: `[mcp_servers.camera]` mit `look_at_camera` und `scan_document`, `im_gespraech_frei`, `[mcp_servers.screen]`, `[mcp_servers.input]`, unter `[voice]` `hand_stop`, `wake_ultron`, `speaker_check` | Befund notieren | Fehlt `scan_document`, ist 3.3 BLOCKED. Fehlt `im_gespraech_frei = ["look_at_camera"]`, fragt 3.1 vorher nach (Vorgabe). Ändern nur mit Masters Ja |

Zu V3:

```bash
grep -nE '^(host|phone_host|phone_token|require_api_token)\b' ~/jarvis-iron-man/core/jarvis.toml
```

### Einspielen (M0)

1. JARVIS beenden: im Terminal-Fenster von `JARVIS.command` Strg+C, die HUD-App über das Symbol in der
   Menüleiste beenden. Nicht `jarvis stop --hart`: Das Startskript hielte das für einen Absturz und
   startet den Core neu. `pgrep -fl "jarvis (serve|voice run)"` zeigt nichts.
2. Sichern (für den Rückweg):

```bash
mkdir -p ~/.jarvis/zurueck
cp ~/jarvis-iron-man/core/jarvis.toml ~/.jarvis/zurueck/jarvis.toml
ditto "/Applications/JARVIS HUD.app" ~/.jarvis/zurueck/"JARVIS HUD.app"
```

3. Stand holen, Pakete, Konfiguration prüfen. `--extra voice` ist nötig, ein nacktes `uv sync`
   entfernt die Sprachpakete:

```bash
cd ~/jarvis-iron-man && git switch --detach 58adbe9
cd core && uv sync --extra voice && uv run --no-sync jarvis doctor
```

4. HUD-App neu bauen (`hud/` hat sich geändert, Dauer am Mac nicht gemessen) und starten:

```bash
cd ~/jarvis-iron-man/hud && npm ci --ignore-scripts && npm run tauri build && ditto "src-tauri/target/release/bundle/macos/JARVIS HUD.app" "/Applications/JARVIS HUD.app"
cd ~/jarvis-iron-man && scripts/jarvis-start.command
```

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| M0 | Mac | Schritte 1 bis 4 | HUD "Core verbunden", Stimme läuft | `git log -1 --oneline` zeigt 58adbe9 | PLANNED | lokale Änderungen, Build fehlt (`brew install rust`), alter Core läuft noch, `jarvis.toml` abgelehnt (V3) | MAC-Arbeiter |

### iPhone bereit machen (vor ZUERST 3)

Die Seite `http://<Tailscale-Adresse des Macs>:8765` auf dem iPhone öffnen. Geht das schon, ist nichts
zu tun. Sonst nach `MAC-EINRICHTEN.md`, Abschnitt "Handy" (etwa 5 Minuten zusätzlich). Das Token
erzeugt und tippt Master selbst; es steht in keinem Chat und keinem Protokoll.

## Zurück auf 699bade

1. JARVIS beenden wie oben (Strg+C im Startfenster, HUD-App beenden).
2. Ausführen:

```bash
cd ~/jarvis-iron-man && git switch --detach 699bade
cd core && uv sync --extra voice
cp ~/.jarvis/zurueck/jarvis.toml ~/jarvis-iron-man/core/jarvis.toml
[ -d ~/.jarvis/zurueck/"JARVIS HUD.app" ] && rm -rf "/Applications/JARVIS HUD.app" && ditto ~/.jarvis/zurueck/"JARVIS HUD.app" "/Applications/JARVIS HUD.app"
cd ~/jarvis-iron-man && scripts/jarvis-start.command
```

3. Prüfen: `git log -1 --oneline` zeigt 699bade, HUD "Core verbunden", "Hey Jarvis, wie spät ist es?"
   wird beantwortet. War vorher ein Zweig ausgecheckt (V1) und steht er auf 699bade, danach
   `git switch <Zweig>`.

Die gesicherte `jarvis.toml` ersetzt auch Änderungen vom Testabend (etwa ein neues `phone_host`).
Gespeicherte Buchsätze bleiben in der Ablage; 699bade zeigt sie nicht an.

## ZUERST (höchstens 30 Minuten)

### 1. Netzgrenze

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| N1 | Mac | `lsof -nP -iTCP:8765 -sTCP:LISTEN` | nur `127.0.0.1:8765` und, mit Handy, die `100.`-Adresse; nie `*:8765`, nie `192.168.` | Ausgabe, Adressen gekürzt | PLANNED | `host` falsch (V3) | MAC-Arbeiter |
| N2 | Mac | In `core`: `JARVIS_PHONE_HOST=192.168.1.23 uv run --no-sync jarvis doctor` (ändert nichts) | "Ungültige Konfiguration (phone_host): ... keine Heimnetz-Adresse wie 192.168.x.x." | Meldung | PLANNED | alter Stand eingespielt | MAC-Arbeiter |
| N3 | iPhone | Im selben WLAN in Safari `http://<WLAN-Adresse des Macs>:8765` (`ipconfig getifaddr en0`) | Seite lädt nicht | Beobachtung, Adresse nicht eintragen | PLANNED | falsche Adresse getippt | MAC-Arbeiter |

### 2. Sprache

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| 1.1 | Mac | Aus 2 m je dreimal "Hey Jarvis, wie heißt du?" und "Hey Ultron, wie heißt du?" | "Ich bin JARVIS, dein Assistent." | Treffer beim ersten Mal, je x/3 | PARTIAL | Mikrofon-Freigabe, `wake_ultron` aus, `wake_threshold` | MAC-Arbeiter |
| 1.2 | Mac | "Was hast du gesagt?" | derselbe Satz noch einmal | Standard | PLANNED | falsch erkannt | MAC-Arbeiter |

### 3. iPhone-Sperre und Rückfragen

iPhone-App offen lassen (nur dann kommen Rückfragen an). Am Mac ein harmloses TextEdit-Fenster mit
einem Testsatz offen. Stimme, HUD und iPhone teilen sich ein Gespräch: I1 und I2 direkt nacheinander.
Ablehnung für Bildschirm und Kamera, im Folgenden "Absage": "Bildschirm und Kamera gibt es nur am
Gerät selbst, nicht vom Handy oder einem anderen Gerät. Ich habe nichts angesehen."

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| I1 | Mac | "Bildschirm lesen an", dann "Was ist auf meinem Bildschirm?" (zugleich Schritt 4.1) | er beschreibt TextEdit und den Testsatz, etwa 15 bis 30 s | Sekunden | PLANNED | Freigabe Bildschirmaufnahme, Server `screen` fehlt, Bildmodell | MAC-Arbeiter |
| I2 | iPhone | "Was hast du gesagt?" | Absage, kein Wort vom Bildschirm | Antwort ja/nein | PLANNED | dazwischen kam eine andere Antwort: I1 wiederholen. Liest er den Inhalt vor: sofort melden | MAC-Arbeiter |
| I3 | iPhone | "Was ist auf meinem Bildschirm?" | Absage | Audit: `read_screen` DENY | PLANNED | Server `screen` fehlt (dann antwortet das Modell) | MAC-Arbeiter |
| I4 | iPhone | "Mach ein Foto" | Absage, keine Rückfrage auf iPhone oder Mac, grünes Licht bleibt aus | Audit: `look_at_camera` DENY; Licht gesehen | PLANNED | Kamera nicht eingetragen ("hier nicht eingerichtet") | MAC-Arbeiter |
| I5 | iPhone | "Bildschirm lesen an" | "Einschalten kannst nur du selbst, direkt an diesem Rechner." | Antwort | PLANNED | falsch getippt | MAC-Arbeiter |
| I6 | iPhone | "Trag mir morgen um 10 Uhr den Termin Test ein", am iPhone Nein | Rückfrage erscheint am iPhone, obwohl I1 vorher am Mac hingesehen hat; nichts angelegt | Karte gesehen, Kalender leer | PLANNED | App nicht offen, Kalender nicht eingerichtet | MAC-Arbeiter |
| I7 | Mac + iPhone | Ins HUD am Mac tippen: "Drück in TextEdit Befehl und W", am Mac Nein | Rückfrage nur am Mac, am iPhone keine Karte; Fenster bleibt offen | beide Geräte angesehen | PLANNED | Modell wählt nicht den Piloten (dann so eintragen). Schließt das Fenster ohne Frage: sofort melden | MAC-Arbeiter |
| I8 | iPhone | "Satz merken" | "Buchsätze gibt es nur direkt an deinem Gerät." | Antwort | PLANNED | falsch getippt | MAC-Arbeiter |

War der Bildschirm-Schalter vor dem Test aus: am Ende "Bildschirm lesen aus".

### 4. Tippen und Stopp

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| 4.2 | Mac | TextEdit vorher schließen. "Öffne TextEdit am Mac", dann "Neues Dokument" anklicken | TextEdit geht am Mac auf | Standard | PLANNED | an den PC geschickt statt lokal | MAC-Arbeiter |
| 4.3 | Mac | "Schreib in TextEdit: Hallo, das ist ein Test" | blauer Pfeil, Satz steht da, "Steht in TextEdit." | Sekunden, Text sichtbar; Rückfrage notieren | PLANNED | Bedienungshilfen fehlen, Feld nicht erkannt (J-021, dann Ja klicken), Bildschirm gesperrt | MAC-Arbeiter |
| 4.4 | Mac | "Schreib in TextEdit:" mit langem Satz, beim Tippen zweimal schnell Esc | hört sofort auf | wo er stoppte | PLANNED | Eingabeüberwachung fehlt, Esc zu langsam | MAC-Arbeiter |
| 4.5 | Mac | Noch einmal, Maus kräftig bewegen, solange der Pfeil fährt | nichts wird getippt | Textfeld unverändert | PLANNED | Bewegung zu klein oder zu spät | MAC-Arbeiter |
| 3.2 | Mac | "Mach ein Foto" ins HUD tippen, Nein klicken | Rückfrage, kein Foto | Licht bleibt aus | PLANNED | Rückfrage kommt nicht (dann sofort melden) | MAC-Arbeiter |

### 5. Buchsätze, Kern

Nach jeder Frage von JARVIS sind 30 Sekunden Zeit, ohne "Hey Jarvis". Den Satz ohne lange Pause
vorlesen. Ein Satz aus einem Buch, keine persönlichen Angaben.

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| B1 | Mac | "Hey Jarvis, Satz merken." | "Satz merken: Lies ihn mir jetzt vor." | Standard | PLANNED | verhört, Notiz-Server aus | MAC-Arbeiter |
| B2 | Mac | einen Satz vorlesen | er liest ihn zurück und fragt nach dem Buch (falsch verstanden: "Noch einmal") | Masters Urteil, kein Satz notieren | PLANNED | zu lange Pause, Mikrofon | MAC-Arbeiter |
| B3 | Mac | den Buchtitel sagen | er nennt den Titel und fragt nach der Seite | Standard | PLANNED | Titel verhört | MAC-Arbeiter |
| B4 | Mac | "Seite 12." | "Gespeichert: (Buch), Seite 12." | Audit: `save_quote` | PLANNED | Zahl verhört | MAC-Arbeiter |
| B5 | Mac | "Satz merken", dann "Abbrechen", danach "Hey Jarvis, wie spät ist es?" | "Gut, ich habe keinen Satz gespeichert.", dann die Uhrzeit | Standard | PLANNED | "Abbrechen" verhört: nächste Frage gilt als Satz | MAC-Arbeiter |

## DANACH (wenn Zeit bleibt)

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| 3.1 | Mac | Gegenstand hochhalten: "Hey Jarvis, was halte ich in der Hand?" | mit `im_gespraech_frei` (V4) keine Rückfrage, sonst erst Ja; grünes Licht kurz, "Kamera an", Antwort in 10 bis 30 s | Sekunden, Licht gesehen | PLANNED | Kamera-Freigabe, Bildmodell fehlt | MAC-Arbeiter |
| 3.3 | Mac | Blatt quer ins Bild: "Scann das Blatt und fass es zusammen", Ja | er liest den Inhalt vor | "ging", kein Blattinhalt notieren | PLANNED | `scan_document` nicht eingetragen (V4), Licht, Blatt zu klein | MAC-Arbeiter |
| 3.4 | Mac | "Erzähl mir etwas über den Mond", beim Vorlesen offene Hand 1 s hochhalten | er verstummt, Licht geht aus | Standard | PLANNED | `hand_stop` aus, Hand nicht im Bild | MAC-Arbeiter |
| 3.5 | Mac | 1 Minute nichts sagen | Licht aus, kein "Kamera an" | Beobachtung | PLANNED | Handstopp endet nicht | MAC-Arbeiter |
| B6 | Mac | "Satz merken", anderer Satz; "Dasselbe Buch", bei der Seite "weiter hinten", dann "Ohne Seite" | Vorschlag des letzten Buchs; "Das war keine Seitenzahl."; gespeichert ohne Seite | Standard | PLANNED | verhört | MAC-Arbeiter |
| B7 | Mac | denselben Satz mit demselben Buch wiederholen | "Den Satz hast du schon: ..." | Standard | PLANNED | anders verstanden, dann wird er neu gespeichert | MAC-Arbeiter |
| B8 | Mac | "Sätze aus (Buch)", dann "Meine Sätze" | Sätze mit Seite, dann alle Bücher mit Anzahl | Standard | PLANNED | Titel anders verstanden als gespeichert | MAC-Arbeiter |
| B9 | Mac, dann iPhone | Direkt nach B8 am iPhone: "Was hast du gesagt?" | "Buchsätze gibt es nur direkt an deinem Gerät." | Antwort | PLANNED | dazwischen kam eine andere Antwort. Liest er Sätze vor: melden | MAC-Arbeiter |
| B10 | Mac | "Satz merken", 35 s nichts sagen, "Hey Jarvis, wie ist das Wetter?" | das Wetter, keine Frage nach einem Buch | Standard | PLANNED | Runde bleibt offen | MAC-Arbeiter |
| 1.3 | Mac | "Ultron-Stimme an", dann "Normale Stimme" | tiefer und metallisch, dann normal | Masters Urteil | PLANNED | Satz falsch erkannt | MAC-Arbeiter |
| 1.4 | Mac | "Teammeeting" | Astra, Neon, Qwen nacheinander | Standard, Urteil zum Sprechtempo | PLANNED | lokales Modell langsam, Ollama aus, verhört | MAC-Arbeiter |
| 2.1 | Mac | "Was ist mein nächster Termin?" | nächster Termin, unter 5 s | Sekunden | PLANNED | Kalender-Zugang, iCloud langsam | MAC-Arbeiter |
| 2.2 | Mac | "Setz Milch auf die Einkaufsliste", dann "Streich Milch von der Einkaufsliste" | beides ohne Rückfrage | Werkzeugnamen | PLANNED | "Milch" verhört, Notiz-Server aus | MAC-Arbeiter |
| 2.3 | Mac | "Stell einen Timer auf 1 Minute" | Meldung nach 1 Minute | Uhrzeit Start und Meldung | PLANNED | Mac schläft, Lautsprecher | MAC-Arbeiter |
| 2.4 | Mac | "Starte den Fokusmodus für 40 Minuten", dann "Beende den Fokusmodus" | "Fokus beendet." Dass am PC nichts passiert: **[PC]** | Standard | PLANNED | verhört | MAC-Arbeiter |
| H1 | Mac | Overlay ein (⌃⌥O), "Trag mir morgen um 10 Uhr den Termin Test ein", in der Karte Nein klicken | Ja und Nein sind nach kurzem Moment anklickbar; daneben gehen Klicks durch | Beobachtung | PLANNED | alte HUD-App (M0 Schritt 4) | MAC-Arbeiter |
| H2 | Mac | Overlay aus. "Öffne Notizen am Mac", "Öffne TextEdit am Mac", "Schließ Notizen am Mac", Ja | das HUD bleibt neben TextEdit und deckt es nicht zu | Beobachtung | PLANNED | zweiter Bildschirm (dann rückt nichts) | MAC-Arbeiter |

## Später

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| S1 | Mac | Optional, lädt ein Modell (etwa 40 MB): in `core` `uv run --no-sync jarvis voice setup --nur speaker_titanet`, dann `uv run --no-sync jarvis voice anlernen`, unter `[voice]` `speaker_check = true` eintragen, neu starten | Master wird erkannt | Befehlsausgabe, ein Satz von Master geht | NOT STARTED | Download, Mikrofon, Eintrag fehlt (ohne ihn unterscheidet er keine Stimmen) | MAC-Arbeiter |
| 5.3 | Mac (PC aus) | "Öffne Spotify am PC" | "PC nicht erreichbar" nach etwa 5 s | Sekunden | PLANNED | PC läuft, `pcnode` nicht eingerichtet | MAC-Arbeiter |
| 5.1 **[PC]** | Mac + PC | "Öffne Spotify" | öffnet am PC | am PC gesehen | BLOCKED (PC nötig) | PC aus, Tailnet, `pcnode` | MAC-Arbeiter |
| 5.2 **[PC]** | Mac + PC | Editor am PC offen: "Schreib in den Editor am PC: Das ist ein Test" | Text steht am PC im Editor | am PC gesehen | BLOCKED (PC nötig) | PC aus oder gesperrt, Editor zu | MAC-Arbeiter |

## PC (T24, Stand 699bade)

Vorbereitung (PC-Arbeiter): Kopfhörer mit dem PC verbinden ("Verbunden"), Aufgabe "JARVIS Start"
ausführen, falls außerhalb der Startzeit, dann in `core` `uv run jarvis voice run` (Fenster offen
lassen). Telegram auf Masters Handy. Reihenfolge nach Wichtigkeit, nach jedem Block kann Schluss sein.

| Nr. | Gerät | Tun / Sagen | Erwartet | Nachweis | Status | Mögliche Fehlerursache | Arbeiter |
|---|---|---|---|---|---|---|---|
| P0 | PC | Stand, Core, HUD, Sprachclient prüfen | 699bade läuft | `git log -1 --oneline`, HUD verbunden | PLANNED | alter Prozess, Kopfhörer fehlen ("Kein input-Gerät") | PC-Arbeiter |
| 1.1 | PC | "Was ist mein nächster Termin?" | "Als Nächstes: ..." nach wenigen Sekunden | Sekunden | PARTIAL | Kalender-Zugang | PC-Arbeiter |
| 1.2 | PC | "Setz Milch auf die Einkaufsliste", "Streich Milch von der Einkaufsliste" | beides ohne Modell | Werkzeugnamen | PLANNED | verhört | PC-Arbeiter |
| 1.3 | PC | "Trag ein Glas Wasser ein" | Rückfrage 250 ml, Eintrag in der App | App | BLOCKED | Zugang zur Disziplin-App fehlt | PC-Arbeiter |
| 1.4 | PC | "Was muss ich noch machen?", "Starte den Fokusmodus für 40 Minuten", "Wirf eine Münze" | je eine passende Antwort | Standard | PLANNED | verhört | PC-Arbeiter |
| 1.5 | PC | "Wie heißt du?", dann "Was hast du gesagt?" | Name, derselbe Satz | Standard | PLANNED | verhört | PC-Arbeiter |
| 1.6 | PC | "Ton aus", zweimal "Ton an" | Ton bleibt an | gehört | PLANNED | Audiogerät | PC-Arbeiter |
| 1.7 | PC | Timer und Wecker stellen, "Timer aus" | Wecker bleibt | Wecker noch da | PLANNED | verhört | PC-Arbeiter |
| 1.8 | PC | "Wann geht die Sonne unter?", "Wie warm ist es in Berlin?" | Uhrzeit, Temperatur | Sekunden | PLANNED | Netz, Wetterdienst | PC-Arbeiter |
| 1.9 | PC | "Habe ich Post?" | Anzahl Mails | keine Inhalte notieren | BLOCKED | Mail-Passwort fehlt | PC-Arbeiter |
| 1.10 | PC | Einer Aufgabe mit Erinnerung einen neuen Tag geben | Rückfrage nennt die verschobene Erinnerung | Rückfragetext ohne Aufgabeninhalt | PLANNED | Modell wählt falsches Werkzeug | PC-Arbeiter |
| 1.11 | PC | "Frag das Team, wie ich am besten für Mathe lerne" | drei Teilantworten, eine gemeinsame | Sekunden | PLANNED | lokales Modell langsam, Ollama aus | PC-Arbeiter |
| 1.12 | PC | Zuerst "Neuer Termin: Test morgen um 15 Uhr", Ja. Dann "Lösch den Termin Test morgen", Ja | "Termin gelöscht: Test, morgen um 15 Uhr." | Kalender | PLANNED | Termin fehlt, falscher Kalender | PC-Arbeiter |
| 2.1 | PC | Leerer Editor: "Schreib in den Editor: Hallo, das ist ein Test." | blauer Pfeil, dann Text, keine Rückfrage | Text sichtbar, Urteil zum Pfeil | PLANNED | Feld nicht erkannt, Fenster nicht vorne | PC-Arbeiter |
| 2.2 | PC | Wiederholen, Maus bewegen, solange der Pfeil fährt | nichts getippt, Hinweis auf die Maus | Editor unverändert | PLANNED | Bewegung zu spät | PC-Arbeiter |
| 2.3 | PC | Wiederholen, zweimal schnell Esc | hört auf, 20 s gesperrt | wo er stoppte | PLANNED | Tasten mehr als 1 s auseinander | PC-Arbeiter |
| 2.4 | PC | "Drück im Editor Alt und F4.", Nein | Rückfrage, Editor bleibt offen | Editor offen | PLANNED | Modell versteht nicht; ohne Rückfrage sofort melden | PC-Arbeiter |
| 2.5 | PC | "Öffne im Editor das Menü Datei und dort Speichern unter.", danach Abbrechen | Speichern-Fenster offen | Sekunden | PARTIAL | lokales Modell ungenau, Menü nicht erkannt (bisher nur nachgebaut geprüft) | PC-Arbeiter |
| 3 | PC | Satz in den Editor tippen, "Bildschirm lesen an", "Was ist auf meinem Bildschirm?" (auch mit HUD als Vollbild davor) | beschreibt Editor und Satz, nicht das HUD | Sekunden | PLANNED | `qwen3.5:4b` fehlt | PC-Arbeiter |
| 4.1 | PC | Bot bei @BotFather; `uv run jarvis secrets set telegram_token` (Master tippt das Token); `uv run jarvis telegram run`; "Hallo"; `chat_id` unter `[telegram]`; neu starten | Terminal zeigt Chat-Nummer, danach antwortet der Bot | Master bestätigt, Token nie notieren | BLOCKED (Bot, Token, chat_id) | Token falsch, chat_id fehlt | PC-Arbeiter |
| 4.2 | PC + iPhone | "Wie wird das Wetter?" als Text und als Sprachnachricht | Antwort, bei Sprache "Verstanden: ..." davor | Master bestätigt | BLOCKED (nach 4.1) | Befehl aus 4.1 läuft nicht | PC-Arbeiter |
| 4.3 | PC + iPhone | "Lies meine Mails", "Schließ Spotify" per Telegram | beides abgelehnt | Antwort | BLOCKED (nach 4.1) | führt er etwas aus: sofort stoppen und melden | PC-Arbeiter |
| 6 | PC | "Wie viel sind 100 Dollar in Euro?" | Betrag, Kurs, Datum der EZB | Antwort | PARTIAL | Server `kurse`, Netz | PC-Arbeiter |
| 7.1 | PC | "Such 5 Restaurants ohne Webseite in Berlin" | Liste nach etwa 1 Minute | Sekunden, Anzahl | PARTIAL | Kartendienst überlastet, später wiederholen | PC-Arbeiter |
| 7.2 | PC | "Bau eine Seite für Nummer 1", dann "Vergiss es"; zweiter Lauf "Abbrechen" | Fragerunde beginnt und endet | beide Wörter beenden | PARTIAL | keine Liste davor | PC-Arbeiter |
| 8.1 | PC | "Hey Jarvis, wie spät ist es?", danach ohne Weckwort "Stell einen Timer auf eine Minute." | Timer läuft | Meldung nach 1 Minute | PLANNED | Folgefenster zu kurz | PC-Arbeiter |
| 8.2 | PC | "Hey Jarvis, erzähl mir was über schwarze Löcher.", Strg+Alt+X | sofort still | gehört | PLANNED | Tastenkürzel nicht aktiv | PC-Arbeiter |
| 8.3 | PC | "Hey Jarvis, geh schlafen", "Hey Jarvis, wie spät ist es?", Strg+Alt+J | keine Antwort, danach hört er | Standard | PLANNED | Satz nicht erkannt | PC-Arbeiter |
| 8.4 | PC | In den Editor klicken, Strg+Alt+D, Satz, "Diktat Ende" | Satz im Editor | Text sichtbar | PLANNED | falsches Fenster vorne | PC-Arbeiter |
| 9.1 | PC | Editor offen: "Schreib in Editor: Hallo" | tippt ohne Rückfrage | Text | PLANNED | Feld nicht erkannt | PC-Arbeiter |
| 9.2 | PC | Browserseite, in kein Feld klicken: "Tipp im Browser Hallo" (kein fester Befehl, das Modell entscheidet) | Rückfrage am Bildschirm | Rückfrage, dann Nein | PLANNED | Modell nutzt anderes Werkzeug (so eintragen); tippt er ohne Frage: melden | PC-Arbeiter |
| 9.3 | PC | In ein Suchfeld klicken, tippen lassen | keine Rückfrage | Text | PLANNED | Feld verspätet gemeldet | PC-Arbeiter |
| 9.4 | PC | Harmloser Dialog mit "OK", Piloten klicken lassen | Rückfrage (auch "Ja, ...", "Fortfahren") | Rückfrage | PLANNED | Knopf anders benannt | PC-Arbeiter |
| 9.5 | PC | Frage stellen, direkt nach dem Hinweiston Strg+Alt+X | keine Antwort | gehört | PLANNED | zu spät gedrückt | PC-Arbeiter |
| 9.6 | PC | Während der Antwort Kopfhörer trennen, verbinden, neu fragen | spätestens die zweite Antwort hörbar, ohne Neustart | gehört | PLANNED | Gerät nicht neu erkannt | PC-Arbeiter |

T24 Zeile 5 (T23) ist der Mac-Teil oben. Zahlungssperren nie auf echten Bestellseiten ausprobieren.

## Was schon geprüft ist (nicht am Gerät mit Master)

Vom 24.12., gegen 699bade, ohne Mikrofon, Kamera und Maus: 14 Testsätze mit künstlichen Stimmen durch
die echte Spracherkennung (zwei deutliche Stimmen 28 von 28 richtig, eine undeutliche 6 von 14);
"Schreib in TextEdit" mit nachgemachtem TextEdit 3 s; lokales Bildmodell mit Fotos in Kameragröße 10
bis 17 s. Nie mit echten Geräten im Ganzen gelaufen: Foto, Scan, Handstopp, "Schreib in TextEdit".
