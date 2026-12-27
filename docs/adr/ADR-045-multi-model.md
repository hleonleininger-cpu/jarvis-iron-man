# ADR-045: Mehrere Modelle (Ollama, NVIDIA, Claude, OpenAI, Gemini)

**Status:** Vorschlag (27.12.2026). Nichts davon ist gebaut oder aktiviert. ADR-003, ADR-021,
ADR-028 und ADR-035 bleiben unverändert. Fähigkeiten, Preise, Evaluationsplan und Freigaben:
`docs/architecture/MULTI-MODEL.md`.

Setzt **ADR-046** voraus (angenommen am 27.12., ersetzt ADR-032; liegt auf `claude/m14-team`, noch
nicht in diesem Zweig): Der PC ist Zentrale und Gehirn, der Mac nur Sprach- und Anzeige-Client.

## Kontext: was es wirklich gibt (Stand `claude/v1-kandidat`, b374f44)

| Weg | Code | Schnittstelle | Geht nach außen |
|---|---|---|---|
| Lokales Hauptmodell | `agent/service.py` `_ollama_model` | pydantic-ai `OpenAIChatModel` auf Ollama `/v1` | nein (siehe Lücke L1) |
| Zweites Ollama als Rückfall (ADR-032, durch ADR-046 überholt) | `build_service` | `FallbackModel` | eigenes Netz |
| Router schnell/stark (ADR-020) | `agent/router.py` | Länge und Werkzeugähnlichkeit, nur lokal | nein |
| Embeddings (Werkzeugauswahl, Gedächtnis) | `mcp_servers/memory/embed.py` | Ollama | nein |
| Cloud `/cloud` (ADR-021) | `_run_cloud` | `OpenAIChatModel`, ohne Werkzeuge und Verlauf, je Frage freigegeben | ja |
| Cloud-Hauptmodell (ADR-035) | `_choose_model`, `_cloud_model_factory` | dasselbe, mit Werkzeugen und Verlauf | ja (NVIDIA) |
| Bildschirm- und Kamerabild | `mcp_servers/screen/vision.py`, `camera/` | rohes Ollama `/api/chat`, nur Loopback | nein (siehe L1) |
| Bau-Auftrag (ADR-028) | `mcp_servers/forge` `claude_task` | Claude-Code-Unterprozess, kein Chat-Modell | ja (Anthropic) |
| Evals (ADR-007) | `evals/runner.py` | nimmt ein beliebiges pydantic-ai `Model`; CLI bietet nur Ollama | heute nein |
| Spracherkennung, Stimme | `jarvis_voice` | faster-whisper, Piper lokal | nein |

Nicht vorhanden: Bilderzeugung, Videoanalyse, Videoerzeugung, Bildanhang im Gespräch, Zugriff auf
die nativen APIs von Anthropic, OpenAI oder Google. Installiert sind `pydantic-ai-slim[openai,mcp]`
2.66.0 und `openai`; keine Pakete `anthropic` oder `google-genai`.

### Lücken, die heute schon bestehen
- **L1 (wichtig): Ollama-Cloud-Modelle umgehen die Netzgrenze.** Ollama kann Modelle mit den
  Endungen `:cloud` / `-cloud` über dieselbe lokale API bedienen und rechnet sie auf Servern des
  Anbieters (Quelle: nur Suchauszüge, `docs.ollama.com` war nicht abrufbar). Die Konfiguration
  prüft nur die Adresse, nicht den Modellnamen. Ein solcher Eintrag bei `model`, `model_fast`,
  `model_fallback`, `embed_model` oder `--bildmodell` würde ADR-003, die Mail-Regel aus ADR-035
  und "das Bild bleibt auf diesem Rechner" brechen. Empfehlung als eigener kleiner Auftrag: solche
  Namen in der Konfiguration ablehnen, dazu `OLLAMA_NO_CLOUD=1` an jedem Ollama.
