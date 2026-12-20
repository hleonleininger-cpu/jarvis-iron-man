# JARVIS ausprobieren (für Tester)

JARVIS ist ein persönlicher, lokal laufender KI-Assistent: ein Python-Kern (FastAPI), ein lokales
Sprachmodell (Ollama), Werkzeuge als MCP-Server, eine Oberfläche (HUD) und ein Sprachclient. Alles
läuft auf dem eigenen Rechner oder im eigenen Tailscale-Netz, es gibt keine Cloud-Modelle.

Diese Datei sagt, was man sofort sehen kann, was man mit Hilfe von Master testen kann und was noch
nicht geht. Status je Funktion: **COMPLETE** (gebaut und getestet), **PARTIAL**, **NOT STARTED**,
**BLOCKED**, **PLANNED**.

## 1. Sofort sehen, ohne Core und ohne Konto: der Demo-Modus

Voraussetzung: Node.js 22 oder neuer.

```bash
cd hud
npm ci --ignore-scripts
npm run dev
```

Dann im Browser `http://127.0.0.1:5173/?demo` öffnen. Der Holographic Core spielt in einer
40-Sekunden-Schleife alle sechs Zustände durch:

| Zustand | Wann | Look |
|---|---|---|
| BEREIT | Leerlauf | ruhig atmender Kern, Cyan |
| HÖRT ZU | Mikrofon offen | helles Cyan, Kugel schlägt mit dem Pegel aus |
| DENKT | Modell rechnet | schnellere Ringe, Abtastlinie |
| FÜHRT AUS | ein Werkzeug läuft | Gold, schnelle Ringe, Abtastlinie |
| SPRICHT | Antwort wird vorgelesen | Kern pulsiert mit der Stimme |
| FEHLER | Werkzeug oder Chat schlägt fehl | Rot, kurzes Flackern |

Alle Daten im Demo-Modus sind erfunden und als Demo gekennzeichnet. Einstellungen (Zahnrad oben
rechts): Ansicht "nur das Gehirn" oder "alles" (Mission Control mit Aktivität, Gespräch, System,
Termine, Missionen), Farbschema Cyan/Gold oder Rot/Pink, Töne, Startanimation.

## 2. Eigener Test-Core (ohne Masters Daten)

Voraussetzungen: Python 3.12 mit `uv`, optional Ollama mit `qwen3.5:4b` für freie Fragen. Die festen
Befehle gehen auch ohne Modell.

```powershell
.\scripts\tester-core.ps1        # Windows
```

```bash
scripts/tester-core.sh            # macOS, Linux
```

Das startet einen eigenen Core auf `http://127.0.0.1:8799` in einem Wegwerf-Ordner: eigenes
Heimatverzeichnis, nur lokal erreichbar, kein Zugangstoken, nur Wetter, Notizen und Systemstatus
(`core/jarvis.tester.toml`). Er sieht nichts von Masters JARVIS: keine Konten, keine Mail, keine
Dateien, keine Bau-Aufträge, keinen Schlüsselbund. Im Browser öffnet die Web-Oberfläche unter dieser
Adresse. Per Konsole geht es in einem zweiten Fenster aus dem Testordner (dort liegt die
`jarvis.toml` mit Port 8799, Windows: `%TEMP%\jarvis-tester`, sonst `/tmp/jarvis-tester`), mit
demselben `HOME` bzw. `USERPROFILE` wie das Skript: `uv run --project <Repo>/core jarvis chat "Wie
viel Uhr ist es?"`. Aufräumen: Strg+C, Ordner löschen.

Der echte Core von Master verlangt ein Zugangstoken und bleibt Masters Sache. Wer einen eigenen
vollen Core aufbauen will: `docs/ANLEITUNG-TEST.md`, `docs/ANLEITUNG-HUD.md` und
`docs/ANLEITUNG-STIMME.md`.

## 3. Demo-Ablauf (5 Minuten, mit Master am Gerät)

1. HUD im Demo-Modus zeigen (Abschnitt 1), die sechs Zustände benennen.
2. Mit echtem Core: "Hey Jarvis" sagen, nach dem Wetter fragen (Antwort in ca. 2,5 s, ohne Modell).
3. "Nächstes Lied" oder "Pause" (Spotify), danach "Wie viel Uhr ist es?".
4. "Öffne Netflix" bzw. "Öffne die Schach-App": der Browser öffnet die Seite (Abschnitt 4).
5. "Schick eine Mail an mich: Test": JARVIS zeigt die Vorschau und fragt; mit "Nein" geschieht nichts.
   Gesendet wird nie ohne ausdrückliches Ja (zweite Rückfrage).
