# ADR-011: Zugangstoken für die API außerhalb von localhost

**Status:** akzeptiert

## Kontext
ADR-003 erlaubt die Bindung an eine Tailnet-Adresse und kündigt Authentifizierung mit dem ersten
Client an. Mit dem Web-Client (ADR-010) ist dieser Client da. Ohne Schutz könnte jedes Gerät im
Tailnet JARVIS bedienen, Kalender und Notion lesen und Termine bestätigen.

## Entscheidung
- `/v1/*` verlangt `Authorization: Bearer <token>`, sobald der Server nicht nur auf Loopback
  lauscht. `require_api_token = true|false` in `jarvis.toml` erzwingt bzw. erlaubt es abweichend.
  Seit 25.12.2026 gilt `false` nur noch mit `host` auf localhost; an einer Tailnet-Adresse lehnt die
  Konfiguration es ab.
- Das Token liegt im OS-Schlüsselbund (Secret `api_token`, ADR-006). `jarvis secrets generate
  api_token` erzeugt 256 Bit Zufall, legt sie ab und zeigt das Token einmal an.
- `jarvis serve` startet ohne Token nicht, wenn eines nötig ist, und nennt den Befehl.
- Vergleich in konstanter Zeit (`hmac.compare_digest`); Antwort 401 mit `WWW-Authenticate: Bearer`.
- Offen bleiben `/`, die statischen Dateien und `/health`: sie enthalten keine Nutzerdaten.

Ergänzung 17.12. (Masters Entscheidung): `phone_token = false` schaltet die Token-Pflicht für die
Handy-Adresse (`phone_host`) ab. Voreinstellung bleibt `true`. Folge: Jedes Gerät im Tailnet kann
JARVIS bedienen und Rückfragen selbst bestätigen. Nur mit einer Tailscale-Adresse erlaubt.

## Konsequenzen
- Auf localhost ändert sich nichts.
- Token-Wechsel: neu erzeugen, Server neu starten, im Browser einmal neu eingeben.
- Das Token steht im `localStorage` des Browsers; wer das Gerät entsperrt hat, hat Zugang. Für
  ein persönliches iPhone ist das vertretbar.