- **L2:** `cloud.base_url` nimmt jede https-Adresse, und es gibt nur das eine Geheimnis
  `cloud_api_key`. Wer die Adresse ändert, schickt den NVIDIA-Schlüssel an den neuen Host, und die
  weite Freigabe aus ADR-035 ("alles außer Mail") gälte dort mit. Nur eine Projektregel
  verhindert das, nicht der Code.
- **L3:** Ein Eval mit externem Modell übernähme Wohnort, Anrede und Name aus den Einstellungen in
  die Systemanweisung (`run_once` kopiert die Settings).

## Entscheidung (Vorschlag)

### 0. Ort: alles auf dem PC (ADR-046)
| | PC | Mac |
|---|---|---|
| Router, Klassifizierung, Auswahl, Rückfall | ja | nein |
| Agenten, Plan, Aufgaben, Gedächtnis, Verlauf | ja | nein |
| Modelle (Ollama) und alle Aufrufe an externe Anbieter | ja | nein |
| Register, Schlüssel, Budget, Audit | ja | nein (nur das Zugangstoken zum PC) |
| Mikrofon, Spracherkennung, Sprachausgabe, HUD | wie bisher | ja |

- Der Mac schickt die Anfrage über das Tailnet an den PC-Core und zeigt oder spricht die Antwort.
  Er entscheidet nichts und hält keine Anbieterschlüssel.
- Es gibt **keinen Modell-Rückfall auf dem Mac**. `ollama_fallback_url` / `model_fallback` werden in
  dieser Aufstellung nicht gesetzt. Ist der PC aus, meldet der Mac das; er antwortet nicht selbst.
- Ein externer Anbieter ist kein Ersatz für einen ausgeschalteten PC: der Mac ruft ihn nicht an.
- Umgesetzt ist ADR-046 im Code noch nicht. Die Schritte aus "Folgen" setzen den Umbau nicht voraus,
  dürfen aber nichts Neues auf dem Mac-Core anlegen.
- **Offen (Master):** Die Kamera gibt es nur am Mac, und `vision.py` sendet Bilder nur an Loopback.
  Ein reiner Client kann Kamera- und Mac-Bildschirmbilder also nicht mehr auswerten. Entweder ruhen
  diese Funktionen, oder das Bild darf über das Tailnet zum PC. Letzteres ändert eine
  Sicherheitsgrenze und braucht ein ausdrückliches Ja; dieser Entwurf setzt es nicht voraus.
  Bild zum PC hieße weiterhin D0: nie zu einem externen Anbieter.

### 1. Abstraktion: die vorhandene, kein zweites System
Die Abstraktion ist pydantic-ai `Model` samt `FallbackModel`. Keine eigene Provider-Klasse, kein
Gateway-Dienst, kein LiteLLM. `_cloud_model_factory` wird verallgemeinert: Eingabe ist ein
Registereintrag, Ausgabe wie heute ein `Model | None`.
- Alle externen Anbieter zunächst über Chat Completions (`OpenAIChatModel`), ohne neue Pakete.
- Grenze: Anthropic nennt seine OpenAI-Kompatibilität ausdrücklich nicht produktionsreif (kein
  Prompt-Caching, keine PDF-Dateien, `strict` und `reasoning_effort` werden ignoriert). Googles
  Schicht ist laut Suchauszug Beta. Reicht das nach Messung nicht, ist das native Paket eine neue
  Abhängigkeit und braucht eigenes Ja.
- `[cloud]` bleibt wie es ist. Neue Anbieter bekommen eigene Einträge `[anbieter.<kennung>]` mit
  festem Host, eigenem Geheimnisnamen (`api_key_<kennung>`) und höchster Datenklasse. Sie können
  nie `main` sein; dafür bräuchte es ein neues ADR.
- `vision.py` bleibt der einzige Weg für Bildschirm und Kamera (zum Mac siehe Abschnitt 0). `claude_task` bleibt getrennt: ein
  Agent mit eigenem Arbeitsordner, kein Chat-Modell.

