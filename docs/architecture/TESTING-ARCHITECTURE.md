# Tests und Qualität

## Vier Arten, getrennt dokumentiert
| Art | Belegt | Wo |
|---|---|---|
| Automatisch (pytest, ruff, pyright, HUD, Rust) | Logik | CI auf Linux und Windows |
| Attrappen für Mikrofon, Bildschirm, Konten | Ablauf, nicht das Gerät | im Bericht als "mit Attrappen" |
| Evals mit echtem Modell | Modellverhalten | `jarvis_core/evals` |
| Gerätetest durch Master | Es geht wirklich | `docs/ANLEITUNG-TEST.md`, T23 (Mac), T24 (PC) |

## Status
COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. COMPLETE nur gebaut, getestet und, wo ein Gerät
beteiligt ist, dort geprüft. In der Checkliste entspricht `[~]` "gebaut", `[x]` setzt nur Master.

## Fehlerbehebung
Reproduzieren, Ursache finden, Test schreiben und rot sehen, beheben, voll prüfen. Sicherheitsfunde
bekommen eine Gegenprüfung auf dem zweiten Betriebssystem.

## Zurückrollen
Vorhanden: Backups mit Prüfsummen, Wiederaufbau-Skripte. Es fehlt ein benannter stabiler Stand und
ein geprobter Weg dorthin (Aufgabe B4).

## Testregel seit 26.12.2026
Gerätetests sind bis auf Weiteres ausgesetzt, danach höchstens 30 Minuten je Tag (`CLAUDE.md`). Die
Testblöcke werden so gebaut, dass Sicherheit und häufige Wege zuerst kommen.
