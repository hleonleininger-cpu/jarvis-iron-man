# JARVIS: Gesamtarchitektur

Stand 26.12.2026, geprüft am Code von `claude/m14-team` (699bade).

Maßgeblich bleiben `docs/MASTERAUFTRAG.md`, `docs/CHECKLISTE.md`, `docs/STAND.md` und die ADRs in
`docs/adr/`. Die Dateien in `docs/architecture/` fassen sie zusammen und beschreiben das Zielbild.
Widersprechen sie einer ADR, gilt die ADR, bis Master neu entscheidet.

## Zielbild
JARVIS wird ein persönliches AI Operating System: eine zentrale Intelligenz mit Spezialisten
(`AGENT-SYSTEM.md`). Innerhalb seiner Berechtigungen recherchiert, plant, baut und prüft er selbst
und legt Ergebnisse vor. Vor jeder Ausgabe zeigt er Kosten und Nutzen und wartet auf Masters Ja.

## Was es heute gibt
| Teil | Ort im Code |
|---|---|
| Core-Server (FastAPI) | `core/src/jarvis_core/api` |
| Gespräch, feste Befehle, Planer, Routinen, Nachtschicht | `jarvis_core/agent` |
| Policy, Rückfragen, Audit | `jarvis_core/policy`, `agent/confirmation.py`, `jarvis_core/audit` |
| Werkzeuge | MCP-Server in `core/src/mcp_servers`, angebunden über `jarvis_core/mcp_hub` |
| Sprache | `core/src/jarvis_voice` |
| Oberfläche | `hud/` (React, Tauri), dazu eine Web-Seite fürs iPhone |
| Selbstpflege | `jarvis_core/selfcare` (Backup, Fehlerauswertung, Updates, Wiederaufbau) |

Schichten: config, hardware, audit, policy, agent, api, cli. `api` und `cli` nutzen `agent`, nie
umgekehrt.

## Geräte
| | PC (Windows) | Mac |
|---|---|---|
| Ziel (ADR-046, verbindlich) | Zentrale und Gehirn mit allem, dazu Mission Control | nur Sprach- und Anzeige-Client |
| Heute im Code (alter Aufbau, ADR-032) | Rechenleistung und PC-Werkzeuge, eigener Core | Steuerzentrale mit eigenem Core |
| Oberfläche heute | dasselbe HUD | dasselbe HUD |
| Verbindung | Mac schickt Einzelaufträge (`pcnode`), PC spiegelt den Mac-Status (ADR-034) | |

Der PC ist die Zentrale (ADR-046). Der Code ist darauf noch nicht umgestellt.

## Leitplanken
- Weiterentwickeln, kein Neustart. `jarvis-os` bleibt Referenz.
- Version 1.0 geht vor riskanten Umbauten.
- Netz nur localhost und Tailnet (ADR-003). Cloud-Hauptmodell nur nach ADR-035.
- Kein Agent umgeht Policy, Rückfragen, Audit oder Not-Aus.

## Widersprüche zwischen Vision und Code
| Nr. | Vision | Stand im Code | Vorschlag |
|---|---|---|---|
| W1 | PC und Mac nutzen denselben maßgeblichen Status | Zwei Cores mit getrennten Daten (ADR-032); gespiegelt wird nur der Sprechzustand, in eine Richtung | Entwicklungsstand: GitHub. Laufzeitdaten: ein führender Core, siehe `MEMORY-ARCHITECTURE.md` und Entscheidung E1 |
| W2 | Mac zeigt nur ein kleines Gehirn | Ein HUD für beide, kein eigener Mac-Modus (`IS_MAC` steuert nur Tasten) | Ein Ansichtsmodus im vorhandenen HUD, kein zweites HUD |
| W3 | PC ist Mission Control | ADR-032 nennt den Mac die Steuerzentrale | Entschieden (E2): Mission Control auf dem PC, der Mac ist Sprach- und Bedienclient. ADR-032 beschreibt den heutigen Aufbau und wird angepasst, wenn E1 entschieden ist |
| W4 | Panels für Recherche, Videos, Agenten, Codeänderungen, Tests | Es gibt Chat, Kacheln, Aktivitätsliste und Teamansicht; nichts für Codeänderungen oder Testergebnisse | Kacheln schrittweise erweitern, nach Version 1.0 |
| W5 | Sechs neue Agentennamen | Jarvis, Astra, Neon, Qwen (Masters Team vom 12.12.) | siehe `AGENT-SYSTEM.md`, Entscheidung E3 |
| W6 | JARVIS verteilt und baut selbstständig | Team nur auf Zuruf; Bauaufträge immer mit Rückfrage; nachts wird jede Rückfrage mit Nein beantwortet | Stufenmodell in `SELF-IMPROVEMENT.md` |
| W7 | Ein Meilenstein, Plan, auf Freigabe warten (MASTERAUFTRAG §5) | Dauerfreigabe vom 22.12. und parallele Arbeiter | Für die Entwicklung gilt CLAUDE.md; MASTERAUFTRAG bei Gelegenheit nachziehen |
| W8 | MASTERAUFTRAG §3: keine Cloud-Modelle | ADR-035 erlaubt das NVIDIA-Hauptmodell | ADR-035 gilt; Text nachziehen |
| W9 | Stabiler Stand zum Zurückrollen | `main` liegt 530 Commits zurück, es gibt keine Tags | Nach T23/T24 den abgenommenen Stand taggen und `main` nachziehen |
| W10 | Netzgrenze gilt | Auf `m14-team` sind `host` und `phone_host` noch nicht begrenzt; der Fix liegt in `claude/v1-kandidat` | Mit der V1.0-Integration übernehmen |

Masters Gespräche mit ChatGPT liegen Claude nicht vor. Berücksichtigt sind das Repository
und der Auftrag vom 26.12.2026.
