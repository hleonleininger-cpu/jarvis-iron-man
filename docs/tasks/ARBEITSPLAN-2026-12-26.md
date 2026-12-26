# Arbeitsplan ab 26.12.2026

Ziel: Version 1.0 am 06.01.2027. Stabilität geht vor neuen Funktionen. Die zusätzliche Kapazität
läuft bis 04.01.; Limits werden nicht umgangen.

## Zuständig
| Wer | Aufgabe | Verfügbar |
|---|---|---|
| Zentrale (Cloud) | koordinieren, integrieren, prüfen, berichten | sobald Master sie anschreibt; sie startet nicht von selbst |
| Cloud-Unteragenten | getrennte Module in eigenen Zweigen | nach Bedarf, parallel |
| Mac-Arbeiter | Gegenprüfung am Mac, Begleitung T23 | wenn der Mac an ist |
| PC-Arbeiter | Windows-Prüfung | erst wieder, wenn der PC an ist; bis dahin CI auf Windows |
| Master | T23, Entscheidungen E1 bis E5 | gelegentlich |
| Architekt | Prioritäten und Abnahmekriterien prüfen | nach Bedarf |

## Am 26.12., in dieser Reihenfolge
| Nr. | Priorität | Aufgabe | Wer | Abnahmekriterium |
|---|---|---|---|---|
| P0 | A | GitHub, CLAUDE.md, Architect Board und neue Aufträge des Architekten lesen | Zentrale | Abweichungen notiert |
| P1 | A | `claude/v1-kandidat` aus `m14-team` und den v1-Zweigen bauen (Board A1) | Zentrale | pytest, ruff, pyright, HUD, Rust, CI Linux und Windows grün; `m14-team` unverändert |
| P2 | A | Code Review des Kandidaten, Schwerpunkt Sicherheit | zwei Unteragenten | Funde mit rotem Test behoben oder begründet offen |
| P3 | A | 13 Widersprüche in der Testanleitung beheben, T23-Blatt auf den Kandidaten prüfen | Unteragent | jeder Schritt passt zum Code |

## 27.12. bis 04.01.: Grundlagen für die Selbstverbesserung
Alles in eigenen Zweigen. In Version 1.0 kommt davon nur, was bis 03.01. stabil und geprüft ist.

| Nr. | Thema | Erster Schritt | Abnahmekriterium |
|---|---|---|---|
| F1 | Qualitätsprüfung | ein Befehl für alle Prüfungen mit kurzem Bericht | läuft in Cloud und CI; rot bleibt rot |
| F2 | Persistente Aufgaben | Vorschläge in der vorhandenen Ablage (`notes` oder `projekte`) | überlebt Neustart, kein zweites Aufgabensystem, Tests |
| F3 | Research bis Vorschlag (B3) | Nachtschicht schreibt Vorschläge mit Quelle, Lizenz, Kosten | nur lesen und lokal schreiben; Fremdtext löst nichts aus; Tests |
| F4 | Orchestrierung | Entwurf als ADR; Code erst nach E3 | Rollen schränken nur ein |
| F5 | Gedächtnis | ADR-Entwurf zu führendem Core und Herkunft (E1) | Entscheidung liegt Master vor |

## Regeln
- Fertig heisst: getestet, dokumentiert, gepusht. Dann die nächste Aufgabe.
- Gibt es nichts Sinnvolles ohne Master, wird nichts erfunden.
- Nichts auf Geräte einspielen und `m14-team` nicht ändern, bevor T23 und T24 gelaufen sind, außer
  Master sagt es.
- Sicherheits-, Kosten- und Freigaberegeln gelten weiter. Keine neuen Abhängigkeiten ohne Ja.
- Jeden Arbeitstag ein kurzer Stand in diesem Ordner und im Chat.

## Stand am 26.12., Arbeitsbeginn
| Status | Was |
|---|---|
| COMPLETE | Architekturunterlagen, CLAUDE.md-Ergänzung, Übergabe, Abnahmeblatt T23/T24 (Dokumente) |
| PARTIAL | J-023 Neustart, J-027 Buchsätze, Netzgrenze, iPhone-Sperre, `pc-v1`: gebaut und in Zweigen geprüft, nicht am Gerät abgenommen, nicht verbunden |
| PLANNED | J-026 Schach, J-028 Alexa, P1 bis P3, F1, F2, F4, F5 |
| NOT STARTED | B3/F3 Verbesserungsvorschläge |
| BLOCKED | T23, T24 (Master); J-023 einrichten (Masters Ja); E1 bis E5; Telegram, Mail, Disziplin-App, Notion, NVIDIA (Zugänge) |
