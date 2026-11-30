# ADR-025: Bestätigung per Stimme je Werkzeug, auch für Unumkehrbares

**Status:** akzeptiert (Masters Entscheidung vom 29.11., Bau freigegeben am 30.11.).
Plan: `docs/PLAN-M4.md`, Abschnitt 7, Punkt 2. Ändert ADR-023.

## Kontext
Nach ADR-023 durfte per Stimme nur eine Rückfrage der Klasse WRITE_REVERSIBLE bestätigt werden.
Master will auch Herunterfahren, Neustart und später Eingabefolgen (M4.7) per Stimme bestätigen.
Das schwächt die Sicherheit: die Sprecherprüfung (M2.9) schützt nicht gegen Aufnahmen, und ein
Modell, das fremden Text gelesen hat (Webseite, Datei, Bildschirm), kann eine schädliche Aktion
vorschlagen, die dann nur noch ein gesprochenes Ja braucht.

## Entscheidung
- **Das Werkzeug entscheidet, nicht nur die Klasse.** Neue Marke je Server in `jarvis.toml`:
  `voice_confirm = { werkzeug = true|false }`. Ohne Eintrag gilt ADR-023 (nur WRITE_REVERSIBLE).
  `true` erlaubt die Stimme auch für IRREVERSIBLE, `false` verbietet sie auch für
  WRITE_REVERSIBLE. Nur deklarierte Werkzeuge dürfen dort stehen.
- **Der Core legt fest, der Sprachclient folgt.** Der Hub berechnet beim Anlegen der Rückfrage
  `voice_allowed` (Feld in `ConfirmRequest`, im SSE-Ereignis `confirm`). `/v1/confirm` prüft ein
  Ja per Stimme selbst: `voice_allowed` muss wahr sein, bei IRREVERSIBLE muss die Phrase
  "ausfuehren" mitkommen, und das Ja muss innerhalb von 45 Sekunden nach dem Anlegen kommen
  (`VOICE_CONFIRM_SECONDS`, Vorlesen plus Hörfenster). Ein Nein geht immer.
- **Eigene Phrase für Unumkehrbares:** "Ja, ausführen" (`Command.EXECUTE`). "Ja, bestätigt"
  reicht dafür nicht. Der Sprachclient sagt die Phrase nach der Vorschau an.
- **Fremdinhalt:** Server mit `fremdinhalt = true` (Websuche, Dateien, später Bildschirm und
  Zwischenablage) markieren die laufende Anfrage, sobald sie ein Ergebnis geliefert haben. Danach
  ist `voice_allowed` in dieser Anfrage immer falsch. Gespeichert wird das in einem
  `RequestGuard` je Anfrage (ein veränderliches Objekt im ContextVar, weil Werkzeuge in eigenen
  Tasks laufen).
- **Sprecherprüfung bleibt Pflicht:** wie bisher bestätigt der Sprachclient nur mit aktiver
  Sprecherprüfung per Stimme, und jede Äußerung muss sie bestehen.
- **Audit:** der Weg steht in der Entscheidung: `CONFIRMED` (Bildschirm) oder `CONFIRMED_VOICE`,
  nie ein Inhalt.

## Folgen
- Herunterfahren lässt sich per Stimme auslösen, wenn `voice_confirm` es erlaubt, die
  Sprecherprüfung an ist und kein Fremdinhalt im Spiel war. Bleibt ein Restrisiko durch
  Aufnahmen der eigenen Stimme; die Frist beim Herunterfahren (mindestens 30 s) und der Not-Aus
  mildern es.
- Ein älterer Core ohne das Feld `voice_allowed` funktioniert weiter: der Sprachclient fällt dann
  auf ADR-023 zurück.
- Noch nicht gebaut: das Vorlesen von Eingabefolgen in Worten (kommt mit M4.7) und die
  Regel, dass netzfähige Werkzeuge nach Fremdinhalt eine Rückfrage verlangen (Fremdinhalt-Regel,
  PLAN-M4 Abschnitt 2).
