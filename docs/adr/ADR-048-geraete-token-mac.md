# ADR-048: Eigenes Geräte-Token für den Mac-Client, standardmäßig aus

**Überholt durch ADR-050** (`geraet_mac` und `mac_token` gibt es nicht mehr).

**Status:** gebaut als Schritt S2 aus ADR-046 (Kriterium 17, Befund A12). **Nicht eingeschaltet**;
das Einschalten braucht Masters Ja. Nur automatisch geprüft, an keinem Gerät. ADR-046 liegt auf
`claude/m14-team`.

## Entscheidung
- Eigener Schlüsselbund-Eintrag `geraet_mac`, getrennt von `api_token`. Kein neuer Speicher, keine
  neuen Befehle:
  - ausgeben und erneuern (am PC): `jarvis secrets generate geraet_mac` (zeigt es einmal);
  - eintragen (am Mac): `jarvis secrets set geraet_mac` (verdeckte Eingabe);
  - widerrufen (am PC): `jarvis secrets delete geraet_mac`.
- Am PC `mac_token = true`: Jede `/v1/*`-Anfrage eines anderen Geräts braucht `geraet_mac` oder
  `api_token`. Das gilt auch bei `phone_token = false`, sonst wäre ein Widerruf wirkungslos.
  Am Gerät selbst ändert sich nichts. Ist der Schlüsselbund nicht lesbar, gilt kein Geräte-Token.
- Am Mac `[voice] mac_token = true`: Der Sprachclient sendet `geraet_mac`, nie ersatzweise
  `api_token`.
- Widerruf und Erneuerung wirken ohne Neustart; ein offener Strom `/v1/events` endet spätestens
  beim nächsten Lebenszeichen (15 s).
- Das Geräte-Token gilt nur von einem anderen Gerät und nicht für die PC-Aktionen
  `/v1/hud/open` und `/v1/spotify/show` (dort weiter nur `api_token`). Es macht niemanden zum
  Gerät "am PC": Bildschirm, Kamera und freie Befehle bleiben gesperrt.
- Beide Schalter sind aus. Aus ist das Verhalten wie vorher.

## Grenzen und Risiken
- Vor dem Einschalten: Offene Frage 3 aus ADR-046. Mit `mac_token = true` braucht auch das iPhone
  ein Token, sein Not-Aus ohne Token kommt nicht mehr an.
- Ein Widerruf sperrt den Mac nur aus, wenn er das `api_token` des PC nicht kennt. Ist am Mac
  `pc_knoten` eingerichtet, liegt dort genau dieses Token; dann auch `api_token` wechseln.
- Das Token ist nicht kryptografisch an den Mac gebunden: Wer es kopiert, kann es von jedem
  Tailnet-Gerät nutzen. Ein Eintrag, also ein Gerät.
- Die Übertragung geschieht von Hand; das Terminal zeigt das Token einmal an.
- `/health` und die Web-Dateien bleiben ohne Token erreichbar (wie bisher).
- Eine bereits laufende Antwort wird nach dem Widerruf noch zu Ende geschickt.
- Telegram und Discord nutzen weiter `api_token`; laufen sie auf einem anderen Gerät als der Core,
  brauchen sie es wie bisher.
- Nur Sprachclient: Das HUD kann kein Token senden (A3).
