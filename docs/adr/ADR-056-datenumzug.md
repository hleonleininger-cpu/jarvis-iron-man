# ADR-056: Datenumzug Mac -> PC (ADR-046 S5)

**Status:** gebaut, **nicht ausgeführt**. Freigegeben: ADR-047, Freigaben vom 28.12.2026. Nur mit
Testdaten geprüft. Ausführen mit echten Daten macht Master selbst oder bestätigt es einzeln.

## Entscheidung
- Quelle ist eine normale Sicherung des Mac (`jarvis backup jetzt`). Sie wird nur gelesen; jede
  Prüfsumme und jede Datenbank wird vor dem ersten Schreiben geprüft. Am Mac ändert sich nichts.
- `jarvis umzug inventar` (Mac) nennt jedes Element mit Ziel oder Grund und Zahlen.
- `jarvis umzug einspielen <zip>` (PC) ist ein **Probelauf**. Erst `--ausfuehren` schreibt.
- Nur anfügen. Nie löschen, nie überschreiben.
  - Notizen, Aufgaben, Erinnerungen, Gewohnheiten, Buchsätze, Gedächtnis, Projekte: zeilenweise.
    Gleich ist, was gleich ist (Text und Anlagezeit; beim Gedächtnis der Text), nie die Nummer.
    Anderer Stand = Konflikt, bleibt wie er ist.
  - Übrige Datenbanken: nur, wenn am PC keine oder eine leere liegt; sonst Konflikt.
  - Dateien (Journal, Entwürfe, ...): nur fehlende; abweichende Mac-Fassungen liegen unter
    `<data_dir>/umzug/konflikte/`.
  - Audit: nie gemischt (Prüfsummenkette), als `<data_dir>/umzug/mac-audit-*.sqlite3`.
  - `jarvis.toml`, Laufzustände, Timer: nicht übernommen. Schlüsselbund: am PC neu eintragen.
- Vor dem Schreiben eine geprüfte Sicherung des PC (nur `~/.jarvis`), danach eine Gegenprobe: ein
  zweiter Durchgang darf nichts mehr zu tun finden. Ein erneuter Lauf fügt nichts doppelt an.
- Bricht der Lauf ab, bleibt keine halb geschriebene Datei liegen; die Meldung nennt die Sicherung,
  das Protokoll die bis dahin angelegten Dateien.
- Meldungen und Protokoll nennen Nummern, Felder und Zahlen, nie Inhalte.
- Nutzt ein Server in `jarvis.toml` eigene Ablagen (`--datei`, `--journal`, `--entwuerfe`), bricht
  der Befehl ab.

## Rückweg
1. JARVIS am PC beenden.
2. `jarvis backup wiederherstellen <data_dir>/umzug/vorher/<Datei> --ueberschreiben` (der Befehl
   nennt die Datei am Ende des Umzugs). Das Ersetzte liegt danach als `.vorher` daneben.
3. Dateien, die es vorher nicht gab, bleiben liegen; `<data_dir>/umzug/protokoll-*.json` nennt sie.
4. Der Mac ist unverändert.

## Ablauf am Gerät
Mac: JARVIS beenden, `jarvis umzug inventar`, `jarvis backup jetzt`, Zip privat auf den PC bringen.
PC: JARVIS beenden, `jarvis umzug einspielen <zip>`, Meldung lesen, dann mit `--ausfuehren`.

## Grenzen
- Das Zip enthält persönliche Daten im Klartext; nach dem Umzug bewusst aufbewahren oder selbst
  löschen.
- Wurde ein Eintrag am PC gelöscht und der Umzug erneut ausgeführt, kommt er wieder.
- Außerhalb der Sicherung liegende Ordner (Fähigkeiten, Claude-Aufträge) werden nur genannt.
- Der Dokumentindex des Gedächtnisses entsteht am PC neu.
