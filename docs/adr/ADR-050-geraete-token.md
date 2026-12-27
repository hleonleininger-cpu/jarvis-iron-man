# ADR-050: Geräte-Token je Gerät (ADR-047 Abschnitt 1, S2)

**Status:** gebaut, **ausgeschaltet**. Master hat den Bau freigegeben (ADR-047, Freigaben vom
27.12.2026, Fragen 1 und 2); eingeschaltet wird am Gerät durch Master. Nur automatisch geprüft.
Ersetzt ADR-048. ADR-046 und ADR-047 liegen auf `claude/m14-team`.

## Entscheidung
- Der S2-Stand (`geraet_mac` im Schlüsselbund des PC, `mac_token`) ist in dieses System überführt
  und entfernt. Es gibt nur eines. Er war nie eingeschaltet, umzuziehen ist nichts.
- Am PC: `<data_dir>/geraete.json` (Kennung, Name, SHA-256 des Geheimnisses, Rechte, angelegt am),
  Rechte 0600, atomar geschrieben. Die Rechte stehen dort, nicht in `jarvis.toml` (offener Punkt aus
  ADR-047). "Zuletzt gesehen" steht in `geraete-gesehen.json`, die nur der Server schreibt: so kann
  er nie einen Widerruf mit altem Stand überschreiben.
- Verwaltung nur auf der Kommandozeile: `jarvis geraete neu|erneuern|widerrufen|recht|liste`.
  Kein HTTP-Weg.
- Schalter `[geraete] aktiv`, Vorgabe aus. An: von außen zählt für jedes `/v1/*` nur ein
  Geräte-Token, `api_token` nur noch auf dem Rechner selbst. `aktiv` mit `phone_token = false`
  ist ein Konfigurationsfehler. `/health` und die Web-Dateien bleiben offen.
- Rechte, Vorgabe keine: `aktionen`, `kamerabild`, `ton`, dazu `pc_anzeige` für `/v1/hud/open` und
  `/v1/spotify/show`. Letzteres steht nicht in ADR-047: Heute braucht `pcnode` dafür das
  `api_token`, das von außen nicht mehr gilt. Ein eigenes Recht ist enger, als jedem Gerät diese
  Aktionen zu geben.
- Ein Token macht nie "am Gerät". Nach 10 Fehlversuchen in 5 Minuten 429 für 5 Minuten; ein
  gültiges Token geht trotzdem. Audit: höchstens ein `geraet_abgelehnt` je Gegenstelle und Fenster,
  und `geraet_<name>` je Anfrage an `/v1/chat` und `/v1/ask`.
- Am Client: `[voice] geraet_token = true` sendet den Eintrag `geraet_token`, nur an diesen Rechner
  oder ins Tailnet (sonst Konfigurationsfehler), ohne Umleitungen. `pcnode` sendet ein
  Geräte-Token (erkennbar am Punkt) ebenfalls nur dorthin.

## Grenzen
- Das Token ist nicht kryptografisch an ein Gerät gebunden; wer es kopiert, kann es benutzen.
- Verschlüsselung ist allein das Tailnet (WireGuard); darin läuft HTTP.
- Telegram und Discord nutzen weiter `api_token`; laufen sie auf einem anderen Rechner als der Core,
  kommen sie bei eingeschaltetem `[geraete]` nicht mehr durch.
- Die Sperre nach Fehlversuchen lebt nur im Arbeitsspeicher.
- Das HUD am Mac kann weiter kein Token senden (ADR-024 unverändert).
