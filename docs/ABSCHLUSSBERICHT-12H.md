# Abschlussbericht der ersten Mission (18.12.2026 17:07 bis 19.12.2026)

Quelle der Wahrheit für den Stand bleibt `docs/STAND.md`; Fortschrittsprotokoll mit Uhrzeiten in
`docs/MISSION-12H.md`; Tester-Anleitung in `docs/DEMO.md`. Status: COMPLETE, PARTIAL, NOT STARTED,
BLOCKED, PLANNED. COMPLETE heißt hier: gebaut und getestet.

## 1. Ursprünglicher Projektzustand

Beim Start gab es einen laufenden JARVIS: Python-Kern (FastAPI) mit lokalem Modell (Ollama,
`qwen3.5:4b`), viele MCP-Werkzeug-Server, Sprachclient mit "Hey Jarvis" am PC und Mac, HUD
(React, three.js, Tauri), iPhone-App, Policy mit Rückfragen, Audit ohne Inhalte. Erster Voll-Lauf der Mission
(nach den ersten Korrekturen, 17:25): 1863 Tests bestanden. Es fehlten: ein vorzeigbares Design, Webseiten öffnen, Projekte per Sprache
verbessern, Webseiten per Sprache bauen.

## 2. Durchgeführte Änderungen (Commits auf `claude/m14-team`)

| Commit | Inhalt |
|---|---|
| 670e75a | "Schick eine Mail an mich" als fester Befehl, Sprachtest-Hänger behoben |
| facb777 | HUD: Holographic Core, sechs Zustände, Demo-Modus `?demo` |
| 6c33bf9 | Server `seiten` (Seiten öffnen, Bilder, mehrere Tabs), feste Befehle, `DEMO.md` |
| 9364a25 | `claude_push` (nur `jarvis/`-Zweig, nach Rückfrage), "Mach X besser", ADR-028 ergänzt |
| 0f9e077 | Webseite bauen per Sprache: Fragerunde, Recherche, Auftrag mit Rückfrage |
| 1373872 | Seiten am Mac über Standardbrowser, Browserfehler ohne Umweg über das Modell |
| 1a161e2 | Bau-Aufträge laufen unter Windows (Läufer startet außerhalb des Server-Jobs), Fehlerdatei |
| nach 1a161e2 (noch nicht committet, siehe 13) | Vorschau der gebauten Seite (`open_preview`, "Zeig mir die Vorschau") |

Wichtigster Fund: Bau-Aufträge am PC liefen nie. Der Läufer starb mit dem Werkzeug-Server, weil
dessen Windows-Job beim Schließen alle Kindprozesse beendet. Behoben und mit einem echten Auftrag
belegt (Euro-Wellness, 15 Dateien, rund 2 Minuten).

## 3. Neues Design

Holographic Core im HUD: Grafikkarten-Shader, Leuchtkern, Bogenringe, Skalenring, goldene Funken,
Abtastlinie; Cyan/Gold als Standard, Rot/Pink wählbar. Sechs Zustände: BEREIT, HÖRT ZU, DENKT,
FÜHRT AUS (Gold), SPRICHT, FEHLER (Rot). Demo-Modus `http://127.0.0.1:5173/?demo` spielt alle in einer
40-Sekunden-Schleife. HUD: 93 Tests, `tsc`, `eslint` und Build grün.

## 4. Fertige Funktionen (COMPLETE)

- Holographic Core mit sechs Zuständen (Demo und live); Bildrate nicht gemessen, siehe 9
- Sprache: Wake Word, Push-to-Talk, Sprachausgabe (PC und Mac von Master bestätigt)
- Lokale KI ohne Cloud (ADR-003)
- Feste Befehle ohne Modell (Wetter, Uhrzeit, Timer, Musik, Notizen, Mail an mich)
- Rückfragen vor Schreiben, Senden, Löschen; Audit ohne Inhalte
- Webseiten öffnen ("Öffne Netflix", "Öffne die Schach-App"), am PC live: 9 s
- Bilder zeigen und mehrere Tabs ("Such mir 3 Autos raus für 5.000 €"), am PC live: 9 s und 10,6 s
- Projekte verbessern ("Mach Euro-Wellness besser"): Rückfrage mit vollem Auftragstext, echter
  Claude-Code-Lauf, eigener Zweig; Hochladen nur auf Masters Wort (einmal, nie `main`)

## 5. Teilweise fertig (PARTIAL)

- Webseite bauen mit Fragerunde: 8 Fragen, Recherche und Auftrag laufen bis zur Bestätigung; der
  komplette Lauf mit echten Antworten ist nicht erlebt.
- Vorschau der gebauten Seite: gebaut und getestet; live nur der Fall "braucht erst einen Build"
  gesehen. Ein echtes Öffnen einer fertigen Seite im Browser habe ich nicht beobachtet.
- Mission Control: HUD hat Situationsfokus (Bestätigung, Aktivität, Termin, Ruhe); Ansichten per
  Sprache ("analysiere meinen Computer") brauchen ein Ereignis vom Server und fehlen.
- Computersteuerung, Vision (Bildschirm lesen, Foto-OCR), iPhone-App mit Sprechtaste, Proaktivität
  (Heartbeat, Briefing, Wächter), Hintergrundarbeit (Nachtschicht, Routinen).

## 6. Nicht begonnen

- Echte Telefonanrufe (NOT STARTED)
- Natürlichere Sprachantworten (Block 4): nur geprüft, nichts geändert. Die Mail-Antwort nennt
  die Entwurfs-ID; ob "Sende den Entwurf" ohne ID zuverlässig geht, ist nicht geprüft.
- Mehrere spezialisierte Agenten (PLANNED, M14)

## 7. Testergebnisse

