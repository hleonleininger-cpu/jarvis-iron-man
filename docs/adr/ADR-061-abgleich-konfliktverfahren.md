# ADR-061: Konfliktverfahren des Abgleichs (ergänzt ADR-058)

**Status:** gebaut, weiter **ausgeschaltet** (kein Gerät hat das Recht `abgleich`). Nur mit
Testdaten geprüft, an keinem Gerät.

## Maßgeblich ist der PC
Bei einem Konflikt bleibt der PC, wie er ist, und auch der Mac behält seinen Stand. Die
Mac-Fassung wird zusätzlich am PC aufbewahrt, und dort wird entschieden. Nichts wird gelöscht.

## Verfahren
1. Am Mac: `jarvis abgleich`, dann `jarvis abgleich --ausfuehren`. Offene Punkte nennen Nummern und
   Felder, nie Inhalte.
2. Am PC: `jarvis abgleich --fassungen` zeigt jede Fassung mit dem jetzigen Eintrag (mit Inhalt,
   nur im Terminal).
3. Am PC, je Fassung (Kennung wie `notizen:3`):
   - `--uebernehmen notizen:3`: Die Fassung gilt. Der bisherige Stand bleibt als "früherer Stand"
     erhalten und lässt sich genauso zurückholen.
   - `--behalten notizen:3`: Der PC bleibt. Die Fassung bleibt aufbewahrt.
4. Am Mac noch einmal abgleichen. Bei "behalten" übernimmt der Mac den PC-Stand und hebt seinen
   eigenen als früheren Stand auf. Hat sich der PC nach der Entscheidung wieder geändert, gilt sie
   nicht mehr, und der Konflikt ist neu offen.

| Fall | Was der Abgleich selbst tut | Entscheidung |
|---|---|---|
| auf beiden Seiten geändert | nichts überschreiben, Mac-Fassung zum PC | am PC |
| am Mac geändert, am PC gelöscht (Aufgabe, Projekt) | Mac-Fassung zum PC | am PC: übernehmen legt neu an |
| am Mac geändert, am PC gelöscht (Gedächtnis) | nur melden | Vergessenes kommt nie zurück |
| gelöscht gegen unverändert, am PC geändert und am Mac gelöscht | nur melden | von Hand |
| neue Regel vom Mac, oder ein Eintrag wird zur Regel bzw. ist keine mehr | wartet als Fassung | am PC |
| nur eine Seite geändert (sonst) | übernehmen, alter Stand bleibt als Fassung | keine |

## Regeln im Gedächtnis
Gemerkte Regeln stehen in der Systemanweisung und wirken ohne Rückfrage. Deshalb setzt ein Gerät
am PC keine Regel mehr in Kraft oder außer Kraft. Das prüft der PC selbst, also auch gegenüber
einem alten Mac-Stand oder einem gestohlenen Token. Ist der PC-Core älter als diese Änderung,
schickt der Mac keine Regel. Vom PC zum Mac wandern Regeln wie bisher. Das ersetzt den Satz in
ADR-058, eine Regel vom Gerät gelte am PC ohne Rückfrage.

## Abbruch und gleichzeitige Läufe
- Nur ein schreibender Lauf zugleich (Sperre `<data_dir>/abgleich.sperre`, endet auch bei Absturz).
- Jeder neue Eintrag trägt, wie viele gleiche der Mac am Ziel sah. Kommt eine Anfrage verspätet oder
  doppelt an, wird nichts doppelt angelegt.
- Nach Verbindungsabbruch oder Fehler beim Schreiben: einfach noch einmal abgleichen.
- Ändert sich während des Laufs etwas, wird es nicht überschrieben (wie ADR-058).

## Ablage
Eine zusätzliche Tabelle `abgleich_fassungen` in `notizen`, `gedaechtnis` und `projekte.sqlite3`;
sie wird erst beim ersten Bedarf angelegt. Kein zweiter Speicher, keine geänderte Spalte, ältere
Stände übersehen sie. Die MCP-Server lesen sie nicht, das Modell also auch nicht. Gespeichert
werden nur die Vergleichsfelder. Text und Titel nur, solange es den Eintrag auf diesem Rechner
nicht gibt (neue Regel, am PC gelöscht); nach "übernehmen" werden sie dort entfernt. Am Netzweg
kommt kein Recht und kein Weg dazu: `GET` liefert zusätzlich Prüfsummen und Entscheidungen,
`POST` nimmt Fassungen an (gleich geprüft wie Einträge). Entscheiden geht nur im Terminal. Audit
ohne Inhalte.

## Grenzen
- "Vergiss das" erreicht den Text einer wartenden oder abgelehnten neuen Regel in den Fassungen
  nicht. Löscht man die Regel am PC und der Mac hat sie noch, meldet der Abgleich sie nur.
- Fassungen werden nie von selbst gelöscht. Wer das Token stiehlt, kann die Liste füllen.
- Entschieden wird je Fassung als Ganzes, nicht je Feld.
- Ging die Antwort eines Laufs verloren und wird ein dabei neu angelegter Eintrag danach auf einer
  Seite gelöscht, legt der nächste Lauf ihn dort wieder an. Verloren geht dabei nichts.
- Ging die Antwort verloren und ändert der Mac denselben Eintrag erneut, erscheint das als
  Konflikt, obwohl nur eine Seite geändert hat.
- Uhrzeiten von "erledigt" und "zugestellt" zählen nicht als Unterschied und werden nicht einzeln
  aufbewahrt.
- Nicht abgeglichene Daten (ADR-058) bleiben unberührt.