6. Not-Aus (Strg+.) zeigen.

## 4. Funktionen und Status

Stand siehe `docs/STAND.md` (Quelle der Wahrheit) und `docs/MISSION-12H.md` (Mission 18.12.2026).

| Funktion | Status | Anmerkung |
|---|---|---|
| Holographic Core mit sechs Zuständen (Demo und live) | COMPLETE | HUD-Tests, Typen, Lint, Build grün; Bildrate auf echter Hardware noch nicht gemessen |
| Mission Control (Aktivität, Gespräch, System, Termine, Missionen) | PARTIAL | Kontextansichten per Sprache ("analysiere meinen Computer") fehlen |
| Sprache: Wake Word, Push-to-Talk, Sprachausgabe | COMPLETE | PC und Mac mit "Hey Jarvis" von Master bestätigt |
| Lokale KI (Ollama, `qwen3.5:4b`), keine Cloud | COMPLETE | |
| Feste Befehle ohne Modell (Wetter, Uhrzeit, Timer, Musik, Notizen, Mail an mich) | COMPLETE | je mit Tests; Mail-Satz am Mac gemessen (3,2 s) |
| Rückfragen vor Schreiben, Senden, Löschen; Audit ohne Inhalte | COMPLETE | |
| Webseiten öffnen ("Öffne Netflix", "Öffne die Schach-App") | COMPLETE | am PC mit dem echten Core geprüft (Chrome, 9 s); öffnet nur, meldet sich nirgends an |
| Bilder zeigen, mehrere Tabs ("Such mir 5 Autos raus für 5.000 €") | COMPLETE | am PC geprüft (Bildersuche 9 s, 3 Tabs 10,6 s); Trefferqualität hängt an der Websuche; Bilder erscheinen in der Bildersuche des Browsers, nicht im HUD |
| Projekte kennen und verbessern ("Mach Euro-Wellness besser") | COMPLETE | am PC mit echtem Claude Code erlebt: Rückfrage mit vollem Auftragstext, Arbeit im eigenen Zweig (rund 2 Minuten, 15 Dateien), Hochladen nur auf Masters Wort (einmal getan, nie `main`); die Qualität der Änderungen prüft Master selbst |
| Webseite bauen mit Fragerunde ("Bau mir eine Webseite über meine Schule") | COMPLETE | 19.12. am PC als **Testlauf mit erfundenen Angaben** bis zur geöffneten Seite erlebt (8 Fragen, Recherche, Rückfrage, Bau in 86 s, Chrome, Handy-Ansicht); mit echten Schuldaten noch nicht |
| Vorschau der gebauten Seite ("Zeig mir die Vorschau") | COMPLETE | 19.12. live: Chrome zeigt die gebaute Testseite; Seiten, die erst gebaut werden müssen (z. B. Vite), meldet er ehrlich als "braucht erst einen Build" |
| Funktionsübersicht mit Beleg und Lücke je Funktion | COMPLETE | `docs/FUNKTIONSSTATUS.md`; Sicherheit: `docs/SICHERHEITSPRUEFUNG.md` |
| Mehrere spezialisierte Agenten | PLANNED | M14 |
| Smartphone-App | PARTIAL | iPhone-App mit Sprechtaste, ntfy-Push |
| Bildschirmverständnis | PARTIAL | Bildschirm lesen, Foto lesen (OCR) |
| Echte Telefonanrufe | NOT STARTED | |

## 5. Bekannte Einschränkungen

- Das Sprachmodell ist klein (4 Milliarden Parameter): freie Antworten sind weniger zuverlässig als
  bei großen Modellen, deshalb gibt es feste Befehle für das Häufige.
- JARVIS öffnet Seiten nur; Anmelden, Kaufen und Absenden macht er nie selbst.
- Zeitgesteuerte Funktionen (Wecken des PCs) brauchen einen laufenden PC.
- Der Mac kann den PC nicht wecken; der PC muss laufen, damit alles erreichbar ist.

## 6. Feedback

Feedback bitte an Master direkt oder als Issue im GitHub-Repository `jarvis-iron-man`. Bitte keine
Zugangsdaten, Tokens oder private Daten in Berichte schreiben.
