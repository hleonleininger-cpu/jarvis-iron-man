# ADR-051: Aufgabe läuft ohne Client höchstens 10 Minuten weiter (ADR-047 Abschnitt 5, S4a)

**Status:** gebaut, **ausgeschaltet** (`aufgabe_ohne_client = false`). Freigegeben: ADR-047,
Freigaben vom 27.12.2026, Frage 3. Geprüft mit echtem Server auf localhost und echtem Abbruch,
Modell als Attrappe; an keinem Gerät.

## Entscheidung
- An: Eine Anfrage an `/v1/chat` mit `request_id` läuft weiter, wenn die Verbindung abreißt. Ohne
  Zuhörer endet sie nach 10 Minuten; höchstens 3 laufen ohne Zuhörer.
- Dieselbe Nummer vom selben Gerät startet keinen zweiten Lauf, sondern liefert die Antwort von
  vorn (Stand oder Ergebnis, 10 Minuten lang). Ein anderes Gerät bekommt nur den festen Satz aus
  ADR-049. Erledigte Rückfragen werden beim Nachlesen nicht neu gestellt.
- "Stopp" ist `POST /v1/chat/{nummer}/abbrechen`, nur für die eigene Aufgabe. Der Not-Aus beendet
  alle, auch ohne Zuhörer. Endet der Server, endet der Lauf; wiederholt wird nichts.
- Rückfragen ändern sich nicht: ohne Antwort gilt nach Ablauf Nein.
- Clients: Sprache, Telegram, Discord und Web-Oberfläche schicken je Nachricht eine neue Nummer,
  auch bei ausgeschaltetem Schalter. Wer den Strom absichtlich schließt ("Stopp", Schlafen,
  Unterbrechen, Beenden des Programms), ruft `abbrechen` auf; bei Netzfehlern nicht.

## Grenzen
- Kein Client holt nach einem Abbruch von selbst das Ergebnis ab; wer dieselbe Nummer noch einmal
  schickt, bekommt es. Der Sprachclient sagt wie bisher, dass der Kern nicht erreichbar ist.
- Das HUD (nur am PC) und iPhone-Kurzbefehle schicken keine Nummer: Für sie ändert sich nichts.
- `/v1/ask` lief schon immer zu Ende, wenn der Aufrufer trennt; daran ändert sich nichts, die
  10-Minuten-Grenze gilt dort nicht.
- Läuft eine Aufgabe ohne Zuhörer, warten neue Anfragen dahinter (eine zur selben Zeit).
- Was schon ohne Rückfrage erlaubt ist (`WRITE_LOCAL`), geschieht auch ohne Zuhörer.
