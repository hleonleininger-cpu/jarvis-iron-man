# Architekturentscheidungen: Übersicht

Die Entscheidungen selbst stehen in `docs/adr/`. Hier stehen nur die wichtigsten und was offen ist.
Eine neue Entscheidung bekommt dort eine eigene ADR; kein zweites ADR-System.

## Gültig
| ADR | Inhalt |
|---|---|
| 001, 002, 004 | Python-Core, MCP-Werkzeuge, ein Hub |
| 003 | nur localhost und Tailnet |
| 005, 006, 011, 018 | Rückfragen, Schlüsselbund, Token, Not-Aus |
| 022 | Sub-Agenten lokal, nur auf Zuruf |
| 027, 028 | Updates nur melden; Bauaufträge nur mit Rückfrage |
| 032, 034 | Mac Zentrale, PC Gehirn; Status-Spiegel |
| 035 | NVIDIA als Cloud-Hauptmodell, Mail bleibt lokal |
| 041 | Kamera nach dem Weckwort |

ADR-033 (Arbeitsteilung der Entwickler) ist noch Vorschlag.

## Zusammenarbeit seit 26.12.2026
ChatGPT ist Architekt (Vision, Prioritäten, Aufträge, Abnahmekriterien). Claude Code baut und prüft
die Machbarkeit. Master entscheidet Vision und besondere Freigaben. GitHub ist die gemeinsame Grundlage.

## Fünf Entscheidungen (Stand 26.12.2026)
| Nr. | Frage | Stand | Quelle |
|---|---|---|---|
| E1 | Welcher Core führt die persönlichen Daten? | nicht ausdrücklich entschieden; Arbeitsannahme: Mac. Gefordert ist ein gemeinsamer Projekt- und Aufgabenstatus für beide Geräte | Architektenauftrag §5 |
| E2 | PC als Mission Control, Mac als kompakter Sprach- und Bedienclient | **entschieden: ja** | Architektenauftrag §5 |
| E3 | Astra, Neon, Qwen neben den Spezialisten behalten? | Spezialisten ATHENA, FORGE, GUARDIAN, CIPHER, ORACLE, NEXUS **entschieden**; zu Astra, Neon, Qwen nichts gesagt. Arbeitsannahme: bleiben | Architektenauftrag §4 B4 |
| E4 | Darf JARVIS ohne Rückfrage bauen und übernehmen? | nicht geändert; es gilt: nein (ADR-028, Policy) | Architektenauftrag §7: Sicherheitsentscheidungen bleiben |
| E5 | Harmlose Rückfragen wieder ans iPhone nach einem Bildschirmblick | **entschieden: ja**, gebaut (ADR-036) | Master in der Zentrale |

Arbeitsannahmen sind keine Entscheidungen. Widerspricht Master oder der Architekt, wird geändert.
