# TEAM: Aufträge und Ergebnisse der drei Chats

Rollen (Master, 14.12.2026): **Main** (Cloud-Sitzung) koordiniert und baut. **PC Chat** misst und
testet am GamePC. **MAC chat** testet am MacBook Air. Nachrichten von Main an die lokalen Chats
werden gerade abgelehnt; bis das geht, ist diese Datei der Weg. Jeder Chat holt `claude/m14-team`,
liest seinen Abschnitt und schreibt Ergebnisse unten in den eigenen Abschnitt "Ergebnisse", dann
sagt Master Main Bescheid. Chats committen nur auf ausdrückliche Anweisung von Master.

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

## Ergebnisse PC Chat

(noch leer)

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
