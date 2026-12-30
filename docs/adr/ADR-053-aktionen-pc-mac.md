# ADR-053: Aktionen PC -> Mac (ADR-047 Abschnitt 3, S7)

**Status:** gebaut, **ausgeschaltet** (kein Recht am PC, leere Liste am Mac). Freigegeben: ADR-047,
Freigaben vom 27.12.2026, Fragen 4 und 5. Geprüft mit echtem Server und echtem Mac-Code gegen eine
Betriebssystem-Attrappe; an keinem Gerät.

## Entscheidung
- Vier Aktionen, fest im Code (`policy/fernaktionen.py`): `app`, `lautstaerke`, `medien`,
  `mitteilung`. Unbekannter Name, fremdes Feld oder Wert außerhalb der Grenzen: nichts.
- Der Mac öffnet `GET /v1/events?nur=aktionen` mit seinem Token (ein eigener Strom, damit eine
  Erinnerung, die gerade vorgelesen wird, keine Aktion aufhält) und meldet das Ergebnis an
  `POST /v1/aktion/{id}`. Der PC verbindet sich nie zum Mac, der Mac öffnet keinen Port.
- **Ausgelöst nur durch feste Befehle**, der ganze Satz muss passen und "am Mac" enthalten. Das
  Modell hat **kein** Werkzeug dafür. Damit ist "nie nach gelesenem Fremdinhalt" ohne weitere Regel
  erfüllt. Das ist enger als ADR-047, das eine Modell-Aktion mit Rückfrage vorsah: nicht gebaut.
- Nur am PC selbst (Stimme, HUD, Web) oder vom Gerät selbst (nur an sich). Nie Telegram, Discord,
  Nachtschicht, iPhone oder ein anderes Gerät.
- Ohne Rückfrage (`WRITE_LOCAL`, über die Policy). Jede Nummer läuft am Mac einmal, nach 30 s
  verfällt sie, nichts wird nachgeholt; der Not-Aus verwirft Offenes.
- Audit am PC und am Mac: Kanal, Aktion, Risikoklasse, Entscheidung, Ergebnis, am PC auch das
  Gerät. Nie Argumente oder Texte.

## Grenzen
- "Am Mac" wird nur abgefangen, wenn `[geraete]` an ist und ein Gerät das Recht hat (A6 sonst
  unverändert). Sätze ohne "am Mac" meinen weiter den PC.
- Braucht am Mac den laufenden Sprachclient.
- Die Mitteilung steht kurz als Argument von `osascript` in der Prozessliste des Mac.
- Bleibt die Verbindung beim Ausliefern hängen, kann der Mac eine Aktion noch bis zu 45 s später
  ausführen, während der PC schon "unklar" gemeldet hat. Wiederholt wird nichts.
- Jeder in Hörweite kann die vier Aktionen auslösen (so freigegeben).

## Nachtrag 29.12.2026: "am Mac" wurde als "am Markt" gehört
Am Gerät scheiterte "Öffne Safari am Mac" dreimal. Nachgestellt mit künstlicher Stimme und
`whisper-small` am PC: 0 von 20 Sätzen mit "am Mac" richtig, mit zwei Beispielsätzen im Worthinweis
20 von 20. In 23 Gegenproben blieb "am Markt" erhalten, ein Satz wurde schlechter gehört. Zusätzlich
zählt ein verhörtes "am Markt/Mack/Mark" als "am Mac", aber nur bei einer App mit einem Wort,
Lautstärke oder Medien, nie bei einer Mitteilung. Nicht am Gerät geprüft.

## Nachtrag 29.12.2026: lauter und leiser
Von Master freigegeben: `lautstaerke` nimmt statt `prozent` auch `richtung` (`lauter` oder `leiser`),
ein Schritt von 6 Punkten. Weiter nur mit "am Mac" im Satz und nur, wenn der Mac `lautstaerke`
erlaubt. Ein Mac mit altem Stand lehnt das unbekannte Feld ab. Nicht am Gerät geprüft.
