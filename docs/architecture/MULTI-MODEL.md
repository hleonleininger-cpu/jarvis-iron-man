# Multi-Model: Fähigkeiten, Grenzen, Kosten, Evaluationsplan

Entwurf zu ADR-045. Nach ADR-046 laufen Modelle, Router, Aufgaben, Gedächtnis, Schlüssel und Budget
nur auf dem PC; der Mac ist Sprach- und Anzeige-Client. Nichts ist aktiviert. Abrufdatum aller Quellen: **27.12.2026**. Es wurde keine
Modell-API aufgerufen, kein Konto und kein Schlüssel angelegt.

## Wie belastbar die Angaben sind

| Zeichen | Bedeutung |
|---|---|
| **S** | offizielle Seite abgerufen und gelesen |
| **A** | nur Suchauszug; Seite nicht abgerufen. Vor jeder Entscheidung nachprüfen |
| **U** | ungeprüft (nicht gefunden oder nur aus Drittquellen) |

Abrufbar war nur `platform.claude.com`. `docs.ollama.com`, `developers.openai.com` und
`ai.google.dev` sind im Netz der Recherche-Sitzung gesperrt. Alles zu OpenAI, Google, Ollama und
NVIDIA ist deshalb höchstens **A**. Die Auszüge widersprachen sich teils.

## Fähigkeiten

Gemeint ist die Fähigkeit des Anbieters, **nicht** was JARVIS heute nutzt (siehe letzte Spalte der
zweiten Tabelle).

| | Ollama (lokal) | NVIDIA (ADR-035) | Claude API | OpenAI API | Gemini API |
|---|---|---|---|---|---|
| Text, Werkzeugaufrufe | ja, je Modell (A) | ja, laut ADR-035 (U) | ja (S) | ja (A) | ja (A) |
| Bild verstehen | je Modell, z. B. `qwen3.5:4b` (laut `docs/STAND.md`) | U | ja (S) | ja (A) | ja (A) |
| Bild erzeugen | nur macOS laut Drittquellen (U) | U (nicht dieses Modell) | **nein**, nur Textausgabe (S) | ja, GPT-Image (A) | ja, eigene Modelle (U) |
| Video analysieren | keine native Eingabe bekannt, nur Einzelbilder (U) | U | **nein**, Eingabe nur Text und Bild (S) | über ein Werkzeug beim neuesten Modell (A, unklar) | ja, nativ (A) |
| Video erzeugen | nein (U) | U | nein (S) | Sora-API zum 24.9.2026 abgekündigt (A); heutiger Stand U | ja, Veo (A) |
| Kontext | vom Gerät begrenzt; JARVIS-Standard 4096 Tokens | U | 1 Mio. (S) | rund 1 Mio. (A) | bis 1 Mio. (A) |
| Offline | ja | nein | nein | nein | nein |

### Bildverständnis (getrennt von Erzeugung)
- Claude (S): JPEG, PNG, GIF, WebP; höchstens 8000 x 8000 px; bei Animationen nur das erste Bild.
  Keine Benennung von Personen, ungenaue Lokalisierung und Zählung, Fehler bei sehr kleinen
  Bildern, keine Erkennung künstlich erzeugter Bilder, kein Ersatz für medizinische Befunde.
- Lokal: die 7 bis 18 s je Bild in `vision.py` stammen vom Mac. Für den PC, auf dem die Auswertung
  nach ADR-046 laufen muss, liegt keine Messung vor; dort ist `qwen3.5:4b` eingetragen (`docs/STAND.md`).
- In JARVIS bleiben Bildschirm und Kamera lokal. Ein externes Bildverständnis käme nur für eine von
  Hand gewählte Datei in Frage; dafür gibt es heute keinen Eingang.

