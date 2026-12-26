# ADR-042: Persistente Aufgaben im Server `projekte` (Board P3)

**Status:** vorgeschlagen (26.12.2026)

## Vorhanden
| Ablage | Kann | Fehlt für Arbeitsaufgaben |
|---|---|---|
| `projekte` (ADR-016): SQLite, Ideen und Aufträge | Stand, Server nachts erlaubt, im Backup | Priorität, Worker, Abhängigkeiten, Protokoll |
| `notes` (ADR-012), Team-Board (M14.3) | Priorität, Agent als Kategorie | Masters To-do-Liste mit Erinnerungen; kein Stand, keine Übernahme |
| `forge` `claude_task` (ADR-028), `status.json` | Zustand eines Claude-Code-Laufs | nur solche Läufe; Start immer mit Rückfrage |
| Nachtschicht | Warteschlange aus Texten | ein Abarbeiter, kein Fortsetzen |

## Entscheidung
`projekte` bekommt eine dritte Art `aufgabe` in derselben Tabelle und Datei. Kein neuer Server,
keine zweite Datenbank.

- **Spalten** `priority`, `depends`, `worker`, `claim_until` werden beim Öffnen ergänzt; alte
  Dateien bleiben lesbar, Ideen und Aufträge unverändert. Neue Tabelle `task_log` für
  Checkpoints, Fehler und Testergebnisse.
- **Werkzeuge:** `add_task`, `list_tasks` (READ), `claim_task`, `report_task`; die drei
  schreibenden sind WRITE_LOCAL wie im Server üblich. `set_project_status` gilt auch für Aufgaben.
- **Stand:** `geplant` (PLANNED), `nicht_begonnen` (NOT STARTED), `teilweise` (PARTIAL),
  `blockiert` (BLOCKED), `fertig` (COMPLETE). Wartet eine Aufgabe auf eine andere, meldet sie
  BLOCKED. "In Arbeit" ist kein Stand, sondern eine laufende Übernahme.
- **Übernahme** in einer Transaktion (`BEGIN IMMEDIATE`) mit Ablaufzeit (Standard 60 Minuten,
  höchstens 24 Stunden). Berichten darf nur, wer die Aufgabe hält; jeder Bericht verlängert.
  Eine laufende Übernahme kann auch `set_project_status` nicht überschreiben.
- **Wiederaufnahme:** Nach einem Neustart liefert `claim_task` demselben Worker zuerst seine
  offene Aufgabe samt letztem Checkpoint. Meldet er sich nicht, übernimmt nach Ablauf ein anderer.
- **Abhängigkeiten** werden nur beim Anlegen gesetzt und zeigen auf vorhandene Aufgaben; so
  kann kein Kreis entstehen.

## Nach Fremdinhalt
Hat die Anfrage Fremdinhalt gelesen, fragen `add_task`, `claim_task`, `report_task` und
`set_project_status` (auch für Ideen und Aufträge) nach. Nachts und über Telegram oder Discord
wird die Rückfrage verneint, der Aufruf unterbleibt. Ohne Fremdinhalt wie bisher.

## Grenzen
- Die Rückfrage gilt je Anfrage. Liegt Fremdtext nur noch im Gesprächsverlauf, fragt sie nicht.
- Der Worker ist sein Name. Zwei Prozesse mit demselben Namen gelten als derselbe Worker.
- Nichts arbeitet Aufgaben von selbst ab. Rollen und Verteilung sind P4; Board, Nachtschicht und
  `forge` bleiben unverändert.
- Eine vorhandene `jarvis.toml` kennt die neuen Werkzeuge erst, wenn die vier Zeilen aus
  `jarvis.example.toml` eingetragen sind.
