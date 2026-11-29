# Plan M4 – PC-Steuerung

Stand: 29.11.2026. Master hat am 29.11. abends Block A freigegeben ("Ja, Block A bauen und
pushen") und für die Nacht gesagt: weiterbauen, am Ende pushen, um 7:30 Uhr berichten.
Maßgeblich: `docs/MASTERAUFTRAG.md`, `docs/CHECKLISTE.md` (Abschnitt M4, 14 Nummern).

## Ausgangslage
- Jarvis läuft auf dem Windows-PC (T3 und T5 dort bestanden). Mac und iPhone sind Clients.
- Ollama läuft am PC nur auf der CPU (qwen3.5:4b, ca. 5 s je Antwort). Alles, was ohne Modell
  geht, läuft ohne Modell.
- Neue Pakete nur nach Masters Okay.

## Block A (systemneutral, gebaut am 29.11.)
| Nr. | Umsetzung |
|---|---|
| M4.9 | MCP-Server `system`, Werkzeug `system_status` (READ): CPU, Temperatur, RAM, Akku, Laufwerke, Netz. Nur psutil (schon da). |
| M4.10 | Schwellen und Warntexte an einer Stelle (`mcp_servers/system/monitor.py`), genutzt von Werkzeug, HUD-Kachel und Diagnose. Von sich aus melden kommt mit M7. |
| M4.13 | `set_timer`, `set_alarm`, `list_timers`, `cancel_timer` im Notiz-Server über die vorhandenen Erinnerungen (Spalte `kind`, keine zweite Ablage). `convert_units` rechnet exakt. HUD spielt einen Alarmton. |
| M4.12 | "Jarvis, Diagnose" / `/diagnose` ohne Modell im Agenten (`agent/diagnose.py`); `jarvis doctor --voll` zusätzlich mit Sprachmodellen. |

Entscheidungen:
- Timer liegen in der Notiz-Datei, weil Erinnerungen dort schon zugestellt werden (eine Quelle,
  ein Wächter). Sie zählen nicht als Aufgaben und sind nach dem Klingeln erledigt.
- Der Erinnerungs-Wächter fragt alle 5 s statt 20 s, damit Timer pünktlich sind (lokale Datei,
  Audit nur bei Zustellung).
- Die Diagnose fragt das Modell nicht: sie soll auch dann antworten, wenn das Modell das Problem ist.

Grenzen: Timer klingeln nur, solange `jarvis serve` läuft; vorgelesen werden sie noch nicht
(der Sprachclient hört `/v1/events` noch nicht). Temperatur liefert Windows über psutil nicht.

## Block B (Windows, ohne neue Pakete)
M4.1 Windows-Knoten, M4.2 Apps, M4.3 Dateien in erlaubten Ordnern, M4.4 Fenster und
Zwischenablage, M4.5 Screenshots, M4.8 Privatsphäre-Schalter, M4.11 Sperren, Energiesparen,
Herunterfahren (immer mit Rückfrage). Lautstärke und Helligkeit brauchen voraussichtlich Pakete
und warten auf Masters Okay.

## Block C (zuletzt)
M4.6 Bildschirm lesen (braucht ein Bildmodell, auf CPU langsam), M4.7 Maus und Tastatur,
M4.14 Vormachen statt erklären.
