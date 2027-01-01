# Agentensystem

## Heute
- Team Jarvis, Astra, Neon, Qwen, seit 1.0.0 Athena (Planung und Ziele) (`agent/rollen.py`, `docs/PLAN-M14.md`): gleiches Modell, eigener
  Auftrag, eigene Werkzeugliste. Eine Rolle schränkt ein und erweitert nie Rechte.
- Sub-Agenten (ADR-022): nur auf "/team" oder "Frag das Team", höchstens vier, nacheinander, nur
  lokal.

## Zielbild: Spezialisten
Die neuen Namen bezeichnen Aufgabenbereiche. Vorschlag zur Zuordnung auf Vorhandenes:

| Agent | Bereich | Baut auf | Stand |
|---|---|---|---|
| ATHENA | Recherche | Server `web`, `websearch`, `browser` (Tiefenrecherche M5.2, YouTube-Untertitel M5.3) | PARTIAL, keine Agentenrolle |
| FORGE | Entwicklung | Server `forge`: Git lesen, Tests, `claude_task`, eigene Skills (M10.2) | PARTIAL |
| GUARDIAN | Sicherheit | `policy/engine.py`, Hub, Rückfragen, Not-Aus, Audit | vorhanden als Code, kein Agent |
| CIPHER | Testen | pytest, ruff, pyright, CI, `jarvis_core/evals` | PARTIAL, keine Agentenrolle |
| ORACLE | Planung und Gedächtnis | Planer, Server `memory`, `notes`, `projekte` | PARTIAL |
| NEXUS | Geräte | `pcnode`, Spiegel (ADR-034) | PARTIAL |

## Regeln
1. GUARDIAN ist kein Sprachmodell. Die Grenze muss fester Code bleiben, den kein Agent und kein
   Text aus dem Netz überreden kann. Ein Modell darf höchstens zusätzlich warnen.
2. Ein neuer Agent ist zuerst eine Rolle: Auftrag plus Werkzeugliste. Kein eigener Speicher, keine
   eigene Policy, kein zweites Task-System.
3. Fremder Text (Web, Mail, Video, Bildschirm) ist nie ein Befehl.
4. Gleichzeitig arbeiten nur so viele Agenten, wie das lokale Modell trägt; heute einer.

## Stand der Entscheidung (26.12.2026)
JARVIS und die sechs Spezialisten sind gesetzt, weitere dürfen dazukommen. Offen ist nur, was aus
Astra, Neon und Qwen wird; bis dahin bleiben sie (Arbeitsannahme).
