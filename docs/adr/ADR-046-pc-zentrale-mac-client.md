# ADR-046: Der PC ist Zentrale und Gehirn, der Mac ist Client

**Status:** angenommen (Master, 27.12.2026, verbindlich). Ersetzt ADR-032.

## Entscheidung
- Auf dem PC laufen alle zentralen Prozesse: Intelligenz, Agenten, KI-Orchestrierung,
  Aufgabenverarbeitung, Gedächtnis und Ausführung.
- Der Mac ist ausschließlich Sprach- und Anzeige-Client: Er nimmt Sprache an, spricht Antworten und
  zeigt das Gehirn (Holographic Core).
- Der Mac ist nicht die Zentrale und keine nötige Abhängigkeit für den Betrieb des PC.

## Stand im Code (vor der Prüfung)
Heute gilt noch der Aufbau nach ADR-032: Der Mac hat einen eigenen Core mit Modell und eigenen Daten
und schickt nur Einzelaufträge an den PC (`pcnode`). Die Entscheidung ist damit **noch nicht
umgesetzt**. Prüfung und Umstellungsplan folgen als Abschnitt in diesem Dokument.

## Folgen, die vor dem Umbau zu klären sind
- Ist der PC aus, hat der Mac als reiner Client keine Antworten.
- Bildschirm und Kamera gibt es heute nur am Gerät selbst (ADR-036, ADR-041). Ein Client, der den PC
  benutzt, gilt als anderes Gerät.
- Daten, die heute am Mac liegen, müssen zum PC. Nichts wird gelöscht.
Sicherheitsgrenzen ändern sich nur mit Masters ausdrücklicher Freigabe.

## Technische Anforderungen (Architekt, 27.12.2026)
Alle Punkte sind Vorgaben für die Umsetzung. Nachgewiesen ist davon noch nichts.

### PC-Eigenständigkeit
- Alle zentralen Prozesse laufen auf dem PC, darunter Agenten, KI-Orchestrierung, Gedächtnis und
  Aufgabenverarbeitung.
- Der PC arbeitet ohne eingeschalteten oder verbundenen Mac.
- Fällt der Mac aus, laufen Aufgaben auf dem PC ungestört weiter.

### Mac-Client
- Mikrofon und Spracheingabe, Weckwort nach den bestehenden Freigaben.
- Sprachausgabe über die Lautsprecher des Mac.
- Holographic Core und Darstellung des Gehirns.
- Anzeige von JARVIS-Status und Agentenaktivität.
- Keine zweite Zentrale und kein eigenes, für den Betrieb nötiges Gedächtnis.

### Verbindung und Abgleich
- Verbindung über die bestehende Netzarchitektur.
- Bei Verbindungsverlust arbeitet der PC weiter; der Mac zeigt eindeutig „offline“.
- Nach dem Wiederverbinden übernimmt der Mac den aktuellen Stand des PC. Der PC führt.
- Verspätete oder wiederholte Nachrichten führen keine Aufgabe doppelt aus.

### Datenmigration
- Alle Daten und Abhängigkeiten des Mac-Core erfassen (Inventar).
- Jedes Element bekommt ein Ziel: auf den PC, Funktion des Clients oder begründet nicht übernommen.
- Migrationsplan mit Integritätsprüfung.
- Quelldaten bleiben unverändert, bis die Übertragung nachweislich gelungen ist.
- Nichts löschen oder überschreiben, bevor die Übertragung geprüft und ein Rückweg beschrieben ist.
  Danach bleibt für jedes Löschen Masters Freigabe nötig (CLAUDE.md).

### Sicherheit
- Die Grenzen localhost und Tailnet (ADR-003) bleiben.
- Keine neuen Ports, Berechtigungen oder Vertrauensbeziehungen ohne Freigabe.
- Anmeldung und Schutz der Verbindung zwischen PC und Mac prüfen.
- Keine persönlichen Daten oder Geheimnisse unkontrolliert übertragen oder protokollieren.

## Abnahmekriterien
Je Kriterium getrennt festhalten: automatisierter Test, Simulation (echte Prozesse auf einem
Rechner oder Attrappen), Gerätetest. Nur ein Gerätetest mit PC und Mac schließt ein Kriterium ab.

