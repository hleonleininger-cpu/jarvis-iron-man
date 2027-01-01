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
| 046 (ersetzt 032), 034 | PC Zentrale und Gehirn, Mac Client; Status-Spiegel |
| 035 | NVIDIA als Cloud-Hauptmodell, Mail bleibt lokal |
| 041 | Kamera nach dem Weckwort |

ADR-033 (Arbeitsteilung der Entwickler) ist noch Vorschlag.

## Zusammenarbeit seit 26.12.2026
ChatGPT ist Architekt (Vision, Prioritäten, Aufträge, Abnahmekriterien). Claude Code baut und prüft
die Machbarkeit. Master entscheidet Vision und besondere Freigaben. GitHub ist die gemeinsame Grundlage.

## Fünf Entscheidungen (Stand 26.12.2026)
| Nr. | Frage | Stand | Quelle |
|---|---|---|---|
| E1 | Welcher Core führt die persönlichen Daten? | **entschieden: der PC** (ADR-046, 27.12.) | Master |
| E2 | PC als Mission Control, Mac als kompakter Sprach- und Bedienclient | **entschieden: ja** | Architektenauftrag §5 |
| E3 | Astra, Neon, Qwen neben den Spezialisten behalten? | Spezialisten ATHENA, FORGE, GUARDIAN, CIPHER, ORACLE, NEXUS **entschieden**; zu Astra, Neon, Qwen nichts gesagt. Arbeitsannahme: bleiben | Architektenauftrag §4 B4 |
| E4 | Darf JARVIS ohne Rückfrage bauen und übernehmen? | nicht geändert; es gilt: nein (ADR-028, Policy) | Architektenauftrag §7: Sicherheitsentscheidungen bleiben |
| E5 | Harmlose Rückfragen wieder ans iPhone nach einem Bildschirmblick | **entschieden: ja**, gebaut (ADR-036) | Master in der Zentrale |

## Offen für Phase 2 und 3 (01.01.2027)
| Nr. | Frage | Vorschlag von Claude Code | Entscheidet |
|---|---|---|---|
| F1 | Athena plant in 1.0.0 Ziele und Termine; im Auftrag ist ATHENA Recherche und ORACLE Planung. Was gilt? | **entschieden 01.01.2027:** Athena recherchiert, der neue Agent Oracle übernimmt Planung und Ziele. Astra, Neon, Qwen bleiben (Arbeitsannahme) | Master |
| F2 | Darf ein Arbeiter Aufgaben auch am Tag ohne Zuruf abarbeiten? | ja, aber nur mit den Rechten der Nachtschicht: lesen und lokal schreiben, kein Netz, keine Eingaben; alles andere mit Rückfrage | Master |
| F3 | GUARDIAN als Agent? | nein, fester Code (`AGENT-SYSTEM.md`, Regel 1); als Rolle höchstens ein Bericht | Architekt |
| F4 | Bauen und Übernehmen ohne Rückfrage (E4)? | nein, ADR-028 bleibt | Master |

Arbeitsannahmen sind keine Entscheidungen. Widerspricht Master oder der Architekt, wird geändert.