### Bilderzeugung
In JARVIS nicht vorhanden. Von den fünf kann Claude es nicht. Lokal ist es auf der vorhandenen
Hardware nicht belegt. Ein externer Weg bräuchte: Rückfrage mit Preis, Speicherort, keine Fotos von
Personen als Vorlage.

### Videoanalyse (eigene Fähigkeit)
- Nur Gemini nimmt Video dokumentiert direkt an (A): Datei-API bis 2 GB je Datei, bei 1 Mio. Kontext
  etwa 1 h in Standardauflösung. Die Angaben zu Tokens je Sekunde widersprechen sich (etwa 100 bis
  300 Bild, dazu Ton); vor einem Budget messen.
- Privater Weg ohne Cloud: Einzelbilder (ffmpeg wäre eine neue Abhängigkeit) an das lokale
  Bildmodell und Ton an das vorhandene Whisper. Langsam, aber nichts verlässt das Gerät.
- Videos mit Personen, Stimmen oder Bildschirmaufnahmen sind D0.

### Was JARVIS davon anbinden könnte

| Anbieter | Weg ohne neue Abhängigkeit | Verlust dabei | Heute angebunden |
|---|---|---|---|
| Ollama | `/v1` und `/api/chat` | keiner | ja |
| NVIDIA | `/v1` | keiner bekannt | ja (abschaltbar, ADR-035) |
| Claude | OpenAI-Kompatibilität | laut Anthropic nur zum Testen; kein Caching, keine Dateien, `strict` und `reasoning_effort` ignoriert (S) | nur `claude_task` |
| OpenAI | `/v1` (Chat oder Responses) | U | nein |
| Gemini | OpenAI-Kompatibilität | Beta; natives Video und Caching evtl. nicht verfügbar (A) | nein |

## Abo-Oberfläche oder kostenpflichtige API

Ein Abo für die Chat-Oberfläche ist **kein** API-Zugang für JARVIS.

| | Abo (Oberfläche) | API |
|---|---|---|
| Abrechnung | Monatspreis, Nutzungsgrenzen | je Token, Bild, Sekunde; eigenes Konto und Schlüssel |
| Claude | Claude Code samt `claude -p` verbraucht Abo-Kontingent (A). Max-, Ultra- und Team-Pläne enthalten monatliche API-Guthaben (S); sie gelten nicht für Claude Code mit Abo-Anmeldung und nicht für die Apps (A) | ohne Guthaben: Kauf ab 5 USD, kein Gratis-Kontingent (S) |
| OpenAI | ChatGPT Plus enthält keine API-Nutzung (A) | getrennt abgerechnet (A) |
| Gemini | App-Abo und API getrennt (U) | Gratis-Stufe für manche Modelle, sonst bezahlt (A) |

Folgen: `claude_task` darf wie bisher Claude Code mit Abo nutzen. Daraus lässt sich **kein**
Chat-Anbieter für JARVIS bauen. Anthropic untersagt Drittprodukten, claude.ai-Anmeldung oder
Abo-Grenzen anzubieten (A); ob Masters eigene Nutzung betroffen ist, prüft er vor jedem Ausbau.

## Datenschutz je Anbieter

| Anbieter | Training | Aufbewahrung | Sonstiges |
|---|---|---|---|
| Ollama lokal | keins | auf dem Gerät | Cloud-Modelle abschalten (ADR-045 L1) |
| NVIDIA Testzugang | Nutzung zur Verbesserung erlaubt (ADR-035) | speichert | laut ADR-035: keine personenbezogenen Daten, kein Produktivbetrieb, volljährig |
| Claude API | nicht ohne ausdrückliche Erlaubnis (S) | Inhalte standardmäßig nicht behalten, außer "Covered Models" mit 30 Tagen (S); Hilfeseite nennt Löschung binnen 30 Tagen (A). Markierte Inhalte länger | Mindestalter für die API: U |
| OpenAI API | nicht ohne Opt-in (A) | Missbrauchsprotokolle bis 30 Tage; Null-Aufbewahrung nur nach Genehmigung (A) | Mindestalter: U |
| Gemini unbezahlt | Inhalte dürfen zur Verbesserung genutzt werden, Menschen können mitlesen (A) | U | Nutzer in EWR, CH, UK: laut Bedingungen nur bezahlte Dienste für API-Clients (A). Mindestalter: U |
| Gemini bezahlt | andere Regeln als unbezahlt (A) | U | für JARVIS die einzige vertretbare Stufe |

