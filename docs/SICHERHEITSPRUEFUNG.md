# Sicherheitsprüfung (19.12.2026, PC, Zweig `claude/m14-team`)

Geprüft mit echten Aufrufen gegen den laufenden Core und Durchsicht des Codes, nicht nur aus der
Doku. Ich habe das Zugangstoken weder gelesen noch ausgegeben. Schweregrad: **hoch** (jetzt
handeln), **mittel**, **niedrig**, **in Ordnung**.

## Ergebnis auf einen Blick

| Bereich | Befund | Stufe | Stand |
|---|---|---|---|
| Zugang zum Core | `POST /v1/chat` ohne Token: 401. Core lauscht nur auf der Tailnet-Adresse, nicht auf localhost und nicht im Heimnetz (0.0.0.0 wird abgelehnt) | in Ordnung | geprüft |
| Selbstbeschreibung der API | `/docs` und `/openapi.json` waren ohne Token lesbar (13 Pfade sichtbar) | niedrig | **behoben**, Test `test_api_does_not_describe_itself_without_a_token` |
| `/health` | ohne Token erreichbar, nennt Version und Modellnamen | niedrig | bewusst offen (Gerätecheck), keine Nutzerdaten |
| Ollama im Tailnet | `tailscale serve` stellt Port 11434 ohne Anmeldung ins Tailnet (gewollt, ADR-032, damit der Mac das PC-Modell nutzt). Jedes Gerät in deinem Tailnet darf Modelle abfragen, laden und löschen | mittel | **offen**: Tailscale-Zugriffsregel, die 11434 nur dem MacBook erlaubt (in der Tailscale-Verwaltung, das ist deine Sache) |
| Tailnet-Geräte | gamepc, iphone, macbook, alle unter deinem Konto | in Ordnung | geprüft |
| Geheimnisse im Repository | Mustersuche über alle versionierten Dateien (Schlüssel, Token, private Schlüssel): keine Treffer. `jarvis.toml` und `jarvis.toml.bak-*` sind in `.gitignore` | in Ordnung | geprüft |
| Geheimnisse in Logs | Mustersuche (Bearer, Passwort, `api_token`, `sk-`) in allen Server-Logs: 0 Treffer | in Ordnung | geprüft |
| Audit | Tabelle hat nur Zeit, Kanal, Modell, Tokenzahl, Status, Werkzeug, Risikoklasse, Entscheidung und die Hash-Kette, keine Spalte für Inhalte | in Ordnung | geprüft |
| Dateizugriffe | Der Server `files` ist am PC nicht aktiv; sein Code löst Pfade auf (`resolve()`) und lehnt alles außerhalb der freigegebenen Ordner ab, Test gegen Symlinks vorhanden. `seiten.open_preview` nimmt nur achtstellige Auftragsnummern und `index.html` in deren Ordner | in Ordnung | Code und Tests |
| Webadressen | `seiten` lehnt nicht-http(s), Zugangsdaten in der Adresse, localhost und private Adressen ab (Test mit `javascript:`) | in Ordnung | Tests |
| Bau-Aufträge an Claude Code | Auftragstext und Projektcode gehen an Anthropic (Cloud, Ausnahme zu ADR-003, ADR-028). Die Rückfrage sagt das ausdrücklich. Erlaubt: lesen, bearbeiten, `git status`; kein Netz, kein Push | mittel (bewusst) | Rückfrage mit vollem Text vor jedem Auftrag |
| Hochladen | `claude_push` nur `jarvis/<Nummer>`, feste Refspec, nie `main`, nur mit Rückfrage und nicht per Stimme | in Ordnung | Tests gegen ein Remote; einmal echt benutzt (nach deinem Ja) |
| Läuferstart | `start.cmd` im Auftragsordner enthält die Mindest-Umgebung des Läufers (keine Zugangsdaten), Datei mit privaten Rechten | niedrig | dokumentiert |
| Testläufe und deine Daten | Ein Test schrieb die echte Not-Aus-Marke `~/.jarvis/not-aus`. Das hätte eine laufende Eingabefolge des Servers `input` abbrechen können | niedrig | **behoben**: `conftest.py` biegt die Marke in jedem Test auf einen Wegwerf-Ordner; mit den Not-Aus-Tests nachgeprüft, echte Marke unverändert |
| Tester und private Daten | Neu: `scripts/tester-core.ps1` und `.sh` starten einen eigenen Core mit eigenem Heimatverzeichnis, Port 8799, nur localhost, nur Wetter, Notizen und Systemstatus. Live geprüft: Daten landen im Testordner, deine Notizen blieben unverändert | in Ordnung | Test `test_tester_config_is_valid_local_and_harmless` |

## Was ich nicht prüfen konnte oder durfte
- Den Inhalt des Tokens und des Windows-Schlüsselbunds (bewusst nicht gelesen).
- Die Windows-Firewall-Regeln für Port 8765 und die Tailscale-Zugriffsregeln (Verwaltungsoberfläche).
- Einen Angriff von einem fremden Gerät im Tailnet: es gibt nur deine drei Geräte.
- Die Mac-Seite (MAC Arbeiter): gilt hier nur als ADR-032-Annahme.

## Empfehlungen (Reihenfolge)
1. Tailscale-Zugriffsregel (ACL): Port 11434 des PCs nur vom MacBook.
2. Test-Core nur mit `scripts/tester-core.*` an Fremde geben, nie den echten Core, nie das Token.
3. Bau-Aufträge nur für Projekte, deren Code du an Anthropic geben willst; die Rückfrage zeigt es.
