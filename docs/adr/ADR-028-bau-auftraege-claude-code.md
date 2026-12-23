# ADR-028: Bau-Aufträge an Claude Code (M10.4)

**Status:** angenommen (Master, 7.12.2026). Berührt ADR-003 ("keine Cloud-Modelle") und
MASTERAUFTRAG Abschnitt 6.

## Kontext
Master will sagen können "Bau mir eine Webseite oder App". Das lokale Modell schreibt dafür keinen
zuverlässigen, getesteten Code. Claude Code (Masters Abo) kann es, läuft aber in der Cloud.

## Entscheidung
- Nur das Werkzeug `claude_task` (Server `forge`) startet Claude Code, nie ein anderer Weg.
- Jeder Start braucht Masters Rückfrage am PC mit dem **vollständigen Auftragstext** und dem
  Hinweis, dass Auftrag und Projektcode an Anthropic gehen. Per Stimme ist die Bestätigung
  ausgeschlossen (`voice_confirm = false`).
- Nur Projekte aus der Konfiguration. Die Arbeit läuft in einem eigenen Git-Worktree auf dem
  Zweig `jarvis/<id>`; Masters Arbeitsordner und Zweig bleiben unberührt.
- Claude Code läuft nicht-interaktiv (Auftrag über stdin) mit fester Werkzeugliste: lesen und
  schreiben nur im Arbeitsordner, `git status`, dazu die je Projekt eingetragenen Testbefehle.
  Gesperrt: Push, Web, curl, wget, `git add/commit/config`, Schreiben in `.git` und `.claude`.
  Das Ergebnis committet der Läufer nach dem Lauf selbst, ohne Hooks des Projekts.
- **Grenze, ehrlich:** Ein erlaubter Testbefehl führt Code aus, den Claude vorher geschrieben hat,
  und kann damit alles tun (auch Netz und Push). Die Werkzeugliste ist daher keine Sandbox. Ohne
  eingetragenen Testbefehl kann Claude nichts ausführen. Die Rückfrage sagt das ausdrücklich.
  Ob Claude Code die Pfadregeln wie beschrieben anwendet, ist nicht von uns geprüft.
- Klasse `EXTERNAL_COMMUNICATION` (Daten verlassen den PC), nie per Stimme bestätigbar.
  Der Server gilt als Fremdinhalt (Ausgabe des Laufs ist nicht vertrauenswürdig).
- Nach dem Lauf prüft Master das Ergebnis. Veröffentlichung (Merge, Vercel) macht er selbst.
- **Ergänzung 18.12.2026 (Masters Freigabe):** JARVIS darf den Zweig `jarvis/<id>` eines fertigen
  Auftrags hochladen (`claude_push`), aber erst, wenn Master das Ergebnis gesehen hat und es sagt,
  nach Rückfrage (`EXTERNAL_COMMUNICATION`, nie per Stimme bestätigbar). Immer eine feste Refspec auf
  genau diesen Zweig, nie `main`, nie erzwungen, kein Merge. Der Lauf selbst darf weiterhin nicht
  pushen.
- Zeitgrenze eine Stunde; `claude_stop` beendet Claude samt Nachfahren. Auftragstext und Ausgabe
  liegen mit Rechten nur für Master unter `~/.jarvis/claude-auftraege/` und werden nicht
  automatisch gelöscht (Ausgabe kann Dateiinhalte enthalten). Audit: Werkzeugname und Klasse, nie der Text.
- Nachtschicht, Routinen und Heartbeat dürfen `claude_task` nie auslösen (Server `forge` steht
  nicht in `nachtschicht.server`).

## Folgen
- Das ist die einzige Stelle, an der Code oder Auftragstext absichtlich in die Cloud geht.
  Wird die Ausnahme abgelehnt, lassen sich die drei Werkzeuge ersatzlos entfernen.
- Der Modelltext des Auftrags kann Inhalte aus dem Gespräch enthalten. Deshalb die volle Vorschau.
