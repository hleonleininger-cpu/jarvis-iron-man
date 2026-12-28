# Eigene Geräte-Token einrichten (ADR-047, ADR-050)

Alles ist aus. Ohne diese Schritte ändert sich nichts. Alle Befehle im Ordner `core`, mit
`uv run` davor. "PC" ist der Rechner, auf dem der Core läuft.

**Vorher lesen:** Nach dem Einschalten braucht jedes andere Gerät ein eigenes Token, auch das
iPhone und sein Not-Aus. Alte Kurzbefehle ohne Token gehen dann nicht mehr. Verschlüsselt wird nur
durch Tailscale: Den Core-Port nie per `tailscale serve`, Funnel, SSH-Tunnel oder Portweiterleitung
auf das localhost des PCs legen, sonst gelten fremde Geräte als "am PC".

## 1. PC: Tokens ausgeben
    jarvis geraete neu iphone
    jarvis geraete neu mac
Jedes Token wird nur einmal angezeigt. Es gehört nicht in Dateien, Chats oder Screenshots.

## 2. iPhone eintragen
- Web-Oberfläche: öffnen, beim Fragen nach dem Zugangstoken das Token von `iphone` eingeben.
- Kurzbefehle: in jeder Aktion "Inhalte von URL abrufen" die Kopfzeile `Authorization` auf
  `Bearer <Token>` setzen (auch im Not-Aus und in den Meldungen).

## 3. Mac eintragen (Sprachclient als Client des PC)
In `jarvis.toml` am Mac:

    [voice]
    enabled = true
    core_url = "http://<Tailnet-Adresse des PC>:8765"
    geraet_token = true

Dann `jarvis secrets set geraet_token` und das Token von `mac` einfügen.

Nutzt der Mac zusätzlich `pcnode` (Aufträge an den PC): am PC `jarvis geraete neu pcnode` und
`jarvis geraete recht pcnode pc_anzeige an`, am Mac `jarvis secrets set pc_knoten` mit
Tailnet-Adresse und diesem Token.

## 4. PC: einschalten
In `jarvis.toml`: `host = "127.0.0.1"`, `phone_host = "<Tailnet-Adresse>"`, die Zeile
`phone_token = false` löschen und

    [geraete]
    aktiv = true

Core neu starten.

## 5. Prüfen
- iPhone und Mac antworten; `jarvis geraete liste` zeigt "zuletzt gesehen".
- Ein Aufruf vom iPhone ohne Token wird abgelehnt.

## Zusatz: Spracherkennung am PC (ADR-052)
1. PC: `jarvis geraete recht mac ton an`. Die Erkennung braucht am PC die Sprachpakete und das
   Modell (`jarvis voice setup`); Core neu starten.
2. Mac: unter `[voice]` `erkennung_am_pc = true` (`pre_roll_seconds` muss 0 sein).
3. Nur der Satz direkt nach "Hey Jarvis" geht zum PC. Antwortet der PC nicht, erkennt der Mac selbst.

## Zusatz: Aktionen am Mac (ADR-053)
1. PC: `jarvis geraete recht mac aktionen an`.
2. Mac, unter `[voice]` (der Mac entscheidet, was geht; leer = nichts):

       aktionen = ["app", "lautstaerke", "medien", "mitteilung"]
       aktion_apps = ["Safari", "Musik"]

3. Sprachclient neu starten. Dann am PC oder Mac zum Beispiel: "Öffne Safari am Mac", "Stell die
   Lautstärke am Mac auf 30", "Nächstes Lied am Mac", "Zeig am Mac die Mitteilung Essen ist fertig".
   Es geht ohne Rückfrage, also auch, wenn es jemand in Hörweite sagt.

## Zusatz: Foto vom Mac zum PC (ADR-054)
1. PC: `jarvis geraete recht mac kamerabild an`, und unter `[geraete]` ein lokales Bildmodell:
   `bildmodell = "qwen3-vl:4b"` (vorher `ollama pull`).
2. Mac, unter `[voice]`: `kamera_an_pc = true`. Server und Sprachclient neu starten.
3. Am Mac fragen: "Schau mal durch die Kamera". Am Mac erscheint ein Fenster; erst "Ja" nimmt das
   Foto auf. Ohne Klick binnen 30 Sekunden gilt "Nein".

