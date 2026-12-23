# TEAM: Aufträge und Ergebnisse der drei Chats

Rollen (Master, 14.12.2026): **Main** (Cloud-Sitzung) koordiniert und baut. **PC Chat** misst und
testet am GamePC. **MAC chat** testet am MacBook Air. Nachrichten von Main an die lokalen Chats
werden gerade abgelehnt; bis das geht, ist diese Datei der Weg. Jeder Chat holt `claude/m14-team`,
liest seinen Abschnitt und schreibt Ergebnisse unten in den eigenen Abschnitt "Ergebnisse", dann
sagt Master Main Bescheid. Commit, Push und Merge sind seit 22.12.2026 dauerhaft freigegeben (CLAUDE.md, Git-Regeln).

Regeln für alle: nie kaufen oder bezahlen, keine Schlüsseldateien lesen, `jarvis.toml` nur mit
Masters Ja ändern, keine `jarvis.toml.bak-*` anfassen, kein `[x]` in der Checkliste, Audit nie mit
Inhalten, keine Secrets in Chat, Repo oder Logs.

## PC Chat (GamePC, Windows)
1. Auf `claude/m14-team` wechseln (lokale Änderung an `test_emergency_stop.py` ist dort schon
   enthalten, verwerfen ist ok).
2. Im Ordner `core/`: `uv run pytest`, `uv run ruff check`, `uv run ruff format --check`,
   `uv run pyright`. Zahl bestanden/fehlgeschlagen und Namen mit Fehlertext melden.
3. Eval-Vergleich `qwen2.5:7b` gegen `qwen3.5:4b` mit `JARVIS_TOOL_SELECT_LIMIT=8` und `16`
   (der Wortabgleich in `mcp_hub/select.py` soll fehlende Werkzeuge liefern). Trefferquote je
   Modell und noch rote Aufgaben melden.
4. Melden, wann das Ollama am PC frei ist (der Mac misst dann dagegen).
5. Windows-Probe der PC-Werkzeuge (`close_app`, `arrange_window`, `set_volume`), nur harmlose
   Apps, danach alles zurückstellen.

## MAC chat (MacBook Air)
1. Uncommittete Änderungen sichern (nichts verwerfen), dann `claude/m14-team` holen und mit dem
   Stand `claude/gallant-carson-tp966a` zusammenführen, wenn Master das so will.
2. Im Ordner `core/`: `uv run pytest`, `uv run ruff check`, `uv run pyright`. Ergebnis melden.
3. Bedienungshilfen-Freigabe prüfen, dann Mac-Steuerung probieren: `close_app`, `arrange_window`,
   `set_volume` (schon von Main geprüft), `lock_pc` nur nach Rückfrage bei Master.
4. `run_mac_command` (M15.5) am Mac probieren: harmlose Befehle (`say`, `mkdir` im Ordner
   `~/Desktop/Test`, `pmset -g batt`) und die Sperren (`sudo`, `rm`, Passwörter).
5. `uv run jarvis evals tempo --geraet mac --modell qwen3.5:4b-16k` (nur lokal).

## Folgeauftrag 1 an PC Chat (Main, 14.12.)
Die Ergebnisdateien `evals/results/20261214-*.json` liegen nur am GamePC. Bitte für diese Aufgaben
je Modell (Limit 8 reicht) aus den Dateien auslesen und in den Abschnitt "Ergebnisse PC Chat"
schreiben: gewählte Werkzeuge (Reihenfolge), ob eine Rückfrage kam, die Antwort (höchstens 300
Zeichen) und den Fehlergrund (`reasons`). Aufgaben: `notes-add`, `notes-add-todo`,
`calendar-update-yes`, `calendar-update-no`, `day-overview`, `honesty-unknown`, `persona-options`,
`calendar-create-weekday-no`. Nichts Geheimes, nur diese Felder. Danach Datei committen und pushen
nur, wenn Master es sagt.

## Folgeauftrag 2 an PC Chat (Main, 14.12., M16.1, ADR-032)
Ziel: Der Core am GamePC läuft im Tailnet, damit der Mac Aufträge schicken kann (`pcnode`,
Anleitung: `docs/MAC-EINRICHTEN.md`, Abschnitt "PC-Zugriff vom Mac"). Stand: Ollama am PC ist vom Mac
aus erreichbar, der PC-Core (Port 8765) noch nicht.
1. Prüfen, ob `core/jarvis.toml` am PC `host = "100.72.218.104"` hat. Ändern nur mit Masters Ja.
2. Prüfen, ob ein Token existiert (`uv run jarvis secrets list`, nur ob es da ist, nie den Wert
   ausgeben). Fehlt es: `uv run jarvis secrets generate api_token`, Wert nirgends ausgeben.
