# ADR-062: Begrüßung nach der Klatsch-Geste

**Status:** gebaut, **ausgeschaltet**. Nur mit Attrappen geprüft, an keinem Gerät.

**Freigabe:** Wunsch des Nutzers, dem Umsetzer über den auftraggebenden Agenten weitergegeben,
nicht direkt geprüft. Beide Schalter sind deshalb aus, bis Master sie selbst setzt.

## Ablauf
Nach Doppelklatschen und "Hey Jarvis" (ADR-026) laufen Animation und Startlied wie bisher. Dann:

1. Das Lied läuft volle 10,0 s ab dem Tonbeginn, ohne Lied zählt die Geste (ADR-026, Takt)
   (`begruessung.ANIMATION_SECONDS`; muss zur Animation in `hud/` passen).
2. Es wird in vier Stufen etwa 3 s lang leiser und pausiert. Danach hat der Mac wieder die
   vorherige Spotify-Lautstärke.
3. Erst dann fragt JARVIS am Mac "Hey {anrede}, haben Sie gut geschlafen?" (`anrede` aus
   `jarvis.toml`) und hört 8 s ohne Weckwort zu.
4. Nach jeder Antwort: "{anrede}, lassen Sie uns erst in der Disziplin-App die Sachen eintragen,
   dann können wir loslegen." Bei "Nein" oder "schlecht" davor "Oh, das tut mir leid." Die
   Unterscheidung ist eine feste Wortliste, kein Modell.
5. Am PC geht die Seite `[heartbeat] disziplin_seite` auf.

Keine Antwort: still beenden. Mit Sprecherprüfung zählt nur Masters Stimme; eine fremde Stimme oder
ein Geräusch lässt die Frist weiterlaufen. "Stopp", "Not-Aus" (auch vom Core) und "Gute Nacht"
beenden den Ablauf jederzeit. Läuft nach den 10 s schon ein anderes Gespräch, entfällt er.

## Entscheidungen
- **Die Antwort bleibt am Mac:** lokale Erkennung, nie an den Core, nie an ein Cloud-Modell, nicht im
  Gesprächsverlauf, nicht im Audit oder Log.
- **Pause nur für das eigene Startlied:** `POST /v1/startmusik/pause`, ohne Parameter, gleiche
  Prüfung wie `/v1/startmusik`. Der Core tut nur etwas, wenn er selbst das Lied in den letzten 30 s
  gestartet hat (nicht: es lief schon), noch nicht angehalten hat und seitdem kein Not-Aus kam.
- **Ein Werkzeug, das nur dieses Lied kann:** `spotify_startlied_ausblenden`, ohne Argumente. Es
  fasst nur "Back in Black" von AC/DC an, das gerade auf `SPOTIFY_MAC_DEVICE` läuft; hat Master
  pausiert, ein anderes Lied gestartet oder das Gerät gewechselt, passiert nichts.
- **Lautstärke:** nur die des Spotify-Geräts, nie die Systemlautstärke des Mac (JARVIS bliebe sonst
  leise). Die vorherige kommt in einem `finally` nach der Pause zurück, bei Fehlern mit zwei
  weiteren Versuchen. Der Core lässt ein begonnenes Ausblenden auch bei Not-Aus oder Abbruch zu
  Ende laufen, damit nichts leise bleibt. Nimmt das Gerät keine Lautstärke, wird nur pausiert.
- **Wenige Aufrufe:** eine Abfrage (neu: `GET /me/player`), vier Stufen, eine Abfrage, Pause,
  Zurückstellen.
- **Keine neue Ausnahme von der Rückfrage:** das Werkzeug läuft nur, wenn es als `WRITE_LOCAL`
  eingetragen ist. Ohne Eintrag oder mit Rückfrage-Pflicht bleibt das Lied an.
- **App am PC:** der vorhandene Auftrag "Öffne <Seite>" über `pcnode` (wie "Öffne X am PC"). Keine
  neue Route und kein neues Recht. Ist der PC aus, sagt JARVIS das; gewartet wird höchstens 20 s,
  auf ein laufendes Aufwecken nicht.

## Schalter (alle Vorgabe aus oder leer)
| Wo | Eintrag | Wofür |
|---|---|---|
| Mac | `[voice] klatsch_start` | die Geste (vorhanden) |
| Mac | `[voice] klatsch_begruessung` | dieser Ablauf (neu) |
| Mac | `[heartbeat] disziplin_seite` | Name der Seite am PC (vorhanden) |
| Core, der spielt | `[startmusik] ohne_rueckfrage` | Startlied (vorhanden) |
| Core, der spielt | `[startmusik] pause_zur_begruessung` | die Pause (neu) |
| Core, der spielt | `spotify_startlied_ausblenden = "WRITE_LOCAL"` | das Werkzeug dafür (neu) |

"Core, der spielt" ist der PC, bei ausgeschaltetem PC der Mac. Dazu wie bisher: `pc_knoten` am Mac,
am PC die Seite im Server `seiten`, bei Geräte-Token das Recht `startmusik`.

## Grenzen
- Mit `barge_in = "voice"` beendet Hineinreden in die Frage die Begrüßung; das Gesagte zählt dann
  wie jede Unterbrechung als normale Anfrage.
- Meldet der Player keinen Tonbeginn, zählt die Annahme des Startbefehls.
- Wählt Master während der 3 s ein anderes Lied, wird es mit leiser; danach ist die Lautstärke
  wieder wie vorher, pausiert wird es nicht.
- Endet der Core-Prozess mitten im Ausblenden oder lehnt Spotify das Zurückstellen dreimal ab,
  bleibt der Mac leise (dann Status "fehler").
- "Stopp" während des Ausblendens beendet die Begrüßung; das Lied wird noch fertig angehalten.
- Ein Gerät mit dem Recht `startmusik` darf, mit eingeschalteter Pause, auch diese Route aufrufen.
- Die Antwort wird während oder kurz nach der Musik erkannt; wie gut, zeigt erst das Gerät.
- "Öffne <Seite>" erscheint am PC wie jeder Auftrag im Gesprächsverlauf der Sitzung `mac-zentrale`.
