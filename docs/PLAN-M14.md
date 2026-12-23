# Plan M14 (Agenten-Team), VORSCHLAG, noch nicht beauftragt

Idee aus einem TikTok-Video (Moritz Maaker, "Meeting mit deinen KI-Agenten", 12.12.2026): ein
Chef-Agent und drei weitere Agenten mit festen Rollen, ein Board "Nächste Aufgaben" und eine
Meeting-Ansicht mit vier leuchtenden Kugeln. Vieles davon hat JARVIS schon (`/team`, Notizen,
Routinen M7, Gehirn-HUD M3.11 bis M3.13, Stimmen). Dieser Plan ordnet das Fehlende.

Die Nummern M14.x stehen NICHT in der Checkliste. Gebaut wird erst, wenn Master den Meilenstein
nennt (MASTERAUFTRAG: ein Meilenstein pro Auftrag, nur Nummern aus der Checkliste).

## Startbedingung: erst wenn JARVIS "fertig" ist
- [ ] Tests T10 bis T20 am PC/Mac durch, Fehler behoben
- [ ] Modellentscheidung getroffen (Punkt M14.1 unten liefert die Zahlen)
- [ ] Disziplin-App eingebunden (Weg 2, lesende Edge Function `jarvis-heute`)
- [ ] M13.7 steht auf [x] (ist es), Pflichtnummern aus STAND.md auf [x]

## Rollen (von Master am 12.12.2026 bestätigt)
| Agent | Rolle | Werkzeuge / Quellen |
|---|---|---|
| Jarvis | Chef: Kalender, Mail, Notizen, verteilt Aufgaben, führt das Board | alle vorhandenen Server |
| Astra | GTA-6-Clip-Kanal: Trends, Quellen, Schnitt, Titel, Regel-Check | Clip-Skills, `claude_task`, Browser |
| Neon | Kunden-Pipeline und Geld (Restaurants ohne/mit schlechter Webseite, Seite bauen lassen, Anleitung zum Versand) | `add_lead`, `web`, `claude_task` |
| Qwen | Schule und Disziplin-App (Lernplan, Hausaufgaben, Serie) | Akademie (M9), Disziplin-Werkzeug |

Name "Qwen" ist nur der Agentenname, nicht das Modell.

## Bausteine
| Nr | Was | Berührt |
|---|---|---|
| M14.1 | Tempo: MacBook als Gehirn (`ollama_base_url` aufs Tailnet), Tokens pro Sekunde messen, Eval-Lauf `qwen2.5:7b` gegen `qwen3.5:4b`. Kein Code nötig, nur Messung und Entscheidung | `jarvis.toml`, evals |
| M14.2 | Rollen als Konfiguration: je Agent Name, Auftrag, erlaubte Werkzeug-Teilmenge, Farbe, Stimme. Aufbau auf `/team` | `settings.py`, neue Datei `agent/team_rollen.py` |
| M14.3 | Board: Notizen/Aufgaben bekommen das Feld "agent" (Jarvis, Master, Astra, Neon, Qwen), Befehle "Was hat Astra offen?" ohne Modell, HUD-Kachel "Nächste Aufgaben" mit Spalten | `notes`-Server, HUD |
| M14.4 | Morgenmeeting: Routine (M7) um 7:15, jeder Agent meldet 1 bis 2 Sätze, Jarvis liest vor, je Agent eine Stimme (docs/STIMMEN.md), Text auch ins Journal | Routinen, Stimme |
| M14.5 | Meeting-Ansicht im HUD: vier Kugeln in eigenen Farben, die sprechende pulsiert, Board daneben. Auf dem Gehirn-HUD aufbauen | `hud/` |
| M14.6 | Übergaben zwischen Agenten (Neon bittet Astra um ein Video) nur über das Board, nie direkt | Board, Audit |
| M14.7 | Eval-Aufgaben fürs Team: richtige Rolle gewählt, nichts ohne Rückfrage versendet | `evals/tasks.toml` |
| M14.8 | Vinted-Verkauf (Agent Neon): lokaler Bestandsserver (Foto-Pfad, Marke, Größe, Zustand, Preis, Status offen/online/verkauft), Inserat-Entwurf mit Titel, Beschreibung, Suchbegriffen und Preisvorschlag als Textdatei (`save_draft`), Board-Aufgaben wie "5 Artikel hochladen" und "Preis nach 14 Tagen senken", Antwortvorlagen für Käufer. Optional Zapier-Zap: Bestand als Google Sheet fürs Handy | neuer Server `vinted_bestand`, Board, Routinen |

Reihenfolge: M14.1, M14.2, M14.3 zuerst (bis Jahresende realistisch), dann M14.4, danach M14.5 bis M14.7.
M14.8 hat Zeit und startet nach M14.3, weil es das Board braucht. Bis dahin läuft der Vinted-Verkauf von Hand (Fotos machen, Inserate schreiben lassen).

## Regeln, die gelten bleiben
- Vinted: Es gibt keine offene Verkäufer-Schnittstelle, und Vinted sperrt Konten bei automatisiertem Verhalten. Kein Bot, kein automatisches Hochladen, Erneuern oder Anschreiben. Der Agent bereitet vor, Master lädt hoch und schickt ab.
- Vinted: Vor dem Start klären, ob der Verkauf privat bleibt oder gewerblich wird (Finanzamt, Meldepflichten der Plattform). Nicht geprüft, kein Steuerrat.
- Kein Agent sendet, bezahlt, veröffentlicht oder postet allein. Schreibendes braucht weiter die
  Rückfrage, Bezahlen und Handeln bleiben gesperrt (anders als im Video). Abschicken macht Master.
- Agenten sehen nur ihre Werkzeug-Teilmenge. Private Daten bleiben lokal, Audit-Log ohne Inhalte.
- Aufgaben gehen nur über das Board, mit Absender und Empfänger im Audit-Log (nur Namen).
- Alles `[~]`, nie `[x]`. Die Hauptsession prüft, Master setzt `[x]`.

## Risiken
- Tempo: ohne M14.1 dauert jede Agentenrunde Minuten (zuletzt etwa 50 Sekunden je Modellanfrage).
- Kleine Modelle behaupten Aktionen, die sie nicht ausgeführt haben. Gegenmittel: feste Befehle
  ohne Modell fürs Board, Erfolgsmeldung nur nach echtem Werkzeugaufruf.
- Mehr Agenten, mehr Last auf dem Arbeitsspeicher: Agenten laufen nacheinander, nicht parallel.

## Offen für Master
- Meilenstein nennen und M14.x in die Checkliste aufnehmen lassen.
- Standard-Farben der vier Kugeln und ob die Meeting-Ansicht auf den zweiten Bildschirm soll.
