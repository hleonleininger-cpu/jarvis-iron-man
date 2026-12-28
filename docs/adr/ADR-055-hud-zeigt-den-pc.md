# ADR-055: Das HUD am Mac zeigt den PC-Core (ändert ADR-024)

**Status:** gebaut, **ausgeschaltet** (ohne Schlüsselbund-Eintrag `hud_pc`). Freigegeben: ADR-047,
Freigaben vom 28.12.2026 (Anzeige). An keinem Mac ausprobiert.

## Entscheidung
- Nur die Desktop-App am Mac. Gibt es den Eintrag `hud_pc` (`jarvis secrets set hud_pc`), spricht
  ihr Rust-Teil mit genau dieser einen Adresse, sonst wie bisher nur mit localhost.
- Adresse: nur `http://<Tailscale-IP>:<Port>`. Keine Namen (auch nicht `*.ts.net`), kein Pfad.
- Token: Eintrag `geraet_token` (ADR-050). Nur der Rust-Teil liest beides, mit
  `/usr/bin/security` (keine neue Abhängigkeit). Die Oberfläche sieht weder Adresse noch Token.
  Keine Umleitungen, kein System-Proxy.
- Vor jeder Anfrage wird geprüft, ob das System dorthin über eine Tailscale-Adresse ginge. Sonst
  geht nichts hinaus, und das HUD zeigt "Getrennt vom PC. Tailscale ist nicht verbunden."
- Eingetragen, aber kaputt (Adresse, Token, Zugriff): keine Anfrage, auch kein stiller Wechsel auf
  den eigenen Core; die Anzeige nennt den Grund. Einzige Ausnahme: Der Not-Aus geht ohne Token an
  den Core auf diesem Rechner und meldet trotzdem keinen Erfolg.
- Verbunden steht "PC verbunden", sonst immer "Getrennt vom PC. <Grund>".
- Der Not-Aus aus dem HUD gilt dem PC und zusätzlich (ohne Token) dem Core auf diesem Rechner.
- Fenster-Ereignisse des PCs verschieben das HUD am Mac nicht.

## Grenzen
- Die Prüfung des Wegs erkennt ein ausgeschaltetes Tailscale. Hat der Internet-Anschluss selbst
  eine Adresse aus 100.64.0.0/10 (Anbieter-NAT), greift sie nicht.
- Beim ersten Start fragt macOS, ob `security` die beiden Einträge lesen darf. "Immer erlauben"
  erlaubt das jedem Programm, das `security` unter deinem Benutzer aufruft.
- Einträge werden beim Start gelesen; nach einer Änderung das HUD neu starten.
- Bildschirm lesen und Vormachen gehen vom Mac aus nicht (der PC lehnt das Einschalten ab).
- Erinnerungen, die der PC an dieses HUD schickt, gelten dort als zugestellt (wie A15 aus ADR-046).
- Die Browser-Fassung (`npm run dev`) bleibt bei localhost.
