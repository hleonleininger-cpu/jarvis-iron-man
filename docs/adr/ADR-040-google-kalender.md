# ADR-040: Google-Kalender nur lesend über die Privatadresse

Status: angenommen (24.12.2026). Standard: aus, solange keine Adresse hinterlegt ist.

## Kontext
Master will auch seinen Google-Kalender sehen (M17.8). Googles eigene Schnittstelle braucht eine
Anmeldung mit Cloud-Projekt und in der Regel weitere Pakete. Zum Lesen reicht weniger: Google bietet
je Kalender eine "Privatadresse im iCal-Format" an.

## Entscheidung
- Der vorhandene Kalender-Server liest diese Adresse zusätzlich zu iCloud. Kein neues Werkzeug, kein
  neues Paket, kein Schreibweg. `list_events` liefert beide zusammen, Google-Termine tragen den
  Kalendernamen "Google" und keine Kennung, lassen sich also nicht ändern oder löschen.
- Die Adresse ist selbst das Geheimnis. Sie liegt nur im Schlüsselbund (`google_kalender`), und keine
  Meldung und kein Log enthält sie. Mehrere Kalender: Adressen mit Leerzeichen getrennt eingeben.
- Aufgerufen wird nur `https://calendar.google.com/calendar/ical/….ics`, alles andere wird abgelehnt.
- Serientermine löst `serien.py` selbst auf, weil die Datei nur die Regel enthält. Seltene Regeln
  (z. B. nach Kalenderwoche) werden nicht geraten, sondern in der Antwort als unsicher genannt.
- Fällt eine Seite aus, kommen die Termine der anderen mit einem Hinweis.
- Mit `--kalender NAME` wird weiter nur dieser eine iCloud-Kalender gelesen, Google dann nicht.

## Folgen
- Wer die Adresse kennt, kann den Kalender mitlesen. In den Google-Einstellungen lässt sie sich
  zurücksetzen; danach muss sie neu eingegeben werden.
- Nur mit Attrappen getestet, noch nie mit einem echten Google-Kalender. Die Auflösung der Serien
  wurde einmalig gegen python-dateutil verglichen (839 Zufallsregeln, keine Abweichung).
- Google kann die Datei verzögert aktualisieren; ein eben angelegter Termin fehlt dann noch.
