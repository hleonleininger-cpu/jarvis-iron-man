# ADR-034: Spiegel — das PC-HUD zeigt, was der Mac-Core tut

**Status:** Vorschlag (Abstecher auf Masters Wunsch vom 20.12.2026, Variante A; der Architekt hat
Vorrang und prüft). Baut auf ADR-032, ADR-024, ADR-011 und ADR-003 auf.

## Kontext
Master spricht hauptsächlich am Mac, der Mac-Core ist die Steuerzentrale (ADR-032). Das "Gehirn"
(HUD) soll auf Mac und PC erscheinen, wenn er am Mac spricht. Befehle wie "Öffne Netflix" laufen
weiter im Core des Geräts, an dem er spricht (ADR-032). Das HUD darf nach ADR-024 nur mit
localhost sprechen und sendet kein Token; es direkt auf den Mac-Core zu richten würde beides
aufbrechen.

## Entscheidung
- Der PC-Core hat einen optionalen Hintergrundtask `PeerMirror` (`agent/spiegel.py`, `[spiegel]
  aktiv = true`, Standard aus). Er liest `GET /v1/events` des Mac-Cores (Adresse im Schlüsselbund,
  Eintrag `mac_spiegel`, nur privat/Tailnet; Token nur, wenn der Mac-Core eins verlangt) und gibt **nur** die Status-Arten
  `state`, `mic`, `level`, `thinking`, `heartbeat`, `view` an den eigenen Status-Bus weiter.
- Nie gespiegelt: Rückfragen (`confirm`), Erinnerungen, Werkzeugnamen, Texte. Felder bleiben die
  der Whitelist in `status.py`; Unerlaubtes oder zu Langes wird verworfen.
- Bricht die Verbindung ab, setzt der Spiegel Denken, Mikrofon und Zustand zurück ("WARTET"),
  damit nichts im HUD hängen bleibt, und verbindet sich mit Wartezeit 2 bis 30 s neu.
- Das HUD bleibt unverändert (localhost, kein Token). Es gibt keinen neuen Weg auf den PC oder
  Mac: der Mac-Core gibt seinen vorhandenen, tokengeschützten Strom heraus.
- Nur eine Richtung (Mac -> PC) einrichten, sonst spiegeln sich zwei Cores gegenseitig.

## Einrichten (braucht Masters Ja je Schritt, Token tippt Master selbst)
1. Mac: nichts nötig. Der Mac-Core hört laut MAC Arbeiter (20.12.) schon auf <Tailnet-Adresse>:8765
   (`phone_host`), und über die Tailnet-Adresse braucht der Strom kein Token (`phone_token = false`,
   Masters Entscheidung 17.12.). Verlangt er später eins, das Feld `token` des Eintrags ergänzen.
2. PC: `jarvis secrets set mac_spiegel` (Adresse `http://<Tailnet-Adresse>:8765`).
3. PC: `[spiegel] aktiv = true` in `jarvis.toml`, Core neu starten.

## Folgen
- Erreichbarkeit hängt von Tailscale ab; ohne Verbindung zeigt das PC-HUD nur PC-Aktivität.
- Kein gemeinsames Gedächtnis zwischen den Cores (wie ADR-032).
- Noch nicht am echten Mac geprüft; mit einem Test-Core als Quelle und mit Attrappen getestet.
