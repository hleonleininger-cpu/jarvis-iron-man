# Wochenplan 12. bis 14.12.2026 und Wege bis zum Jahresanfang

Alle Zeiten sind Schätzungen für Master (am PC bzw. Handy). Was Claude in der Zeit macht, steht
jeweils darunter. Fehler, die Master meldet, gehen allem anderen vor.

## Samstag, 12.12. (ca. 2 Stunden)

| Was | Dauer | Hinweis |
|---|---|---|
| Core stoppen, `git pull`, `uv run jarvis serve` (Ordner `core`) | 5 Min | Vorher `uv run jarvis stop --hart` |
| `jarvis.toml`: Blöcke `[mcp_servers.kunden]` und `[mcp_servers.disziplin]` aus `jarvis.example.toml` einfügen | 5 Min | |
| Test-Session am PC: `ollama pull qwen2.5:7b` freigeben (im Chat der Test-Session selbst tippen) | 5 Min Arbeit, Download über Nacht (ca. 5 GB) | Danach Eval-Lauf durch Claude |
| Desktop-App bauen (`npm run tauri build` in `hud`) und Installer ausführen | 20 bis 40 Min beim ersten Mal | Rust und Build Tools nötig, Anleitung `docs/ANLEITUNG-HUD.md` |
| Mikrofon und Lautsprecher: Wake Word "Hey Jarvis", Fenster mit X verstecken und aufrufen lassen | 20 Min | Verschoben (12.12.): AirPods taugen nicht, kein anderes Mikrofon am PC. Läuft künftig über den Mac (M2.14) |
| Gehirn-Ansicht: Kugel reagiert auf Ton, Farbschema Rot/Cyan, Tastatur-Schublade, Not-Aus | 10 Min | Eindruck und Flüssigkeit beurteilt nur Master |
| Spotify: abspielen, pausieren, Lautstärke | 10 Min | |

## Sonntag, 13.12. (ca. 2 Stunden)

| Was | Dauer | Hinweis |
|---|---|---|
| Disziplin-App: PR #22 mergen, Migration `0004` im Supabase SQL Editor, Funktionen deployen (`supabase functions deploy jarvis-heute --no-verify-jwt` und `jarvis-schreiben`), `jarvis_secret` aus `push_config` kopieren, `jarvis secrets set disziplin` | 30 Min | Adresse: `https://hjlkaclimldsofvsevzd.supabase.co/functions/v1/jarvis-heute` |
| Test dazu: "Leg Mathe-Hausaufgabe an" und "Trag 100 ml Wasser ein", in der App nachsehen, danach löschen | 10 Min | Die Funktion `jarvis-schreiben` ist noch nie gegen echtes Supabase gelaufen |
| Kalender: Termin mit Rückfrage anlegen (Kollision) | 10 Min | |
| Mail (T11) und iPhone (T19) | 30 Min | |
| Kunden-Pipeline: "Suche in Dortmund Restaurants mit schlechter Webseite", einen Betrieb merken, "Bau eine Seite für Nummer 1" | 20 Min | Gesendet wird nichts |
| Regel lernen: "Antworte beim Wetter künftig nur mit einem Satz", danach Wetter fragen | 5 Min | |
| Testdaten aufräumen (Notizen "Steuer", "Zahnarzt", "Milch", Gewohnheit "Lesen", Academy-Probedaten) | 10 Min | |

## Parallel durch Claude (kein Aufwand für Master)

| Was | Dauer | Wann |
|---|---|---|
| Vollständiger Testlauf nach den letzten Änderungen | 10 Min | Freitag |
| Eval-Lauf qwen2.5:7b gegen qwen3.5:4b, Empfehlung zum Modell | ca. 2 Stunden | Sonntag oder Montag, sobald der Download fertig ist |
| Fehler aus Masters Tests beheben, je Fehler ein Commit mit Test | je nach Fehler 15 Min bis 2 Stunden | laufend, auch in der Nachtschicht |
| Antwort der Disziplin-Sitzung zur Tagesschau-Karte prüfen | 10 Min | Montag |

## Danach

| Zeitraum | Was |
|---|---|
| Mo 14.12. bis Fr 25.12. | Alltagstest durch Master, Fehler melden, Claude behebt. Modellentscheidung steht nach dem Eval. |
| Ende Dezember | JARVIS ist im Alltag zuverlässig, wenn das Modell trägt. Entscheidungen offen: Dauerläufer-Gerät, Messenger, Mac-Anbindung. |
| Anfang Januar | Erste echte Kunden-Seite für einen Betrieb mit Master (Prüfung, Versand macht Master). |

## Nicht in diesem Plan

Kamera (M11), Smart Home (M12), Iron Legion (M10.3), Messenger (M8.8): hängen an Geräten oder
Entscheidungen von Master und bleiben offen.