| Nr. | Kriterium | Automatisiert | Simulation | Gerät |
|---|---|---|---|---|
| 1 | Der PC startet und arbeitet ohne Mac | NOT STARTED | NOT STARTED | BLOCKED |
| 2 | Mac wird während einer laufenden PC-Aufgabe getrennt | NOT STARTED | NOT STARTED | BLOCKED |
| 3 | Die PC-Aufgabe läuft trotz Mac-Ausfall zu Ende | NOT STARTED | NOT STARTED | BLOCKED |
| 4 | Der Mac verbindet sich neu und zeigt den aktuellen Stand | NOT STARTED | NOT STARTED | BLOCKED |
| 5 | Ein PC-Neustart stellt einen stimmigen Stand wieder her | NOT STARTED | NOT STARTED | BLOCKED |
| 6 | Wiederholte Nachrichten erzeugen keine doppelten Aufgaben | NOT STARTED | NOT STARTED | BLOCKED |
| 7 | Ist der PC nicht erreichbar, zeigt der Mac eindeutig „offline“ | NOT STARTED | NOT STARTED | BLOCKED |
| 8 | Migration durch Inventar und Integritätsprüfung belegt | NOT STARTED | NOT STARTED | BLOCKED |
| 9 | Sicherheits- und Berechtigungsgrenzen sind unverändert | NOT STARTED | NOT STARTED | BLOCKED |

BLOCKED: PC-Gerätetests sind bis auf Weiteres ausgesetzt (Testregel in CLAUDE.md).

## Abgleich mit bestehenden Entscheidungen
ADR-046 ist für die Aufteilung zwischen PC und Mac maßgeblich.

| ADR | Widerspruch oder Abhängigkeit | Nötige Anpassung |
|---|---|---|
| 032 (ersetzt) | Mac ist Zentrale mit Gedächtnis, Audit, Policy, Geheimnissen und Mac-Werkzeugen; PC-Aufträge sind Einzelaufträge über `pcnode`; bei PC aus übernimmt ein Modell am Mac | Zentrale zum PC; Mac-Rückfallmodell entfällt; Verbleib von Schlüsselbund-Einträgen und Mac-Werkzeugen klären |
| 034 (Vorschlag) | Spiegel läuft vom Mac zum PC und setzt voraus, dass der Mac die Aktivität erzeugt | Richtung und Zweck neu: Der Mac zeigt den Stand des PC. Das HUD spricht nach ADR-024 nur mit localhost, dafür braucht es eine eigene Lösung |
| 036 | „Bildschirm lesen an“ gilt nur am selben Rechner | Am PC unverändert. Ein Mac-Client gilt für den PC als anderer Rechner; den Mac-Bildschirm kann der PC-Core nicht lesen |
| 041 | Foto ohne Rückfrage nur im Sprachgespräch am selben Rechner; ein Client auf anderem Gerät fragt | Die Kamera sitzt am Mac, das Gehirn am PC. Ohne Masters Ja bleibt es bei der Rückfrage, und der Weg für das Bild fehlt noch |

### Betroffene Mac-Funktionen
Kamera und Weckwort-Regel, Bildschirm lesen am Mac, Lautstärke, Fenster und Apps am Mac, freie
Befehle am Mac, Benachrichtigungen und Kalender mit Geheimnissen aus dem Schlüsselbund des Mac.

## Offene Architekturfragen
1. Wo wird Sprache in Text umgewandelt und erzeugt: am Mac (nur Text über das Netz) oder am PC
   (Ton über das Netz)?
2. Was soll der Mac können, wenn der PC aus ist: nur „offline“ anzeigen oder einfache lokale
   Befehle (etwa Lautstärke)?
3. Darf der PC auf dem Mac etwas ausführen (Apps, Lautstärke)? Das wäre ein neuer Weg und eine neue
   Vertrauensbeziehung.
4. Kamera: Bild zum PC, Auswertung am Mac oder Funktion ruht?
5. Rückfragen, die am Mac offen sind, wenn die Verbindung abbricht: ablehnen (Vorschlag) oder warten?
6. Braucht die Verbindung vom Mac zum PC ein eigenes Token? Heute ist es im Tailnet abgeschaltet.

Fragen 3, 4 und 6 ändern Sicherheitsgrenzen und brauchen Masters Ja.