## Zusatz: HUD am Mac zeigt den PC (ADR-055)
1. Schritte 1, 3 und 4 oben (Token `mac`, `[geraete] aktiv = true` am PC, `geraet_token` am Mac).
2. Mac: `jarvis secrets set hud_pc`, als Adresse `http://<Tailscale-IP des PC>:8765` (nur die IP,
   `tailscale ip -4` am PC).
3. HUD-App neu starten. Die Rückfrage von macOS zum Schlüsselbund bestätigen. Oben steht
   "PC verbunden" oder "Getrennt vom PC." mit dem Grund.
4. Zurück: `jarvis secrets delete hud_pc`, HUD neu starten.

## Zusatz: Reisemodus und Abgleich (ADR-057, ADR-058)
1. Mac, `jarvis.toml`: `ollama_base_url = "http://127.0.0.1:11434/v1"` (Modell am Mac; keine
   Adresse des PC), `[reise]` mit `aktiv = true`, unter `[voice]` `reisemodus = true`. Ollama mit
   `OLLAMA_NO_CLOUD=1` starten. Das lokale Modell vorher laden.
2. PC: `jarvis geraete recht mac abgleich an`.
3. Fehlt der PC, sagt JARVIS "Getrennt vom PC, Reisemodus".
4. Wieder zu Hause, am Mac: `jarvis abgleich`, die Meldung lesen, dann
   `jarvis abgleich --ausfuehren`. Konflikte und neue Regeln danach am PC entscheiden:
   `jarvis abgleich --fassungen`, dann `--uebernehmen <Kennung>` oder `--behalten <Kennung>`
   (ADR-061), am Mac noch einmal abgleichen.
5. Zurück: `[reise]` und `reisemodus` entfernen, am PC das Recht `abgleich` wieder `aus`.

Daten einmalig vom Mac zum PC bringen: ADR-056 (`jarvis umzug`).

## Zusatz: Erinnerung an die Disziplin-App (ADR-059)
Am PC (auf dem Core, mit dem der Sprachclient verbunden ist):
1. Neuen Stand holen. Auch auf jedem Gerät mit Sprachclient, sonst hört es die Erinnerung nicht.
2. `jarvis secrets set disziplin` (Adresse der Funktion `jarvis-heute` und ihr Geheimnis). Schon
   erledigt, wenn "Hausaufgaben" die App liest.
3. `jarvis.toml`: `[mcp_servers.disziplin]` wie in `jarvis.example.toml`; unter
   `[mcp_servers.disziplin.tools]` müssen `disziplin_heute = "READ"` und
   `disziplin_lesen = "READ"` stehen.
4. `jarvis.toml`:
   ```toml
   [heartbeat]
   aktiv = true
   disziplin_stunden = 2
   ```
   Steht `[heartbeat]` schon da, nur die Zeile `disziplin_stunden = 2` ergänzen.
5. Core und Sprachclient neu starten.
6. Prüfen: "Status" sagen. Die Zeile "Disziplin-App:" nennt das Offene oder den Grund, warum es
   fehlt. Die erste Erinnerung kommt nach spätestens 15 Minuten (`minuten`), nicht von 22 bis 7
   Uhr und nicht im Modus "stumm" oder Fokus.
7. Zurück: `disziplin_stunden = 0` oder Zeile löschen, Core neu starten.

## Verloren, gestohlen, zurück
- Sperren (wirkt sofort): `jarvis geraete widerrufen iphone`.
- Neues Token: `jarvis geraete erneuern iphone`.
- Alles wie vorher: `[geraete] aktiv = false`, Core neu starten.

## Rechte (Vorgabe: keine)
`jarvis geraete recht <name> <recht> an|aus`

| Recht | Erlaubt |
|---|---|
| `ton` | Sprachaufnahme nach dem Weckwort zum PC |
| `aktionen` | Der PC darf auf diesem Gerät freigegebene Aktionen ausführen |
| `kamerabild` | Ein Foto von diesem Gerät an den PC, je mit Rückfrage |
| `pc_anzeige` | HUD und Spotify am PC zeigen |
| `abgleich` | Notizen, Gedächtnis und Projekte des PC lesen und ergänzen |