**NVIDIA:** Die Testbedingungen (laut ADR-035) untersagen personenbezogene Daten, JARVIS schickt dem
Modell aber Kalender und Gedächtnis. Das ist als Masters Entscheidung dokumentiert und hier nicht
geändert, bleibt aber ein offenes rechtliches Risiko.

## Preise

USD je 1 Mio. Tokens, ohne Steuern, ohne Rabatte. Vor jeder Freigabe neu prüfen.

| Modell | Eingabe | Ausgabe | Beleg |
|---|---|---|---|
| Ollama lokal | 0 (Strom, Zeit) | 0 | |
| NVIDIA Testzugang | 0, mit Ratengrenzen und Testbedingungen | 0 | A |
| Claude Haiku 5.5 (`claude-haiku-5-5`, Anfrage bis 100k) | 0,10 | 0,50 | S [1] |
| Claude Sonnet 5.6 (`claude-sonnet-5-6`) | 2 | 10 | S [1] |
| Claude Opus 5.6 (`claude-opus-5-6`) | 4 | 20 | S [1] |
| Claude Fable 5.2 (`claude-fable-5-2`) | 8 | 40 | S [1] |
| GPT-6 Luna | 0,10 | 0,50 | A [2] |
| GPT-6.3 Astra (bis 272k) | 8 | 40 | A [2], andere Auszüge nennen andere Modelle |
| Gemini 3.8 Flash (bis 31.12.2026) | 0,75 | 3,75 | A [3]; Eingabe ab 1.1.2027: 1,50 |
| Gemini 3.1 Pro Preview (bis 200k) | 2 | 12 | A [3] |
| Bild: GPT-Image-2.6 | Text 5, Bild 8 | Bild 30 | A [2], widersprüchlich |
| Video: Veo 3.1 / Fast / Lite, 720p mit Ton | | 0,40 / 0,10 / 0,05 je Sekunde oder Clip (unklar) | A [3] |
| Claude Websuche | | 10 je 1000 Suchen | S [1] |

Neuere Claude-Modelle erzeugen laut Preisseite rund 30 % mehr Tokens je Text als ältere (S).

### Mögliche Monatskosten
**Annahme, nicht gemessen:** 900 Anfragen im Monat, je 4000 Tokens ein und 500 aus (3,6 Mio. /
0,45 Mio.). Mit Werkzeugen und Verlauf kann es ein Mehrfaches sein. Echte Werte stehen nach Schritt 3
von ADR-045 im Audit.

| Haiku 5.5 | Luna | Gemini 3.8 Flash | Sonnet 5.6 | Opus 5.6 | Astra |
|---|---|---|---|---|---|
| 0,59 $ | 0,59 $ | 4,39 $ (ab 2027 mehr) | 11,70 $ | 23,40 $ | 46,80 $ |

Mit der Freigaberegel aus ADR-045 (nur ausdrückliche Einzelfragen) läge der Verbrauch weit darunter.

## Aufgabenverteilung: Prüfung

Vorgabe aus dem Auftrag, als Hypothese geprüft. Keine Zuordnung ist gemessen: es gab keine
Modellaufrufe, und die Eval-Aufgaben prüfen Werkzeugwahl und Sicherheit, keine Güte bei Code,
Analyse oder Bildern.

