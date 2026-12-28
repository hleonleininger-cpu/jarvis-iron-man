# ADR-057: Reisemodus am Mac (ADR-046 S6, Entscheidung 2)

**Status:** gebaut, **ausgeschaltet**. Freigegeben: ADR-047, Freigaben vom 28.12.2026. Nicht
freigegeben und nicht gebaut: ein Cloud-Modell im Reisemodus. Nur mit Attrappen geprüft, an keinem
Gerät. Der Abgleich steht in ADR-058.

## Entscheidung
- Der vorhandene Core am Mac ist der Reise-Core, mit denselben Speichern. `[reise] aktiv = true`
  (Vorgabe aus) erzwingt in den Einstellungen selbst, für jeden Weg:
  - kein Cloud-Modell (`[cloud]` gilt nicht, auch nicht `/cloud` oder als Hauptmodell);
  - `ollama_base_url`, `ollama_fallback_url` und `--ollama-url` eines Servers nur auf diesem
    Rechner, sonst Konfigurationsfehler;
  - nur die Werkzeug-Server aus `reise.server` (Vorgabe `notes`, `memory`, `projekte`, `system`);
    `forge` nie, weil es Claude Code startet. PC-Werkzeuge gibt es damit nicht.
  - `/health` meldet `reise`.
- Sprachclient: `[voice] reisemodus = true` (braucht `geraet_token`). Vor jeder Anfrage wird der PC
  kurz gefragt. Fehlt er, geht sie an den Core hier, **nur wenn** der `reise` meldet. Angesagt wird
  "Getrennt vom PC, Reisemodus." und später "Wieder mit dem PC verbunden."
- Das Geräte-Token geht nur an den PC und nur über eine Tailscale-Adresse (ohne Tailscale geht gar
  nichts hinaus), `api_token` nur an diesen Rechner. Dieselbe Prüfung vor jeder Anfrage gilt auch
  ohne Reisemodus für jeden Sender eines Geräte-Tokens (Sprachclient, `jarvis abgleich`, `pcnode`,
  Spiegel).
- Rückfragen werden dem Core beantwortet, der gefragt hat. Der Not-Aus geht an beide.
  Erinnerungen hört der Client immer nur von einem Core.

- HUD am Mac (mit `hud_pc`, ADR-055): Fehlt der PC und meldet der Core hier `reise`, zeigt es
  diesen und oben in jeder Ansicht "Getrennt, Reisemodus". Alle 10 s sieht es nach dem PC.

## Grenzen
- Das HUD sendet an den Core hier kein Token: Mit `require_api_token = true` bleibt es bei
  "Getrennt" (401).
- Eine im Reisemodus gestellte Rückfrage, die erst nach der Rückkehr zum PC im HUD beantwortet
  wird, kommt nicht an (das HUD meldet das); ausgeführt wird dann nichts.
- Ollama leitet ein umbenanntes Cloud-Modell weiter, ohne dass der Name es verrät. Am Mac deshalb
  `OLLAMA_NO_CLOUD=1` setzen.
- Werkzeuge, die ins Internet gehen (Wetter, Websuche), laufen nur, wenn du sie in `reise.server`
  einträgst. Cloud-Modelle sind sie nicht, Anfragen verlassen damit den Mac.
- Ein Wechsel mitten in einer Antwort gibt es nicht: sie endet mit "nicht erreichbar".
- Aktionen und Fotos (ADR-053, ADR-054) gibt es nur mit PC.
- Der Gesprächsverlauf beginnt beim Wechsel neu.
- Routinen und Meldungen des Mac-Core laufen wie konfiguriert, auch während der PC läuft.