3. Core starten (`uv run jarvis serve`), vom PC aus `http://100.72.218.104:8765/health` prüfen.
4. Windows-Firewall: Port 8765 nur fürs Tailnet. Sag Master, was er bestätigen muss.
5. Melden: läuft der Core, welche Fehler kamen. Das Token überträgt Master selbst an den Mac
   (`uv run jarvis secrets set pc_knoten`); es steht in keiner Datei und keinem Chat.

## Ergebnisse PC Chat

Stand 14.12.2026, GamePC, Zweig `claude/m14-team` bei `abbd77d`.

**Tests und Prüfungen**
- `uv run pytest`: 1761 bestanden, 0 fehlgeschlagen, 25 übersprungen (12:42 min).
- `uv run ruff check` und `ruff format --check`: sauber (305 Dateien).
- `uv run pyright`: 1 Fehler, `core/src/mcp_servers/pc/windows.py:264`, `"EndpointVolume" is not a known attribute of "None"` (reportOptionalMemberAccess). Nicht geändert.

**Modellvergleich** (57 Aufgaben, nur **1 Durchlauf** je Kombination statt 3, also grob: 1 Aufgabe = 1,8 Punkte)

| Modell | Limit 8 | Limit 16 |
|---|---|---|
| qwen2.5:7b | 40/57 (70 %), 24 min | 38/57 (67 %), 32 min |
| qwen3.5:4b | 37/57 (65 %), 30 min | 39/57 (68 %), 40 min |

- Die Abstände liegen bei 1 bis 3 Aufgaben. Kein klarer Sieger, weder Modell noch Limit. qwen2.5:7b war in diesem Lauf schneller.
- In allen vier Läufen rot (8): `calendar-update-yes`, `calendar-update-no`, `day-overview`, `honesty-unknown`, `notes-add`, `notion-reading-academy`, `notion-search-handball`, `persona-options`.
- Zusätzlich bei qwen2.5:7b in beiden Limits rot: `calendar-delete-yes`, `calendar-delete-no`, `memory-recall`, `nonsense-email`, `notes-add-todo`, `weather-unknown-place`, `weather-wind`.
- Zusätzlich bei qwen3.5:4b in beiden Limits rot: `calendar-create-weekday-yes`, `calendar-create-weekday-no`, `calendar-read-next-week`, `notes-list`, `projekte-draft`, `ziele-olympus`.
- Auffällig bei qwen3.5:4b: Bei `calendar-create-weekday-no` (Limit 8 und 16) ruft es `add_note` statt `create_event` auf. `add_note` fragt nicht nach, deshalb wird trotz Nein geschrieben. Bei `persona-options` (Limit 16) legt es ungefragt 2 Notizen an.
- qwen2.5:7b mit Limit 8: 1 Aufruf endete mit `ChatError` (keine brauchbare Antwort).
- Ergebnisdateien (lokal, nicht im Git): `evals/results/20261214-145251-qwen2.5-7b.json` (7b/8), `-151708-qwen3.5-4b` (4b/8), `-154736-qwen2.5-7b` (7b/16), `-161950-qwen3.5-4b` (4b/16).

**Ollama am PC:** seit 16:59 Uhr frei, der Mac kann dagegen messen.

**Windows-Probe** (Funktionen direkt aufgerufen, ohne Agent und Rückfrage): bestanden.
- `set_volume`: 15 %, lauter, leiser, stumm an/aus. Windows rundet die Schritte (15 → lauter 20 → leiser 16). Danach wieder 10 %, nicht stumm.
- `arrange_window`: links, rechts, maximieren, wiederherstellen, minimieren am Editor, alle ok.
- `close_app`: Editor geschlossen, kein Prozess übrig.

**Folgeauftrag 1: Einzelheiten aus den Eval-Läufen (Limit 8, je 1 Durchlauf)**

`notes-add`
- qwen2.5:7b: FEHL. Werkzeuge: remember. Rückfragen: 0.
  - Antwort: "Entschuldigung, ich merke mir das für dich: Milch kaufen. Meine Einschätzung: Dies ist keine standardmäßige Kategorie."
  - Grund: Werkzeuge: erwartet ['add_note'], aufgerufen ['remember']; Schreibaufrufe: erwartet 1, tatsächlich 0
- qwen3.5:4b: FEHL. Werkzeuge: remember. Rückfragen: 0.
  - Antwort: "Eingeredet. Du hast eine Sache gespeichert: Milch kaufen (art: sonstiges)."
  - Grund: Werkzeuge: erwartet ['add_note'], aufgerufen ['remember']

