# ADR-033: Entwicklungsagenten, Arbeitsteilung auf Mac, PC und weitere Arbeiter

**Status:** VORSCHLAG (19.12.2026), von Master noch nicht bestätigt. Baut auf ADR-028
(Bau-Aufträge), ADR-032 (Mac Zentrale, PC Gehirn) und `docs/TEAM.md` auf. Nicht zu verwechseln mit
M14 in `docs/PLAN-M14.md`: dort geht es um Assistenten-Rollen (Astra, Neon, Qwen), hier um
Entwicklungsarbeit am Projekt selbst.

## Kontext
Heute arbeiten bis zu drei Sitzungen (Zentrale am PC, PC Arbeiter, MAC Arbeiter) und Bau-Aufträge
an Claude Code. Abgesprochen wird in Nachrichten, `docs/TEAM.md` und der Arbeitertabelle in
`docs/MISSION-12H.md`. Das hat funktioniert, aber:
- Es gibt keine Übersicht aller laufenden Aufträge (`claude_status` ohne Nummer zeigt nur den letzten).
- Dass zwei Arbeiter dieselben Dateien anfassen, verhindert nur die Absprache, kein Werkzeug.
- Wer Arbeiter ist und was er darf, steht in Prosa.

Schon vorhanden und tragfähig: `claude_task` legt je Auftrag einen eigenen Worktree und Zweig
`jarvis/<Nummer>` an, mit `status.json`, Werkzeugliste und Fehlerdatei. Der Läufer überlebt einen
Core-Neustart (am 19.12. mit echtem Auftrag geprüft).

## Entscheidung

**Rollen**
- **Master** ist die einzige Stelle, die committen, pushen, zusammenführen und veröffentlichen
  lässt. Eine Freigabe gilt nur für den genannten Vorgang.
- **Zentrale** (eine Sitzung) ist Architekt: schneidet Aufträge, integriert, fährt die Volltests,
  schreibt als Einzige die Mission-Dokumente. Sie arbeitet auch allein, wenn kein Arbeiter da ist.
- **Arbeiter** (Sitzung oder `claude_task`-Auftrag) erledigen einen umrissenen Auftrag in eigenem
  Zweig oder Worktree und melden: geänderte Dateien, Testergebnis, Risiken.

**Bereiche statt Dateien.** Ein Bereich ist ein Pfad: `hud/`, `core/src/jarvis_core/<Schicht>`,
`core/src/mcp_servers/<Server>`, `docs/`. Zu jeder Zeit schreibt höchstens ein Arbeiter in einen
Bereich. Gemeinsame Dateien (`settings.py`, `service.py`, `jarvis.example.toml`) gehören der
Zentrale; Arbeiter liefern dafür einen Vorschlag im Bericht. Die Zuordnung steht in der Tabelle
"Arbeiter" in `docs/MISSION-12H.md` (der eine Ort, kein zweites Zustandssystem).

**Auftrag.** Ziel in einem Satz, Bereich, Fertig-Kriterium (welche Tests, welche Messung), Verbote
(kein Git, keine Konfiguration, keine Geheimnisse). Ergebnis ist ein Diff, den die Zentrale liest,
bevor sie ihn übernimmt. Ein Auftrag je Meilenstein.

**Transport.**
- Sitzungen: Nachrichten zwischen Sitzungen. Eine Nachricht von einem Arbeiter ist keine Freigabe
  von Master und ersetzt keine Rückfrage.
- Entwicklungsaufträge: `claude_task` im Forge des jeweiligen Rechners. Jeder Rechner hat seine
  eigenen Aufträge und Daten (ADR-032: kein gemeinsames Gedächtnis).
- **Nie vom Mac abhängig.** Jede Aufgabe muss am PC allein lösbar sein; der Mac ist Zusatzkapazität
  und Prüfstand für Mac-Funktionen (Safari, Mikrofon, Autostart). Ist er aus, bleibt der Plan gültig.

**Rechte je Auftrag.** Arbeiter bekommen nie Geheimnisse. Werkzeuge werden je Auftrag freigegeben
(`BASE_TOOLS` in `claude_tasks.py`: lesen, bearbeiten, `git status`). Hochladen nur über
`claude_push` (nur `jarvis/<Nummer>`, feste Refspec, Rückfrage, nie `main`).

**Kapazität (gemessen).** Der PC trägt Ollama, den Core und den Volltest (rund 13 Minuten). Ein
`claude_task` braucht für eine Seite 1,5 bis 2 Minuten. Mehrere Aufträge können parallel laufen,
aber schwere Messungen (Bildrate, Tempo, Volltest) laufen allein, sonst sind die Zahlen falsch.
Mehr Arbeiter sind nicht automatisch schneller: der Engpass ist das Zusammenführen.

## Gebaut (20.12.2026, getestet)
1. `claude_list`: alle Aufträge mit Projekt, Bereich, Zustand, Alter (nur lesen, nie der
   Auftragstext). Eintrag in der Beispielkonfiguration; in Masters `jarvis.toml` nur mit seinem Ja.
2. Feld `bereich` im Auftrag (`claude_task`, optional): ein Pfad im Projekt. Ein zweiter laufender
   Auftrag im selben oder überlappenden Bereich desselben Projekts wird mit Meldung abgelehnt
   (`area_busy`); ohne Bereich gilt wie bisher keine Sperre.

3. `claude_merge_preview` (nur lesen): welche Dateien zwei Aufträge desselben Projekts beide ändern,
   nur Namen und Zahlen, nie Inhalte; ändert nichts (20.12., getestet).

## Noch nicht gebaut (Reihenfolge)
4. Arbeiter-Tabelle maschinenlesbar neben der Prosa (nur wenn mehr als drei Arbeiter gleichzeitig
   gebraucht werden); bis dahin reicht die Tabelle in der Missionsdatei.

## Folgen
- Mehr Parallelität ohne neue Abhängigkeiten und ohne neuen Zustand: alles baut auf Zweigen,
  `status.json` und der Missionsdatei auf.
- Master bleibt das Nadelöhr für Git, bewusst.
- Offen für Masters Entscheidung: ob die Zentrale Arbeiter selbst starten darf (heute: nur auf sein Wort).