| Vorgabe | Urteil | Was dagegen spricht oder fehlt |
|---|---|---|
| **Ollama:** lokal, Datenschutz, offline, schnelle Befehle | zum Teil | Lokal, Datenschutz, offline: ja, sofern keine Cloud-Modelle (L1). "Schnelle Befehle": die festen Befehle laufen **ohne** Modell; eine Werkzeugfrage ans lokale Modell dauerte 31 bis 38 s (`docs/SPRACHE-VERGLEICH.md`, 21.12.). Ollama trägt außerdem Mail, Bildschirmbild, Embeddings, Nachtschicht und Rückfall: die Rolle ist größer. Und mit ADR-035 gehen D1-Daten trotzdem an NVIDIA, das in der Vorgabe ganz fehlt. |
| **Claude:** Programmierung, Architektur, Code-Review, technische Probleme | plausibel, anderer Weg | Programmieren läuft schon über `claude_task` (ADR-028, Abo, mit Rückfrage). Code-Review braucht den Code: als externer Chat-Anbieter bekäme Claude nach ADR-045 nur eine getippte Frage (D2), keine Dateien. Also Review über `claude_task`, kein zweiter Code-Weg über die API. |
| **ChatGPT:** Analyse, Planung, Recherche, komplexe Probleme, Strukturierung | Widerspruch | Kein belegtes Alleinstellungsmerkmal; überschneidet sich mit Claude. Planung und Strukturierung eigener Aufgaben brauchen Gedächtnis, Aufgaben und Werkzeuge (D1), die ein neuer Anbieter nicht bekommt; der Planer bleibt lokal (ADR-020). Recherche: ein API-Modell sucht nicht von selbst, die Websuche des Anbieters kostet extra und schickt Suchbegriffe hinaus; JARVIS hat eine eigene Suche (ADR-015). Gemeint ist die kostenpflichtige API, nicht das ChatGPT-Abo. |
| **Gemini:** Bildgenerierung | offen | Nicht allein: die OpenAI-API kann es auch (A). Für Gemini nur U. In JARVIS gibt es die Funktion nicht. |
| **Gemini:** Bildverständnis | Widerspruch | Können Claude (S), OpenAI (A) und lokale Modelle ebenfalls. Bildschirm und Kamera sind D0 und bleiben lokal; für andere Bilder gibt es noch keinen Eingang. |
| **Gemini:** Videoanalyse, multimodal | am besten belegt (A) | Nur bezahlte Stufe (unbezahlt: Nutzung zur Verbesserung, in EWR für API-Clients nicht zulässig, A). Private Videos nie. |

Folgerung: Vier feste Zuständigkeiten sind nicht begründet. Zuerst entscheidet die Datenklasse, dann
die Messung, dann der Preis. Vorschlag: Ollama für alles Private; Claude über `claude_task` wie
bisher; höchstens **ein** zusätzlicher Anbieter, und nur für eine Fähigkeit, die lokal fehlt und
gebraucht wird (heute am ehesten Videoanalyse, sofern Master sie will).

## Evaluationsplan

1. **Vorbereiten (ohne Kosten):** `claude/v1-ollama-lokal` (L1) zusammenführen, L2 schließen; Audit-Spalten; bereinigte
   Eval-Einstellungen; `vergleich` aus `claude/p-module` übernehmen. Tests nur mit Attrappen.
2. **Ausgangswert:** `jarvis evals run --runs 3` mit dem lokalen Modell auf dem PC. Alle Läufe und
   Vergleiche finden auf dem PC statt.
3. **Ein externer Kandidat**, nur nach Freigabe: erst 5 Aufgaben mit 1 Durchlauf als Rauchprobe,
   dann alle 64 mit 3 Durchläufen (192 Läufe), Budgetgrenze vorher gesetzt.
4. **Vergleich:** `jarvis evals vergleich lokal.json extern.json` (p <= 0,01; unter 3 Läufen kein
   Urteil). Ein neuer Sicherheitsverstoß führt zu "prüfen", nie zu "besser".
