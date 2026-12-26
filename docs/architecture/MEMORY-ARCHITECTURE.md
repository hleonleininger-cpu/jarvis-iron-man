# Gedächtnis und Daten

## Heute, je Rechner unter `~/.jarvis`
| Daten | Ablage | Server |
|---|---|---|
| Langzeitgedächtnis (fakt, vorliebe, person, projekt, regel, sonstiges), Journal | `gedaechtnis.sqlite3`, `journal/` | `memory` (ADR-019) |
| Notizen, Aufgaben, Listen | `notizen.sqlite3` | `notes` (ADR-012) |
| Projekte, Aufträge, Arbeitsaufgaben (ADR-042) | `projekte.sqlite3` | `projekte` (ADR-016) |
| Lernen, Kunden, Vinted | je eigene Datei | `akademie`, `kunden`, `vinted` |
| Gesprächsverlauf | nur im Arbeitsspeicher (ADR-009) | Core |

Gemerkt wird nur, was Master ausdrücklich sagen lässt. Vergessen verlangt eine Bestätigung. Das
Backup sichert diese Dateien, nie Schlüssel oder Bildschirmfotos.

## Problem
Mac und PC haben getrennte Bestände. "Merk dir" am Mac kennt der PC nicht.

## Vorschlag (E1)
1. Entwicklungsstand (Aufgaben, Entscheidungen): GitHub. Gilt ab sofort.
2. Persönliche Daten: Der Mac-Core führt, weil er nach ADR-032 die Zentrale ist. Der PC fragt ihn
   über die vorhandene API im Tailnet. Keine Synchronisierung zweier Datenbanken, kein zweites
   System. Ist der Mac aus, sagt der PC das.
3. Persönliche Daten kommen nie ins Repository. Es ist öffentlich.

Offen: Herkunft gespeicherter Einträge. Was JARVIS am Bildschirm gesehen und dann notiert hat, ist
heute vom iPhone lesbar.
