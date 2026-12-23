# ADR-036: Bildschirm lesen bleibt an, Master schaltet per Satz

Status: angenommen (Masters Entscheidung vom 23.12.2026). Ändert M4.8 in `docs/PLAN-M4.md`.

## Kontext
Der Bildschirm-Schalter war nach jedem Start aus, „an“ ging nur über Tray oder Strg+Alt+B, und
das HUD zeigte Schalter und Auge an. Master will, dass sein Assistent den Bildschirm immer lesen
darf, und ihn nur mit einem Satz ab- und wieder anschalten.

## Entscheidung
- Die letzte Wahl wird gemerkt (`<data_dir>/bildschirm-an`). Ohne Wahl bleibt er aus.
- „Bildschirm lesen an/aus“ (auch mit „Hey Ultron“ oder „Hey Jarvis“) schaltet ohne Modell.
  „An“ gilt nur aus Masters eigener Nachricht am selben Rechner (Sprache, Kommandozeile, HUD),
  nie vom Handy, aus der Nachtschicht, von einem Modell oder aus Fremdinhalt.
- Not-Aus schaltet weiterhin aus, auch über den Neustart hinaus.
- Das HUD zeigt nichts mehr zum Bildschirmlesen. Tray und Strg+Alt+B bleiben.

## Folgen
- Wer in Hörweite des Mikrofons spricht, kann den Schalter ebenfalls umlegen (solange die
  Stimmprüfung aus ist), und es gibt keine sichtbare Anzeige mehr, wenn gelesen wird.
- Unverändert: Gelesen wird nur auf eine Anfrage hin, nicht laufend. Die Sperrliste
  (Passwörter, Banking) gilt, Bildschirminhalt geht nie an ein Cloud-Modell, und jedes Lesen
  steht im Audit-Log (ohne Inhalt).
