# Plan M13 (Selbstpflege), Zweig claude/m13-selbstpflege

Gebaut werden M13.3, M13.5, M13.6, M13.9, M13.4, M13.8 in dieser Reihenfolge, je ein Commit mit
Tests (Attrappen, kein Netz). Neues liegt in neuen Dateien, an `settings.py`, `api/app.py`,
`cli/main.py` und `audit/log.py` ändere ich nur wenige Zeilen (die Hauptsession arbeitet dort
parallel). Alles `[~]`, nie `[x]`.

| Nr | Was | Neue Dateien | Berührt |
|---|---|---|---|
| M13.3 | Backups: Zip mit Prüfsummen, SQLite-konsistent kopiert, Rotation, Wiederherstellung, automatischer Test nach jedem Backup, täglicher Lauf im Core | `selfcare/backup.py`, `config/selfcare.py`, `agent/backup_job.py` | `settings.py` (+Feld), `api/app.py` (+Task), `cli/main.py` (`jarvis backup ...`) |
| M13.5 | Messsystem: Verlauf je Version (JSON-Zeilen, nur Zahlen je Aufgabe, nie Antworten), Vergleich zum Vorlauf | `evals/verlauf.py` | `cli/main.py` (`evals run` schreibt mit, `evals verlauf`) |
| M13.6 | Fehlerlog-Auswertung: Fehlerarten und Zahlen aus Server-Logs und Audit, regelbasierte Vorschläge | `selfcare/fehler.py` | `audit/log.py` (+eine Abfrage), `cli/main.py` (`jarvis analyse`) |
| M13.9 | PC-Wächter: dauerhaft hohe CPU-Last, einzelner Prozess mit sehr viel RAM, beschädigte Audit-Kette. Meldung über `watcher.announce`, je Anlass einmal, Ruhezeiten wie beim Heartbeat | `agent/waechter.py` | `api/app.py` (+Task), `settings.py` |
| M13.4 | Wiederaufbau: `scripts/wiederaufbau.ps1` und `.sh` (prüfen, Repo holen, `uv sync`) und `jarvis wiederaufbau` (Konfiguration, letztes Backup einspielen, Modelle, Liste der Schlüsselbund-Einträge). Installiert selbst nichts außer Python-Paketen und Ollama-Modellen auf Wunsch | `selfcare/wiederaufbau.py`, `scripts/` | `cli/main.py` |
| M13.8 | Update-Prüfung: veraltete Python-Pakete (`uv`) und Ollama-Modelle (Registry-Digest) nur melden. Nur auf Befehl `jarvis updates`, nie automatisch installieren. Das ist ein Netzzugriff ins Internet, deshalb ADR-027 | `selfcare/updates.py`, `docs/adr/ADR-027-...md` | `cli/main.py` |

## Regeln, die ich einhalte
- Backups enthalten keine Schlüsselbund-Inhalte. In `jarvis.toml` werden Zeilen mit Token, Passwort,
  Secret oder API-Key vor dem Sichern geschwärzt. Bildschirmfotos, Marker, PID-Dateien und Logs
  gehören nicht ins Backup.
- Wiederherstellen schreibt nur unter den zwei erlaubten Wurzeln (`~/.jarvis`, `data_dir`), lehnt
  `..` und absolute Pfade ab, prüft jede Prüfsumme und überschreibt nichts ohne `--ueberschreiben`
  (dann wandert das Alte nach `<name>.vorher`).
- Audit-Einträge für Backup, Wächter und Update-Prüfung nennen nur Werkzeugname, Klasse, Ergebnis.
- Fehlerauswertung und Verlauf speichern Namen von Fehlerarten, Werkzeugen und Zahlen, nie Inhalte.

## Offen für Master
- ADR-027: Die Update-Prüfung muss ins Internet (PyPI, Ollama-Registry). Nur auf Befehl und nur
  lesend; Einschalten einer automatischen Prüfung ist Masters Entscheidung (Standard: aus).
- Tests am PC: T18 in `docs/ANLEITUNG-TEST.md`.
