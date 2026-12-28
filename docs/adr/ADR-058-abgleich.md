# ADR-058: Abgleich nach dem Reisemodus (ADR-046 S6)

**Status:** gebaut, **ausgeschaltet** (kein Gerät hat das Recht). Freigegeben: ADR-047, Freigaben
vom 28.12.2026. Nur mit Testdaten geprüft, an keinem Gerät.

Ergänzt durch ADR-061 (Konfliktverfahren): Konflikte und Regeln werden am PC entschieden.

## Entscheidung
- Kein Schema-Umbau (Befund A18). Die Speicher vergeben Nummern nie neu (`AUTOINCREMENT`). Der Mac
  merkt sich nach jedem gegengeprüften Lauf je Eintrag beide Nummern und Prüfsummen
  (`<data_dir>/abgleich-stand.json`, keine Inhalte). Das ist nur Buchführung des Abgleichs, kein
  zweiter Speicher. Daran ist neu, geändert und gelöscht je Seite erkennbar.
- Abgeglichen werden Aufgaben und Erinnerungen, Gedächtnis und Projekte. Ausgelöst von Hand am
  Mac: `jarvis abgleich` (Probelauf), dann `jarvis abgleich --ausfuehren`.
- Nur anfügen und ändern, **nie löschen**:
  - neu auf einer Seite: wird auf der anderen angefügt;
  - auf einer Seite geändert: die andere übernimmt es;
  - auf beiden geändert, oder gelöscht (ob gegen unverändert oder geändert): beide bleiben, wie
    sie sind, der Punkt wird bei jedem Lauf genannt (Nummern und Felder, nie Inhalte). Erledigt
    wird er von Hand: die Seiten gleich machen oder auch auf der anderen löschen.
- "Erledigt" und "zugestellt" zählen als Ja oder Nein, nicht nach Uhrzeit. Die Folgeaufgabe einer
  auf beiden Seiten erledigten Wiederholung wird an Text und Fälligkeit als dieselbe erkannt.
- Ohne gemerkten Stand (erster Lauf, verlorene Antwort) wird am Eintrag selbst erkannt, was schon
  beide haben; ein zweiter Lauf fügt nichts doppelt an.
- Netzweg: `GET`/`POST /v1/abgleich` am PC-Core, kein neuer Port. Nur mit `[geraete] aktiv`,
  Geräte-Token und dem **neuen Recht `abgleich`** (Vorgabe keins):
  `jarvis geraete recht mac abgleich an`. Der PC prüft jeden Wert und sichert vor jedem Schreiben
  `~/.jarvis` nach `<data_dir>/umzug/vorher/`; der Mac ebenso. Audit ohne Inhalte.

## Sicherheit
Gedächtnistexte werden nur in der Form angenommen, die `remember` erzeugt (eine Zeile, höchstens
1000 Zeichen), weil gemerkte Regeln in der Systemanweisung stehen. Der Inhalt selbst wird nicht
geprüft. Eine Regel vom Gerät wartet am PC auf eine Entscheidung im Terminal (ADR-061).
Mit dem Recht darf das Gerät alle Notizen, Gedächtnis- und Projekteinträge des PC lesen und
ergänzen oder ändern, ohne Rückfrage. Ein gestohlenes Token mit diesem Recht also auch; Widerruf
wie bei jedem Gerät. Deshalb eigenes Recht, das Master einzeln setzt.

## Grenzen
- Nicht abgeglichen: Gewohnheiten, Buchsätze, Akademie, Kunden, Vinted, Journal, Entwürfe,
  Verlauf. Sie bleiben, wo sie entstanden sind.
- Nicht selbsttätig beim Wiederverbinden.
- `--neu-beginnen` vergisst den Stand: was nur eine Seite hat (auch absichtlich Gelöschtes), bekommt
  danach auch die andere.
- Fällige Erinnerungen, die vor dem Abgleich am PC schon gemeldet wurden, kann der Mac im
  Reisemodus noch einmal sagen (und umgekehrt).
- Die Sicherungen unter `umzug/vorher/` werden nicht von selbst gelöscht.
- Rückweg: JARVIS beenden, `jarvis backup wiederherstellen <Datei> --ueberschreiben`, auf dem
  betroffenen Rechner; danach am Mac `abgleich-stand.json` beiseitelegen.
