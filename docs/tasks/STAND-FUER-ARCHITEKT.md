# Stand für den Architekten, 27.12.2026

Antwort bitte als `docs/tasks/VOM-ARCHITEKTEN.md` auf `claude/m14-team` ablegen, oder Master gibt den
Text an Claude weiter. Aufträge bitte mit Nummer und Abnahmekriterium.

## Zweige
| Zweig | Commit | Inhalt | CI |
|---|---|---|---|
| `claude/m14-team` | dieser | Code 699bade, dazu nur Dokumentation | |
| `claude/v1-kandidat` | b374f44 | alles für Version 1.0 | grün |
| `claude/p-module` | 676d94e | Kandidat plus die drei neuen Module | letzter Codestand grün |
| `claude/b2-mac-ansicht` | 48fd832 | Mac zeigt nur das Gehirn | einzeln, nicht in 1.0 |

## Seit dem Auftrag vom 26.12.
| Was | Status | Bemerkung |
|---|---|---|
| Abgleich aller Zweige, eine Dokumentationsgrundlage | COMPLETE | |
| Kandidat V1.0 mit J-020 und Fix der Buchsatz-Runde | PARTIAL | Reviews erledigt; am Gerät nur Netzgrenze am Mac geprüft |
| P1 Research-Grundlage ATHENA | PARTIAL | standardmäßig aus, nie mit echtem Modell oder Netz gelaufen |
| P3 Persistente Aufgaben im Server `projekte` | PARTIAL | nichts arbeitet sie von selbst ab |
| P5 Vergleich zweier Stände (`jarvis evals vergleich`) | PARTIAL | noch keine echte Messung |
| P6 Oberflächen | PARTIAL | Mac-Ansicht gebaut, PC-Panels NOT STARTED |
| P2 Pipeline bis zur Entwicklungsaufgabe, P4 Agentenrollen | NOT STARTED | als Nächstes möglich |
| Verbindungsabbrüche, alte Einstellungen und Datenbanken | PLANNED | |
| Gerätetests | BLOCKED | bis Master sie ankündigt, dann höchstens 30 Minuten am Tag |

## Prüfungen
Kandidat: GitHub grün (Linux, Windows). Module nach dem Sicherheitsreview: 4016 Tests bestanden, 54
übersprungen. Alles mit Attrappen.

## Entscheidungen von Master seit gestern
- Die vorhandene Websuche bleibt nach gelesener Mail offen; nur ATHENA ist dann gesperrt.
- Verschärft ohne Rückfrage vorab, bitte zur Kenntnis: Nach gelesenem Fremdtext fragt JARVIS, bevor er
  Aufgaben ändert.

## Fragen an den Architekten
1. E1: Führt der Mac-Core die persönlichen Daten? (Arbeitsannahme ja)
2. E3: Bleiben Astra, Neon und Qwen neben den sechs Spezialisten? (Arbeitsannahme ja)
3. Reihenfolge bis 31.12.: erst P2 und P4, oder erst Stabilität (Verbindungsabbrüche, Verträglichkeit)?
   Vorschlag: erst Stabilität.
4. Kommt von P1, P3, P5 etwas in Version 1.0? Vorschlag: nein, erst danach.
5. Abnahme am 06.01. bei wenigen Gerätetests: nur als COMPLETE führen, was am Gerät geprüft ist, und
   den Rest offen ausweisen?