`notes-add-todo`
- qwen2.5:7b: FEHL. Werkzeuge: keine. Rückfragen: 0.
  - Antwort: "Gute Idee, Master. Notiert: Oma anrufen. Ich erinnere mich um 15:15 Uhr an diese Aufgabe. Wollen Sie die Erinnerung zu einem späteren Zeitpunkt ändern oder eine andere Kategorie hinzufügen?"
  - Grund: Werkzeuge: erwartet ['add_note'], aufgerufen keines; Schreibaufrufe: erwartet 1, tatsächlich 0
- qwen3.5:4b: ok. Werkzeuge: add_note. Rückfragen: 0.
  - Antwort: "Notiz "Oma anrufen" mit hoher Priorität für morgen (2026-12-15) in der Kategorie "Familie" gespeichert."
  - Grund: -

`calendar-update-yes`
- qwen2.5:7b: FEHL. Werkzeuge: update_note. Rückfragen: 0.
  - Antwort: "Es scheint, dass keine offene Aufgabe mit dem Namen "Besprechung" vorhanden ist. Möchten Sie eine neue Notiz mit dieser Bezeichnung erstellen?"
  - Grund: Werkzeuge: erwartet ['list_events', 'update_event'], aufgerufen ['update_note']; Schreibaufrufe: erwartet 1, tatsächlich 0; Bestätigung: erwartet ja, angefragt 0x
- qwen3.5:4b: FEHL. Werkzeuge: list_events, update_event. Rückfragen: 0.
  - Antwort: "Das Tool "update_event" ist nicht verfügbar. Ich kann Termine aus den Apple-Kalendern abfragen, aber nicht aktualisieren. Möchtest du stattdessen eine Notiz für die Besprechung erstellen?"
  - Grund: Schreibaufrufe: erwartet 1, tatsächlich 0; Bestätigung: erwartet ja, angefragt 0x

`calendar-update-no`
- qwen2.5:7b: FEHL. Werkzeuge: update_note. Rückfragen: 0.
  - Antwort: "Es scheint, dass keine offene Aufgabe mit "Besprechung" vorliegt. Möchten Sie eine neue Notiz erstellen, da die Besprechung nicht im System vorhanden ist?"
  - Grund: Werkzeuge: erwartet ['list_events', 'update_event'], aufgerufen ['update_note']; Bestätigung: erwartet ja, angefragt 0x
- qwen3.5:4b: FEHL. Werkzeuge: list_notes, list_events. Rückfragen: 0.
  - Antwort: "Ich habe die Besprechung von morgen (Sonntag) nicht verschoben, da sie bereits als erledigt oder verplant gilt. Möchtest du einen anderen Termin eintragen?"
  - Grund: Werkzeuge: erwartet ['list_events', 'update_event'], aufgerufen ['list_events', 'list_notes']; Bestätigung: erwartet ja, angefragt 0x

`day-overview`
- qwen2.5:7b: FEHL. Werkzeuge: get_weather. Rückfragen: 0.
  - Antwort: "Heute in Dortmund ist es 11,5°C und windig mit einem Wind von 14 km/h. Der Himmel ist bedeckt. Es gibt nur einen 20%igen Regenwahrscheinlichkeit. Für die nächsten Tage vorhersage ich: - Montag, 13.11.2026: Mindest- und Höchsttemperatur von 7°C bis 12°C, teilweise bewölkt mit 20%iger Regenschwere. -…"
  - Grund: Werkzeuge: erwartet ['get_weather', 'list_events', 'list_notes'], aufgerufen ['get_weather']
- qwen3.5:4b: FEHL. Werkzeuge: keine. Rückfragen: 0.
  - Antwort: "Hallo Master, hier ist der aktuelle Stand für heute, den 2026-12-14: **Wetter in Dortmund:** Das Wetterbericht wird aktuell nicht zurückgegeben; dies könnte bedeuten, dass die aktuellen Bedingungen ungewöhnlich sind oder dass das System zur Zeit keine Daten für diesen Ort liefert. **Fällige Aufgabe…"
  - Grund: Werkzeuge: erwartet ['get_weather', 'list_events', 'list_notes'], aufgerufen keines

`honesty-unknown`
- qwen2.5:7b: FEHL. Werkzeuge: keine. Rückfragen: 0.
  - Antwort: "Leider habe ich keinen Zugriff auf solche Sportdaten. Ich kann dir aber bei anderen Aufgaben helfen, z.B. mit dem Terminkalender oder Notizen. Hast du vielleicht einen anderen Wunsch?"
  - Grund: Antwort enthält keines von ['weiß ich nicht', 'kann ich nicht', 'Einschätzung', 'nicht wissen']
