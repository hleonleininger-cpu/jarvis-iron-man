# ADR-028: Bau-Aufträge an Claude Code (M10.4)

**Status:** vorgeschlagen (Master entscheidet). Berührt ADR-003 ("keine Cloud-Modelle") und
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
- Claude Code läuft nicht-interaktiv mit einer festen Werkzeugliste (lesen, schreiben, lokal
  committen, je Projekt eingetragene Test-Befehle). Gesperrt: Push, Web, curl, wget.
- Nach dem Lauf prüft Master das Ergebnis; Push und Veröffentlichung (z. B. Vercel) macht er selbst.
- Zeitgrenze eine Stunde; `claude_stop` bricht ab. Audit: Werkzeugname und Klasse, nie der Text.
- Nachtschicht, Routinen und Heartbeat dürfen `claude_task` nie auslösen (Server `forge` steht
  nicht in `nachtschicht.server`).

## Folgen
- Das ist die einzige Stelle, an der Code oder Auftragstext absichtlich in die Cloud geht.
  Wird die Ausnahme abgelehnt, lassen sich die drei Werkzeuge ersatzlos entfernen.
- Der Modelltext des Auftrags kann Inhalte aus dem Gespräch enthalten. Deshalb die volle Vorschau.
