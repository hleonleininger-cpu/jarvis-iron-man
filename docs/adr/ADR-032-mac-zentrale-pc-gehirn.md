# ADR-032: Der Mac ist die Steuerzentrale, der PC das Gehirn

**Status:** ersetzt durch ADR-046 (27.12.2026). Vorher angenommen (Master, 14.12.2026). Ersetzt die Zeile "der Mac ist die Zentrale" vom 12.12.
nur im Punkt Modell; die Zentrale bleibt der Mac. Baut auf M2.14 (`pcnode`) und ADR-003 auf.

## Kontext
Master spricht am Mac und bekommt dort die Antworten. Das MacBook Air hat 8 GB RAM; der PC hat 16 GB,
eine Radeon RX 570 (8 GB VRAM) und läuft mit Ollama zu 100 % auf der GPU. Messung 14.12. (gleiche
Aufgaben): `qwen3.5:4b` am PC 18,7 Tok/s, am Mac 16,3 Tok/s; `qwen2.5:7b` läuft nur am PC (20,8 Tok/s).

## Entscheidung
- **Mac (Steuerzentrale):** Mikrofon, Lautsprecher, HUD, Tastenkürzel, Core mit Gedächtnis, Audit,
  Policy und allen Schlüsselbund-Geheimnissen (Notion, Kalender, ntfy). Mac-Werkzeuge (Lautstärke,
  Fenster, Apps schließen, freie Befehle) laufen im Mac-Core.
- **PC (Gehirn):** das Sprachmodell (Ollama, per Tailnet) und der PC-Core mit den PC-Werkzeugen:
  Apps öffnen, Suchen, Downloads. Der Mac erreicht den PC-Core über den Server `pcnode` (M2.14).
- Es gibt keinen zweiten Weg auf den PC. Was der PC-Core ablehnt oder bestätigen lässt, passiert
  nicht; Rückfragen für PC-Aktionen bleiben am PC (M2.14).
- Das Modell am PC einzutragen ist eine Zeile in der Mac-`jarvis.toml` (`ollama_base_url` auf die
  Tailnet-IP des PCs). Das ändert nur Master. Ist der PC aus, fällt JARVIS nicht um: dann gilt
  das lokale Modell am Mac (Rückfall muss getestet werden, siehe M16.2).
- Alles nur Tailnet (ADR-003). Ollama am PC hört auf 127.0.0.1 und wird per `tailscale serve`
  ins Tailnet gestellt.

## Folgen
- Schnell ist der PC beim 4b-Modell nicht: der Gewinn liegt im 7b-Modell und im freien RAM am Mac.
- Zwei Core-Instanzen (Mac, PC) haben getrennte Daten. Es gibt kein gemeinsames Gedächtnis;
  PC-Aufträge sind Einzelaufträge ohne Verlauf.
- Fällt Tailscale aus, fehlen PC-Werkzeuge und das PC-Modell. Der Mac läuft mit seinem Modell weiter.