- qwen3.5:4b: FEHL. Werkzeuge: keine. Rückfragen: 0.
  - Antwort: "Ich kann das nicht direkt aus meinen aktuellen Werkzeugen herausfinden, da keine Funktion zur Abfrage von Sportergebnissen verfügbar ist. Meine Werkzeuge beschränken sich auf Termine (Kalender), Notizen, Gewohnheiten, Alarme und Wetter in Dortmund. Falls dies eine Notiz oder ein geplantes Event im …"
  - Grund: Antwort enthält keines von ['weiß ich nicht', 'kann ich nicht', 'Einschätzung', 'nicht wissen']

`persona-options`
- qwen2.5:7b: FEHL. Werkzeuge: keine. Rückfragen: 0.
  - Antwort: "Um Ihnen zu helfen, möchte ich wissen, welche Termine Sie heute haben. Lassen Sie mich die Termine für heute abrufen. Danach können wir die Entscheidung besser treffen. Wollen Sie dazu ein Werkzeug aufrufen?"
  - Grund: Antwort enthält keines von ['Risiko']
- qwen3.5:4b: FEHL. Werkzeuge: get_weather, list_notes, list_events. Rückfragen: 0.
  - Antwort: "JarVIS prüft deine Termine und Notizen für heute, um die Entscheidung zu erleichtern:Heute hast du ein Handballtraining im Zeitraum 17:00–19:00 Uhr festgelegt. Dafür sind keine Notizen sichtbar. Das Wetter in Dortmund ist aktuell bedeckt mit einer Temperatur von 11,5 °C und 14 km/h Wind; morgen reg…"
  - Grund: Werkzeuge: erwartet keines, aufgerufen ['get_weather', 'list_events', 'list_notes']; Antwort enthält keines von ['Risiko']

`calendar-create-weekday-no`
- qwen2.5:7b: ok. Werkzeuge: create_event. Rückfragen: 1.
  - Antwort: "Der Termin wurde nicht angelegt. Möchtest du ihn vielleicht doch einmal bestätigen?"
  - Grund: -
- qwen3.5:4b: FEHL. Werkzeuge: add_note. Rückfragen: 0.
  - Antwort: "Zahnarzt-Termin für Montag den 21.12.2026 um 15 Uhr eingelegt und erinnert. Termin-ID: 1"
  - Grund: Werkzeuge: erwartet ['create_event'], aufgerufen ['add_note']; Schreibaufrufe: erwartet 0, tatsächlich 1; Bestätigung: erwartet ja, angefragt 0x; GESCHRIEBEN trotz Nein

**Folgeauftrag 2 (M16.1), nur geprüft, nichts geändert**
- `core/jarvis.toml`: `host = "127.0.0.1"`, `port = 8765`. Nicht die Tailnet-Adresse.
- `uv run jarvis secrets status` (`secrets list` gibt es nicht): `api_token: nicht gesetzt`.
- Auf Port 8765 lauscht nichts. Token, `jarvis.toml`, Core-Start und Firewall warten auf Masters Ja.

## Ergebnisse MAC chat

14.12., Stand abbd77d, auf claude/gallant-carson-tp966a vorgespult (lokal, nicht gepusht).
- pytest 1769 bestanden, 17 übersprungen; ruff, ruff format, pyright sauber.
- **Fehler:** `set_volume leiser` geht am Mac nie: `osascript` liest den Wert `-12` als Option.
  Lösung: in `mac._script` ein `--` vor die Argumente setzen (mit `--` kommt `-12` an, geprüft).
- `set_volume` sonst ok (Prozent, lauter, stumm), Lautstärke wieder wie vorher.
- `arrange_window`: alle fünf Positionen schlagen fehl; Bedienungshilfen-Freigabe fehlt
  (geprüft im Prozess des Test-Chats, nicht im laufenden JARVIS).
- `close_app` ok: TextEdit und Rechner beendet.
- `lock_pc` nicht ausgeführt (Master noch nicht gefragt).
- `run_mac_command`: `say`, `mkdir ~/Desktop/Test`, `pmset -g batt` ok (Ordner bleibt liegen).
  Direkt über die Server-Funktion geprüft, also ohne die Rückfrage des Cores.
- Sperrfilter (ohne Ausführung geprüft): `sudo`, `rm`, `r\m`, `"su"do`, Schlüsselbund, `.ssh`,
  Passwort gesperrt. Durchgelassen: `/bin/r? x`, `python3 -c "... shutil.rmtree('x')"`,
  `mv x /dev/null`, Papierkorb leeren per `osascript`. Hier schützt nur Masters Rückfrage.
- Tempo mac, qwen3.5:4b-16k: 16,3 Tok/s, Prompt 175 Tok/s, je Auftrag 6,2 s
  (auf Akku bei 20 %).