### 2. Fähigkeitsregister
Eine Datendatei im Repo, gelesen in `config`, genutzt von `agent`. Je Modell: Anbieter, Modell-ID,
`lokal|extern`, Text, Werkzeuge, Bildverständnis, Bilderzeugung, Videoanalyse, Videoerzeugung,
Kontext, Preis Eingabe/Ausgabe, Währung, Preisdatum, Quelle, Stand
`ungeprüft|dokumentiert|gemessen`. Regeln:
- Bildverständnis und Bilderzeugung sind getrennte Felder, Videoanalyse ebenso. Eine Fähigkeit
  folgt nie aus einer anderen oder aus dem Modellnamen.
- Fehlt eine Angabe, gilt "kann es nicht". Fehlt der Preis eines externen Modells, ist es gesperrt.
- Ausgewählt wird nur, was für die Aufgabenklasse `gemessen` ist. Preise älter als 90 Tage gelten
  als veraltet und werden gemeldet.
- Die Modell-ID ist fest, kein Alias wie "latest".

### 3. Datenklassen (vor jeder Fähigkeitsfrage)

| Klasse | Inhalt | Wohin |
|---|---|---|
| D0 | Mail; Schlüssel und Kennwörter; Zahlung und Bank; Gesundheitsangaben; Bildschirm, Ablage, Fenstertitel; Kamerabild und Scan; Mikrofonton und Stimmprobe; Apple-Notizen, -Erinnerungen, Kontakte; Angaben über Dritte oder Minderjährige; jedes Ergebnis mit `privat`; Audit-Log | nie nach außen |
| D1 | Kalender, Gedächtnis, Notizen, Aufgaben, Dateien, Verlauf | nur NVIDIA im Rahmen von ADR-035, sonst lokal |
| D2 | genau eine von Hand getippte Frage oder ein ausdrücklich gewählter Text | externer Anbieter nach Freigabe (Ablauf wie `/cloud`) |
| D3 | erfundene Testdaten (Eval-Attrappen) | externer Anbieter im freigegebenen Eval-Lauf |

- Die Klasse folgt aus der **Herkunft** (Werkzeug, Kanal, Verlauf), nicht aus einer Prüfung des
  Textes. Neue Anbieter werden wie `/cloud` gebaut: keine Werkzeuge, kein Verlauf, keine
  persönliche Systemanweisung. So gibt es keinen Weg für D1.
- D0 gegenüber NVIDIA: ADR-035 gilt unverändert. Es schützt Mail, Bildschirm, Ablage, Fenster und
  `privat`-Ergebnisse; die übrige D0-Liste ist dort nicht vollständig erzwungen (etwa
  Gesundheitsangaben in Gedächtnis oder Kalender). Ob das so bleibt, entscheidet Master.
- Die Mustererkennung `stays_local` ist eine zweite Sicherung, keine Garantie.

### 4. Aufgabenklassifizierung
Fest und lokal, ohne Modell als Richter: ausdrücklicher Befehl, Kanal, benötigte Fähigkeit,
vorhandener Anhang. Klassen: `gespräch`, `werkzeug`, `einfach`, `plan`, `code` (Bau-Auftrag),
`bild_verstehen`, `bild_erzeugen`, `video_analyse`. Der Router aus ADR-020 bleibt die Stufe
`einfach`/`gespräch`. Ein Cloud-Modell ordnet nie ein, sonst ist der Text schon draußen.

### 5. Auswahl
Filter in dieser Reihenfolge: Datenklasse, Fähigkeit, Messstand, Budget. Danach Vorrang: lokal,
dann das Hauptmodell nach ADR-035, dann nichts. Ein neuer externer Anbieter wird **nie
automatisch** gewählt, nur durch ausdrücklichen Befehl (z. B. `/frag claude <Frage>`) mit Anzeige
von Text, Anbieter, Modell und geschätzten Kosten. Per Stimme, nachts, in Plänen, bei Sub-Agenten,
Telegram und Discord gibt es das nicht.

