# Recherche: Was gute lokale Assistenten anders machen (M15.8)

Stand 14.12.2026. Aus dem Gedächtnis zusammengestellt und gegen den Ist-Stand von JARVIS geprüft;
keine Live-Quellen abgerufen. Quellen und Zahlen vor einer Entscheidung neu prüfen.

| Merkmal guter lokaler Assistenten | Status bei JARVIS | Begründung / Stelle |
|---|---|---|
| Wenige, klar beschriebene Werkzeuge pro Anfrage (kleine Modelle verlieren sich bei vielen) | umgesetzt | Werkzeugauswahl per Embedding plus Wortabgleich, Paare wie add_note/remember (ADR-020, `mcp_hub/select.py`) |
| Feste Befehle ohne Modell für Uhrzeit, Datum, Timer, offene Aufgaben | umgesetzt | `agent/befehle.py`; spart Sekunden und Fehler |
| Schneller Pfad für Routine (Heartbeat, Routinen ohne Modell) | umgesetzt | `heartbeat.py`, `routinen.py` |
| Kurze, direkte Systemanweisung, Aufträge vor Fragen | umgesetzt, weiter kürzen | `SYSTEM_PROMPT`; Ziel unter 15 s bleibt M15.7 |
| Rückfall auf zweites Modell bei Ausfall | umgesetzt | `FallbackModel`, `ollama_fallback_url` + `model_fallback` (M16.2) |
| Gedächtnis mit Embedding und Stichwortsuche, nur auf ausdrücklichen Wunsch | umgesetzt | ADR-019 |
| Bestätigung vor Schreiben, Vorschau, Nein bricht ab | umgesetzt | ADR-005, Policy-Klassen |
| Messbare Qualität (feste Aufgabenliste, Wiederholungen) | umgesetzt | ADR-007, `jarvis evals run`, `evals tempo` |
| Gespräch lokal, Daten verlassen den Rechner nicht | umgesetzt | ADR-003 (localhost/Tailnet) |
| Strukturierte Ausgabe erzwingen (Grammatik/JSON-Schema) für Werkzeugaufrufe | verworfen vorerst | Ollama-Schema-Modus bremst kleine Modelle und ändert den pydantic-ai-Ablauf; nur sinnvoll, wenn Evals nach Modellwechsel weiter an Argumenten scheitern |
| Spekulatives Dekodieren, Prompt-Cache, Modell dauerhaft geladen halten | teilweise | `keep_alive` des Servers genügt; Spekulatives Dekodieren bietet Ollama nicht an |
| Wake-Word und Streaming-Sprache | offen | Sprachclient (ADR-023) hat Push-to-talk; Wake-Word wäre neue Abhängigkeit, Rückfrage nötig |
| Großes Modell für schwere, kleines für leichte Fragen | umgesetzt | Router mit FAST/STRONG (ADR-020) |

Folgerung: Die tragenden Muster sind vorhanden. Der größte Hebel bleibt die Modellwahl am PC
(7b gegen 4b, siehe STAND.md, 14.12.) und kürzere Systemanweisungen, nicht neue Bausteine.
