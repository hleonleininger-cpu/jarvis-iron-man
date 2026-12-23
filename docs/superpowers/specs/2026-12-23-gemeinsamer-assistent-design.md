# Gemeinsamer Assistent: JARVIS mit den Stärken von Ultron

Stand: 2026-12-23. **Status: überholt, nicht umsetzen.** Der Entwurf ging von `main` (M1d) aus.
Der Branch `claude/m14-team` ist viel weiter (Stimme, Wake-Word, HUD, PC-Steuerung, Mac). Ein neuer
Plan muss dort ansetzen (`docs/STAND.md`, `docs/CHECKLISTE.md`). Gültig bleibt nur die Entscheidung
des Nutzers vom 2026-12-23: Cloud-Modelle sind erlaubt.

## Ziel und Grund
Ein Assistent, mit dem der Nutzer auf seinem Windows-PC spricht und der dort Dinge erledigt.
Bis er das kann, nutzt der Nutzer OpenUltron getrennt.

## Ziele
- Sprache rein und raus, später Wake-Word.
- Sofortbefehle (Lautstärke, Medien, Programme öffnen) ohne KI-Aufruf.
- PC-Steuerung mit Rückfrage vor Senden, Kaufen, Löschen.
- Jede Etappe ist allein benutzbar.

## Nicht-Ziele (vorerst)
Handy-App, Orb/HUD, Telegram, Voice-ID, Gmail, weitere Sprachen.

## Scheitern wäre
- Eine Aktion mit Außenwirkung läuft ohne Bestätigung oder am Audit-Log vorbei.
- Inhalte gehen an die Cloud, ohne dass der Nutzer es merkt.
- Zwei Systeme nebeneinander mit eigenem Zustand.

## Vorgaben
- Regeln aus `CLAUDE.md`: Schichten, keine neuen Abhängigkeiten ohne Rückfrage, keine Secrets
  in Repo, Logs, Audit; Audit ohne Nachrichteninhalte.
- Server bleibt auf localhost/Tailnet (ADR-003).
- Neu: Cloud-Modelle sind erlaubt (Entscheidung des Nutzers vom 2026-12-23).

## Ansätze
| Ansatz | Vorteil | Nachteil |
|---|---|---|
| A: JARVIS als Basis, Fähigkeiten von Ultron schrittweise nachbauen oder gezielt übernehmen | Bestätigung, Audit, Tests bleiben; überschaubar | Funktionen kommen später |
| B: Ultron als Basis, JARVIS-Regeln einbauen | sofort viele Funktionen | rund 190.000 Zeilen fremder Code, Sicherheitsregeln nachträglich |
| C: beide parallel, per Schnittstelle verbunden | wenig Arbeit am Anfang | zwei Zustände, widerspricht den Regeln |

Gewählt: **A** (Vorschlag, mit der Antwort „Cloud erlaubt“ angenommen).
Übernommener Ultron-Code steht unter Apache 2.0 und wird mit Herkunft gekennzeichnet.

## Modelle
- Standard bleibt lokal (Ollama).
- Cloud nur für schwere Aufgaben, und zwar sichtbar: wenn der Nutzer es verlangt oder ein
  Werkzeug es fest vorsieht (PC-Steuerung). Kein stilles Ausweichen bei Fehlern.
- Jede Cloud-Anfrage meldet sich mit einem Hinweis; das Audit nennt das Modell wie bisher.
- Anbieter über `jarvis.toml` (OpenAI-kompatible Adresse und Modellname), Schlüssel im
  Schlüsselbund (ADR-006). Ohne Eintrag bleibt alles lokal. Keine neue Abhängigkeit nötig.
- Vor dem Code: ADR-009 schreiben, ADR-003 und `CLAUDE.md` anpassen.

## Etappen
1. **Cloud-Modell wählbar und Sprechen per Tastendruck.** `jarvis voice`: Taste halten,
   sprechen, Antwort hören. Neues Modul `voice`, nutzt `agent`, nie umgekehrt. Spracherkennung
   und Sprachausgabe laufen lokal. Rückfragen werden angezeigt und per Tastatur beantwortet;
   gesprochenes „ja“ zählt noch nicht. Abhängigkeiten (Aufnahme, Erkennung, Ausgabe) werden
   vor dem Einbau einzeln zur Freigabe vorgelegt.
2. **Wake-Word** „Jarvis“, lokal.
3. **Sofortbefehle:** MCP-Server `pc` mit Risikoklassen. Ein fester Befehlsabgleich ruft das
   Werkzeug ohne Modell auf, durch dasselbe Gate und Audit.
4. **PC-Steuerung:** eigenes Design vor dem Bau. Offener Punkt: Die Policy bewertet heute je
   Werkzeug; ein Klick auf „Senden“ und einer auf „Öffnen“ brauchen verschiedene Bewertungen.
   Zahlungen bleiben DENY.

## Fertig heißt
pytest, ruff, pyright ohne Fehler, plus Funktionstest am PC des Nutzers. Sprache und
PC-Steuerung lassen sich im Cloud-Container nicht prüfen.

## Dem Umsetzer überlassen
Bibliotheksauswahl zur Vorlage, Tastenbelegung, Aufteilung innerhalb der Module.
