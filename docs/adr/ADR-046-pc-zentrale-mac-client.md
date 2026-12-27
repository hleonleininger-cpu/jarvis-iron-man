# ADR-046: Der PC ist Zentrale und Gehirn, der Mac ist Client

**Status:** angenommen (Master, 27.12.2026, verbindlich). Ersetzt ADR-032.

## Entscheidung
- Auf dem PC laufen alle zentralen Prozesse: Intelligenz, Agenten, KI-Orchestrierung,
  Aufgabenverarbeitung, Gedächtnis und Ausführung.
- Der Mac ist ausschließlich Sprach- und Anzeige-Client: Er nimmt Sprache an, spricht Antworten und
  zeigt das Gehirn (Holographic Core).
- Der Mac ist nicht die Zentrale und keine nötige Abhängigkeit für den Betrieb des PC.

## Stand im Code (vor der Prüfung)
Heute gilt noch der Aufbau nach ADR-032: Der Mac hat einen eigenen Core mit Modell und eigenen Daten
und schickt nur Einzelaufträge an den PC (`pcnode`). Die Entscheidung ist damit **noch nicht
umgesetzt**. Prüfung und Umstellungsplan folgen als Abschnitt in diesem Dokument.

## Folgen, die vor dem Umbau zu klären sind
- Ist der PC aus, hat der Mac als reiner Client keine Antworten.
- Bildschirm und Kamera gibt es heute nur am Gerät selbst (ADR-036, ADR-041). Ein Client, der den PC
  benutzt, gilt als anderes Gerät.
- Daten, die heute am Mac liegen, müssen zum PC. Nichts wird gelöscht.
Sicherheitsgrenzen ändern sich nur mit Masters ausdrücklicher Freigabe.