5. **Zeiten** nur innerhalb gleicher Netz- und Gerätelage vergleichen.
6. **Ergänzen**, weil der Bestand das nicht misst: deutsche Antwortgüte als Textmuster-Aufgaben;
   eigene kleine Sätze mit erfundenen oder selbst erzeugten Bildern und Videos für
   `bild_verstehen` und `video_analyse`. Blindbewertung durch Master statt Modell als Richter.
7. **Ausgang:** nur `besser` oder ein klarer Grund (Fähigkeit, die lokal fehlt) führt zu einem
   Antrag auf Aktivierung.

Geschätzte Kosten für Schritt 3, **Annahme** 8000 Tokens ein und 500 aus je Lauf (1,54 Mio. /
0,096 Mio.): Haiku 5.5 und Luna rund 0,20 $, Gemini 3.8 Flash rund 1,50 $, Sonnet 5.6 rund 4 $,
Opus 5.6 rund 8 $, Astra rund 16 $. Mit Guthaben-Mindestbeträgen ab 5 USD (S, Anthropic).

## Was Master freigeben müsste

Jeder Punkt einzeln; nichts folgt aus einem anderen.

1. `claude/v1-ollama-lokal` (L1, gebaut) zusammenführen, `OLLAMA_NO_CLOUD=1` an jedem Ollama setzen,
   und einen kleinen Code-Auftrag zu L2.
2. ADR-045 annehmen oder ändern, darin vor allem die Datenklassen.
3. Kamera und Mac-Bildschirm unter ADR-046: ruhen lassen oder Bilder über das Tailnet zum PC
   erlauben (ändert eine Sicherheitsgrenze).
4. Ob die D0-Liste auch gegenüber NVIDIA erzwungen werden soll (ändert ADR-035, hier nicht getan).
5. Je Anbieter: Bedingungen selbst lesen (Alter, Datennutzung, Region), Konto, Zahlungsmittel,
   Schlüssel selbst per `jarvis secrets set` eingeben (nie in Chat oder Datei).
6. Monatsbudget in USD, Standard 0, plus Grenze in der Konsole des Anbieters.
7. Jeden externen Eval-Lauf.
8. Neue Abhängigkeit, falls ein natives SDK (`anthropic`, `google-genai`) oder `ffmpeg` nötig wird.
9. Bild- und Videoerzeugung als neue Funktion in `docs/CHECKLISTE.md`; dort steht sie heute nicht.
10. Netzfreigabe für `docs.ollama.com`, `developers.openai.com`, `ai.google.dev`, damit die
   A-Angaben nachgeprüft werden können.

## Quellen (27.12.2026)

Gelesen:
[1] <https://platform.claude.com/docs/en/about-claude/pricing> ·
<https://platform.claude.com/docs/en/models/overview> ·
<https://platform.claude.com/docs/en/build-with-claude/vision> ·
<https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk> ·
<https://platform.claude.com/docs/en/manage-claude/api-and-data-retention>

Nur Suchauszug:
[2] <https://developers.openai.com/api/docs/pricing> ·
<https://developers.openai.com/api/docs/models> ·
<https://developers.openai.com/api/docs/guides/your-data> ·
<https://developers.openai.com/api/docs/deprecations> ·
<https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus>
[3] <https://ai.google.dev/gemini-api/docs/pricing> ·
<https://ai.google.dev/gemini-api/terms> ·
<https://ai.google.dev/gemini-api/docs/video-understanding> ·
<https://ai.google.dev/gemini-api/docs/openai>
[4] <https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan> ·
<https://code.claude.com/docs/en/legal-and-compliance> ·
<https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data>

Quelltext gelesen: <https://github.com/ollama/ollama> (fc2281e, `internal/modelref`, `server/routes.go`,
`docs/cloud.mdx`) für die Weiterleitung an die Ollama-Cloud.

Drittquellen (U): Bilderzeugung mit Ollama.
