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

## Nachtrag vom 24.12.2026: Bildschirm und Kamera nur am Gerät selbst
Auf dem Zweig `claude/pc-iphone-sperre`. Laut Zentrale hat Master „Am iPhone sperren“ gesagt; sein Ja
im PC-Chat steht noch aus, bis dahin kommt es nicht in den gemeinsamen Zweig.

- Anfragen von einem anderen Gerät (Handy, Mac, alles außer diesem Rechner selbst) bekommen weder
  `read_screen` und die übrigen Werkzeuge des Bildschirm-Servers noch Foto, Scan oder `read_controls`,
  auch nicht mit Rückfrage: Das Handy könnte sie selbst bestätigen. Der Hub prüft das auf allen drei
  Wegen (Modell, fester Befehl mit und ohne Rückfrage).
- `pilot_steps` und `run_steps` gehen von dort weiter („Schreib in den Editor am PC“), melden aber
  nicht mehr, was im Fenster steht.
- „Was hast du gesagt?“ und der gemeinsame Verlauf geben auf einem anderen Gerät nichts weiter, was
  auf dem Bildschirm oder vor der Kamera war. Gesperrt ist jede Runde einzeln, auch jede spätere
  Antwort am Rechner, die aus einer gesperrten Runde entstehen konnte. Die übrigen Runden bleiben.
  Die Markierung vererbt sich damit im Gespräch am Rechner von Runde zu Runde weiter, bis „/neu“ oder
  bis die Sitzung abläuft (sechs Stunden ohne Nutzung).
- Folge: Auch der Mac bekommt vom PC keine Fensterliste und keinen Bildschirminhalt mehr. Handy und Mac
  lassen sich am PC nicht sicher unterscheiden, beide kommen mit demselben Token.
- Rückfragen, die so etwas zeigen (Maus und Tastatur sowie jede Rückfrage aus genau der Anfrage, in
  der hingesehen wurde), gehen in `/v1/events` nur an den Rechner selbst, und nur dort zählt das Ja.
  Alle anderen erscheinen überall. Verlangt das Handy selbst Maus oder Tastatur, nennt die Vorschau
  nur, was es verlangt hat, nie den gefundenen Fenstertitel oder Elementnamen.
- Geändert am 26.12.2026 (Masters Entscheidung): Eine Rückfrage aus einer späteren Anfrage bleibt
  nicht mehr am Rechner, nur weil der Verlauf Gesehenes enthält. Restrisiko: Ihr Text kann am iPhone
  etwas nennen, das vorher auf dem Bildschirm war. Verlauf und „Was hast du gesagt?“ bleiben gesperrt.
- Offen: Was am Rechner nach dem Hinsehen gespeichert wird (Gedächtnis, Notizen, Journal, Termine,
  gescannte Blätter), trägt keine Herkunft und ist vom Handy aus lesbar.

## Nachtrag vom 25.12.2026: freie Befehle nur am Gerät selbst
Master hat laut Zentrale am 25.12. zugestimmt.

- `run_windows_command` und `run_mac_command` kann ein anderes Gerät weder auslösen noch bestätigen.
  Der Hub lehnt sie auf denselben drei Wegen ab wie Bildschirm und Kamera, auch wenn `jarvis.toml`
  sie ohne Rückfrage erlaubt. Eine am Rechner gestellte Rückfrage dazu erscheint nur dort.
- Ihre Ausgabe gilt wie Bildschirminhalt: Sie kann die Zwischenablage oder Fenstertitel enthalten und
  geht auch später nicht an ein anderes Gerät.
- Folge: Auch der Mac löst sie am PC nicht mehr aus. Normale Befehle wie Apps öffnen bleiben.
- Nicht gesperrt: `run_shortcut` startet nur Kurzbefehle, die Master selbst angelegt hat, und
  `claude_task` ist ein Bau-Auftrag. Beide laufen nur mit Rückfrage.
