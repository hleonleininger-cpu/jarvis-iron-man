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

## Offen, Master entscheidet
| Nr. | Frage | Empfehlung |
|---|---|---|
| E1 | Welcher Core führt die persönlichen Daten? | Mac |
| E2 | PC als Anzeige (Mission Control), Mac als Sprachzentrale? | ja |
| E3 | Astra, Neon, Qwen neben den sechs Spezialisten behalten? | ja |
| E4 | Darf JARVIS ohne Rückfrage bauen und übernehmen? | nein |
| E5 | Harmlose Rückfragen wieder ans iPhone, nachdem JARVIS auf den Bildschirm geschaut hat? | entschieden: ja (26.12.), gebaut |