### 6. Rückfall
- "Lokal" heißt das Ollama auf dem PC.
- Nur in Richtung gleich oder privater: extern nach lokal. Nie lokal nach extern, nie von einem
  externen Anbieter zu einem anderen.
- Fehlt lokal die Fähigkeit (z. B. Video), kommt eine klare Meldung statt eines Ersatzwegs.
- Auslöser wie heute: `ModelAPIError` und Zeitgrenze. Budget erschöpft ist kein Fehler des
  Anbieters: es wird vor dem Aufruf geprüft und gemeldet.
- Der Rückfall wird gesagt und protokolliert. Schreibende Werkzeuge fragen auch danach nach; vor
  dem Bau wird per Test belegt, dass ein Rückfall mitten im Lauf keinen Werkzeugaufruf wiederholt.

### 7. Protokoll ohne Inhalte
Das vorhandene Audit-Log des PC-Cores, keine zweite Ablage. Heute: Zeit, Kanal, Modell, Tokens gesamt, Status,
Werkzeug, Risiko, Entscheidung. Neue Spalten: `tokens_ein`, `tokens_aus`, `datenklasse`, `grund`
(feste Werte: `lokal`, `haupt`, `befehl`, `rueckfall`), `dauer_ms`. Sie gehen wie die
Werkzeugspalten nur dann in den Hash ein, wenn sie gesetzt sind, damit alte Ketten gültig bleiben
(mit Test). Nie: Frage, Antwort, Argumente, Dateinamen, Fehlertext des Anbieters.

### 8. Kosten und Tokens
- Kosten werden beim Anzeigen aus Audit-Tokens und Registerpreis berechnet, nicht gespeichert.
- `budget_monat` je externem Anbieter, Standard **0** (gesperrt). Vor dem Aufruf: Verbrauch des
  Monats plus Schätzung mit maximaler Antwortlänge; darüber wird nicht gesendet.
- Meldet ein Anbieter keine Nutzung, zählt die Schätzung. Zusätzlich harte Grenze bzw. Guthaben in
  der Konsole des Anbieters: die lokale Zählung ist keine Abrechnung.
- Bild und Video werden je Stück bzw. Sekunde gerechnet, nicht in Text-Tokens; jeder Auftrag
  braucht eine Rückfrage mit Preis.

### 9. Bezug zum Eval-Vergleich
Kein Anbieter wird `gemessen` ohne `jarvis evals run` mit festem Bestand und
`jarvis evals vergleich` (ADR-044, liegt auf `claude/p-module`, noch nicht in diesem Zweig)
gegen das lokale Modell. Externe Läufe: ausdrücklicher Schalter, Budgetgrenze, bereinigte
Einstellungen (ohne Wohnort, Anrede, Name), nur Attrappen.

## Folgen
- Kein neues System, ohne Konfiguration ändert sich nichts.
- Neue Anbieter nützen zunächst wenig im Alltag: ohne Werkzeuge und Verlauf sind sie eine bessere
  Auskunft, kein besserer Assistent. Das ist der Preis der Datenschutzgrenze.
- Reihenfolge, je ein Auftrag: (1) L1, (2) L2, (3) Register und Audit-Spalten, (4) Eval mit
  externem Modell, (5) erst nach Messung ein Anbieter.

## Verworfen
- Aggregator-Dienste und Proxys (LiteLLM, OpenRouter, AI-Gateways): weitere Stelle, die alles
  sieht, neue Abhängigkeit oder neuer Anbieter.
- Ein Modell, das das Modell wählt: kostet, schwankt, sieht den Inhalt.
- Abo-Oberflächen (ChatGPT, claude.ai, Gemini-App) fernsteuern: Bedingungen, Bruchgefahr und kein
  Token-Nachweis.
- Automatischer Wechsel zum "besten" Cloud-Modell: widerspricht Kosten- und Datenschutzregeln.
