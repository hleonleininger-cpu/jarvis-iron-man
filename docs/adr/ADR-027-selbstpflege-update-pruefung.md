# ADR-027: Update-Prüfung als einzige Abfrage ins Internet in M13

**Status:** vorgeschlagen (Master entscheidet). Berührt ADR-003 und MASTERAUFTRAG Abschnitt 6.

## Kontext
M13.8 soll melden, wenn Python-Pakete oder Ollama-Modelle veraltet sind. Das geht nur mit einer
Abfrage bei PyPI (über `uv pip list --outdated`) und bei `registry.ollama.ai`. Beides liegt
außerhalb von localhost und Tailnet.

## Entscheidung
- Die Prüfung läuft nur auf Masters Befehl (`jarvis updates`), nie automatisch und nie durch das
  Modell oder ein Werkzeug.
- Es gehen nur Paket- und Modellnamen raus (Anfrage bei der Registry mit festem Host, Namen vorher
  gegen ein enges Muster geprüft). Keine Gesprächs-, Konto- oder Gerätedaten.
- Der Befehl installiert und lädt nichts. Aktualisieren bleibt Masters Entscheidung, danach
  `jarvis evals run` zum Vergleich (M13.5).
- Der Aufruf steht im Audit-Log (Name `updates_check`, Klasse READ, ohne Inhalte).
- Alle anderen Teile von M13 (Backup, Messverlauf, Fehleranalyse, Wächter, Wiederaufbau) bleiben
  lokal. Der Wiederaufbau lädt nur Ollama-Modelle, die in `jarvis.toml` stehen, auf Befehl.

## Folgen
- Eine automatische, wöchentliche Prüfung mit Meldung im HUD wäre möglich, ist aber nicht gebaut.
  Master kann sie später freigeben.
- Wird die Ausnahme abgelehnt, lässt sich `jarvis updates` ersatzlos entfernen.
