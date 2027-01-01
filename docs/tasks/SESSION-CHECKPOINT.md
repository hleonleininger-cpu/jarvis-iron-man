# Checkpoint

Fortsetzungspunkt für die nächste Sitzung. Wird überschrieben, nicht verlängert; die Geschichte
steht in Git.

**Stand:** 01.01.2027
**Mission:** Phase 2 und 3 nach `ROADMAP-PHASE-2-3.md`. Aktives Paket: R1, noch nicht begonnen (PLANNED).
**Zweig:** `claude/phase-2-3-roadmap`, abgezweigt von `main` ad6cf38 (Version 1.0.0). Nur Doku.

## Erledigt
- Bestand gegen Code und Zweige geprüft, Roadmap und offene Fragen geschrieben.
- Geändert: `ROADMAP-PHASE-2-3.md` (neu), `SESSION-CHECKPOINT.md` (neu), `ARCHITECT-BOARD.md`,
  `AGENT-SYSTEM.md`, `ARCHITECTURE-DECISIONS.md`. Kein Code.

## Ausgeführte Prüfungen
Probe-Merge von `claude/p-module` (676d94e) auf ad6cf38, lokal unter Windows, danach verworfen:
- kein Textkonflikt
- Recherche, Vergleich, Fremdinhalt, Aufgaben: 86 bestanden
- Abgleich, Umzug, Backup, Fassungen, Projekte, Reisemodus: 140 bestanden, 1 übersprungen
- ruff check und pyright (Windows) ohne Fehler

Automatische Tests mit Attrappen. Nicht gelaufen: volle Testreihe, HUD, CI auf dem Merge, echtes
Modell, Gerät.

## Bekannte Lücken
- `selfcare/zusammen.py` (Spalten für `projekte`) kennt `priority`, `depends`, `worker`, `claim_until`
  und die Tabelle `task_log` nicht. Die grünen Tests decken das nicht ab.
- Zwei Belege aus 1.0.0 offen (`NACHBERICHT-1.0.md`): Aufgabe läuft ohne Mac weiter, Sprecherprüfung.

## Offene Fragen
F1 ist entschieden (Athena recherchiert, Oracle plant; kommt mit R4). Offen sind F2 bis F4 in
`../decisions/ARCHITECTURE-DECISIONS.md`. R1 bis R4 brauchen keine davon.

## Nächste drei Schritte
1. Zweig `claude/r1-p-module` von `main`, `claude/p-module` hineinmergen.
2. Zuerst einen fehlschlagenden Test schreiben: eine Aufgabe mit Priorität, Abhängigkeit und Protokoll
   durch Abgleich und Umzug schicken. Dann entscheiden und umsetzen: mitnehmen oder sichtbar auslassen.
3. Volle Testreihe, HUD, CI; dann Pull Request. ATHENA-Werkzeuge bleiben aus.

**Einstieg:** `core/src/jarvis_core/selfcare/zusammen.py` ab Zeile 40 (Tabellenbeschreibungen), dazu
`docs/adr/ADR-042-persistente-aufgaben.md` auf `claude/p-module`.