- Core, letzter vollständiger Lauf (mit der Vorschau): **1897 bestanden, 25 übersprungen**
  (13 min 11 s). Davor, ohne Vorschau: 1894 bestanden.
- `ruff check`, `ruff format --check` und `pyright`: ohne Befund.
- HUD: 93 Tests, `tsc`, `eslint`, Build grün (Stand der HUD-Änderung, seitdem unverändert).
- Live am PC mit echtem Core: Seiten, Bilder, Tabs, "Mach Euro-Wellness besser" bis zur Rückfrage
  und mit Ja bis zum fertigen Ergebnis, "Zeig mir die Vorschau".
- Live am Mac (MAC Arbeiter): "Öffne Netflix" 2,0 s, Bilder 1,7 s, beides ohne Modell.

## 8. Bekannte Fehler und Grenzen

- Das Modell ist klein (4 Mrd. Parameter): freie Antworten sind weniger zuverlässig, deshalb feste
  Befehle für das Häufige.
- `calendar-create-yes` gelingt nur etwa jedes zweite Mal.
- Autostart am PC ist erst nach dem nächsten Anmelden verifiziert.
- Drei iCloud-Testmails muss Master selbst löschen (Mail-Werkzeuge löschen nie).
- Ob die Änderungen von Claude Code an Euro-Wellness gut aussehen, ist ungeprüft; es gibt keine
  Vorschau für Vite-Projekte (braucht Build).
- Im Auftragsordner liegt eine `start.cmd` mit der Umgebung des Läufers (nur die Mindest-Umgebung,
  keine Zugangsdaten), Dateirechte privat.
- Alte Testaufträge (8e0c9c0a, 33defcde, 7d390ae3, d913259f, f537679a und weitere) liegen als
  Ordner und Zweige nur lokal; harmlos, können gelöscht werden.

## 9. Performance

Gemessen: Wetter etwa 2,5 s (ohne Modell), Mail-Satz 3,2 s (Mac), Seite öffnen 9 s am PC (CLI-Start
eingerechnet) und 2 s am Mac, Tabs 10,6 s, Bau-Auftrag rund 2 Minuten. **Nicht gemessen:** Bildrate
des Kerns und CPU-/GPU-Last auf echter Hardware. Das Browser-Fenster im Hintergrund liefert nur
gedrosselte Werte (30 und 2 fps) und taugt nicht als Beleg. Das braucht ein sichtbares Fenster.

## 10. Sicherheitsstatus

- Nur localhost und Tailnet, keine Cloud-Modelle, keine Zugangsdaten im Repository, in Logs oder
  im Audit; Audit enthält nie Nachrichteninhalte.
- `seiten` öffnet nur http/https ohne Zugangsdaten in der Adresse, nie lokale oder private Adressen;
  `open_preview` nur `index.html` in Auftragsordnern mit achtstelliger Nummer.
- `claude_push` lädt nur `jarvis/<Nummer>` mit fester Refspec hoch, nie `main`, nur nach Rückfrage
  und nicht per Stimme. Claude Code darf in den Aufträgen nur lesen, bearbeiten und `git status`.
- Claude Code wurde von Master selbst angemeldet; ich habe keine Zugangsdaten eingegeben oder
  gesehen.
- Einträge in `core/jarvis.toml` nur mit Masters Ja, jeweils mit Sicherung `jarvis.toml.bak-*`.

## 11. Startanleitung

Core am PC: `scripts\jarvis-start-pc.ps1`, nach etwa 20 s lauscht Port 8765. Neu starten: Prozess
mit `jarvis serve` samt Kindern beenden (`taskkill /PID <pid> /T /F`), dann das Skript. Einzelne
Frage über die Konsole: `uv run jarvis chat "<Text>"` im Ordner `core/`. Sprache:
`docs/ANLEITUNG-STIMME.md`, HUD: `docs/ANLEITUNG-HUD.md`, Aufbau: `docs/ANLEITUNG-TEST.md`.

## 12. Demo-Anleitung

`docs/DEMO.md`: Demo-Modus des HUD ohne Core (Abschnitt 1) und ein Fünf-Minuten-Ablauf mit Master
am Gerät (Abschnitt 3). Zusätzlich: "Mach Euro-Wellness besser" zeigen (Rückfrage ablehnen oder mit
Ja laufen lassen), danach "Wie steht der Auftrag?".

## 13. Aktueller Git-Status

Zweig `claude/m14-team`, bis `1a161e2` gepusht. Ungepusht und noch nicht committet: Vorschau
(`seiten/server.py`, `befehle.py`, `service.py`, Tests, `jarvis.example.toml`), `DEMO.md`,
`MISSION-12H.md` und dieser Bericht. Der Zweig `jarvis/d124152e` liegt auf Masters GitHub-Repo
Euro-Wellness (nichts zusammengeführt).

## 14. Offene Aufgaben

1. Bildrate und Last des Kerns auf echter Hardware messen (sichtbares HUD-Fenster).
2. Webseiten-Flow einmal mit echten Antworten bis zum fertigen Ergebnis laufen lassen.
3. Vorschau für Projekte mit Build (`npm run build` im Auftragsordner), nur mit Rückfrage.
4. Sprachantworten kürzen und IDs nicht vorlesen (Block 4).
5. Mission-Control-Ansichten per Sprache (Server-Ereignis plus HUD).
6. Autostart nach dem nächsten Anmelden prüfen; `calendar-create-yes` stabilisieren.

## 15. Nächste Entwicklungsmission

Empfehlung: (a) Messung und Feinschliff des Designs auf echter Hardware, (b) Webseiten-Flow
vollständig mit Vorschau, (c) Mission-Control-Ansichten, (d) M14 Agenten mit klaren Rollen.
Immer genau ein Meilenstein pro Auftrag, Freigabe vor Commits über Master.
