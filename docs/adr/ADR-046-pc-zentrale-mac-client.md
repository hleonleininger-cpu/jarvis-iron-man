# ADR-046: Der PC ist Zentrale und Gehirn, der Mac ist Client

**Status:** angenommen (Master, 27.12.2026, verbindlich). Ersetzt ADR-032.

## Entscheidung
- Auf dem PC laufen alle zentralen Prozesse: Intelligenz, Agenten, KI-Orchestrierung,
  Aufgabenverarbeitung, Gedächtnis und Ausführung.
- Der Mac ist ausschließlich Sprach- und Anzeige-Client: Er nimmt Sprache an, spricht Antworten und
  zeigt das Gehirn (Holographic Core).
- Der Mac ist nicht die Zentrale und keine nötige Abhängigkeit für den Betrieb des PC.
- Ergänzt am 27.12.2026: Ist der PC aus oder nicht erreichbar, hat der Mac zusätzlich einen lokalen
  **Reisemodus** (Entscheidung 2 unten). Er ist eine Betriebsart desselben JARVIS, keine zweite
  Zentrale. Wo ältere Sätze in diesem Dokument dem widersprechen, gilt diese Ergänzung.

## Stand im Code (vor der Prüfung)
Heute gilt noch der Aufbau nach ADR-032: Der Mac hat einen eigenen Core mit Modell und eigenen Daten
und schickt nur Einzelaufträge an den PC (`pcnode`). Die Entscheidung ist damit **noch nicht
umgesetzt**. Prüfung und Umstellungsplan folgen als Abschnitt in diesem Dokument.

## Folgen, die vor dem Umbau zu klären sind
- Ist der PC aus, arbeitet der Mac im Reisemodus (siehe Entscheidung 2).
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
- Keine dauerhafte zweite Zentrale. Das lokale Gedächtnis des Reisemodus ist vorläufig und wird
  mit dem PC abgeglichen; der PC braucht es nicht.

### Verbindung und Abgleich
- Verbindung über die bestehende Netzarchitektur.
- Bei Verbindungsverlust arbeitet der PC weiter; der Mac zeigt eindeutig, dass er vom PC getrennt
  ist und im Reisemodus läuft.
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
| 7 | Ist der PC nicht erreichbar, zeigt der Mac eindeutig „getrennt, Reisemodus“ | NOT STARTED | NOT STARTED | BLOCKED |
| 8 | Migration durch Inventar und Integritätsprüfung belegt | NOT STARTED | NOT STARTED | BLOCKED |
| 9 | Sicherheits- und Berechtigungsgrenzen sind unverändert | NOT STARTED | NOT STARTED | BLOCKED |

BLOCKED: PC-Gerätetests sind bis auf Weiteres ausgesetzt (Testregel in CLAUDE.md).

## Abgleich mit bestehenden Entscheidungen
ADR-046 ist für die Aufteilung zwischen PC und Mac maßgeblich.

| ADR | Widerspruch oder Abhängigkeit | Nötige Anpassung |
|---|---|---|
| 032 (ersetzt) | Mac ist Zentrale mit Gedächtnis, Audit, Policy, Geheimnissen und Mac-Werkzeugen; PC-Aufträge sind Einzelaufträge über `pcnode`; bei PC aus übernimmt ein Modell am Mac | Zentrale zum PC; das Modell am Mac bleibt nur für den Reisemodus; Verbleib von Schlüsselbund-Einträgen und Mac-Werkzeugen klären |
| 034 (Vorschlag) | Spiegel läuft vom Mac zum PC und setzt voraus, dass der Mac die Aktivität erzeugt | Richtung und Zweck neu: Der Mac zeigt den Stand des PC. Das HUD spricht nach ADR-024 nur mit localhost, dafür braucht es eine eigene Lösung |
| 036 | „Bildschirm lesen an“ gilt nur am selben Rechner | Am PC unverändert. Ein Mac-Client gilt für den PC als anderer Rechner; den Mac-Bildschirm kann der PC-Core nicht lesen |
| 041 | Foto ohne Rückfrage nur im Sprachgespräch am selben Rechner; ein Client auf anderem Gerät fragt | Die Kamera sitzt am Mac, das Gehirn am PC. Ohne Masters Ja bleibt es bei der Rückfrage, und der Weg für das Bild fehlt noch |

### Betroffene Mac-Funktionen
Kamera und Weckwort-Regel, Bildschirm lesen am Mac, Lautstärke, Fenster und Apps am Mac, freie
Befehle am Mac, Benachrichtigungen und Kalender mit Geheimnissen aus dem Schlüsselbund des Mac.

## Sechs Entscheidungen (27.12.2026, vom Architekten formuliert, von Master übergeben)
Sie beantworten die sechs Fragen, die hier vorher offen standen. Umgesetzt ist davon nichts. Jede
Änderung an einer Sicherheitsgrenze braucht vor dem Bau Masters ausdrückliches Ja.

### 1. Spracherkennung
- Normalbetrieb: Der Mac nimmt auf, der PC erkennt und verarbeitet. Das Weckwort darf der Mac lokal
  erkennen.
- Reisemodus: Der Mac erkennt selbst, lokal, soweit die vorhandenen Komponenten das können.
- Heute: Die Erkennung läuft im Sprachclient (`jarvis_voice/engines/whisper.py`) auf dem Gerät, auf
  dem er gestartet ist. Ton über das Netz zum PC gibt es nicht; das ist neu zu bauen.

### 2. Reisemodus auf dem Mac
- Lokales Modell, Spracheingabe und -ausgabe, ohne Internet nutzbar.
- Nur freigegebene lokale Funktionen; ein lokales Gedächtnis für diese Zeit.
- PC-Agenten, PC-Dateien und PC-Ressourcen erscheinen als „nicht verfügbar“.
- Nach dem Wiederverbinden: Aufgaben, Erinnerungen und Gedächtnisänderungen abgleichen. Konflikte
  (auch: auf einer Seite gelöscht, auf der anderen geändert) erkennen und sichtbar behandeln, nichts
  doppelt. Danach führt wieder der PC. Nichts löschen, bevor der Abgleich geprüft ist.
- Umsetzung mit den vorhandenen Speichern, kein zweites State-System (CLAUDE.md).

### 3. Der PC darf freigegebene Aktionen auf dem Mac ausführen
- Erst nach ausdrücklicher Einrichtung, nur aus einer festen Liste (etwa erlaubte Apps öffnen).
- Keine freie Fernsteuerung, keine selbst erweiterten Rechte, jede Aktion im Audit ohne Inhalte.

### 4. Kamera am Mac, Analyse auf dem PC
- Aktivierung nur nach bewusster Freigabe, sichtbare Anzeige am Mac, keine Speicherung ohne
  gesonderte Freigabe, keine dauerhafte Überwachung.
- Das Bild geht nur verschlüsselt an den PC und wird dort lokal ausgewertet, nie extern.
- Reisemodus: Auswertung lokal am Mac, mit denselben Grenzen.

### 5. Offene Rückfragen bei Verbindungsabbruch
- Der PC speichert offene Rückfragen zentral; der Mac darf den letzten bekannten Stand zeigen.
- Nach dem Wiederverbinden abgleichen, doppelte Ausführung verhindern, Veraltetes erkennen und neu
  fragen. Sichtbar ist, ob noch eine Antwort gebraucht wird.
- Heute: Rückfragen liegen nur im Arbeitsspeicher (`agent/confirmation.py`, `ConfirmationBroker`) und
  sind nach einem Neustart weg. Vorschlag: Eine veraltete Rückfrage gilt nie als Ja.

### 6. Eigenes Geräte-Token
- An das Gerät gebunden, sicher gespeichert (Schlüsselbund), widerrufbar und erneuerbar.
- Ohne gültiges Token keine Verbindung. Nie in Git, Logs oder ungeschützten Dateien.
- ADR-003 (localhost und Tailnet) bleibt. Die technische Lösung wird vorher auf Risiken geprüft.

## Widersprüche, die diese Entscheidungen auslösen
| Womit | Widerspruch | Was nötig ist |
|---|---|---|
| ADR-041 | „Bewusste Freigabe“ gegen Masters Regel „nach Hey Jarvis und eigenem Kamerasatz ohne Rückfrage“; außerdem gilt sie nur am selben Rechner | Master klärt, ob Weckwort plus Kamerasatz als Freigabe zählt, auch wenn das Bild zum PC geht |
| ADR-041, ADR-036 | Ein Mac-Client ist für den PC ein anderes Gerät | Neue, eng begrenzte Vertrauensregel mit Masters Ja |
| Einstellung `phone_token = false` (Master, 17.12.) | „Keine Verbindung ohne gültiges Token“ | Klären, ob das nur für den Mac gilt oder auch für das iPhone |
| ADR-032, `pcnode` | Bisher führt nur der Mac etwas am PC aus; der Weg PC → Mac ist neu | Eigenes ADR mit Aktionsliste und Rückfrage-Regeln |
| ADR-034 | Der Spiegel überträgt nur Anzeige-Zustände, keinen Abgleich | Abgleich getrennt entwerfen, Spiegel nicht dafür erweitern |
| ADR-035 | Ist ein Cloud-Modell Hauptmodell, ist „Reisemodus vollständig lokal“ nicht von selbst erfüllt | Master klärt, ob der Reisemodus mit Internet das Cloud-Modell nutzen darf (Vorschlag: nein) |
| CLAUDE.md „keine parallelen State-Systeme“ | Eigenes Gedächtnis im Reisemodus | Gleiche Speicher und Formate, Abgleich statt zweitem System |

## Zusätzliche Abnahmekriterien
Gleiche Regel wie oben: nur ein Gerätetest schließt ab.

| Nr. | Kriterium | Automatisiert | Simulation | Gerät |
|---|---|---|---|---|
| 10 | Normalbetrieb: Ton vom Mac wird am PC erkannt | NOT STARTED | NOT STARTED | BLOCKED |
| 11 | Reisemodus: Sprache rein und raus, ohne PC und ohne Internet | NOT STARTED | NOT STARTED | BLOCKED |
| 12 | PC-Ressourcen erscheinen im Reisemodus als nicht verfügbar | NOT STARTED | NOT STARTED | BLOCKED |
| 13 | Abgleich ohne Verlust und ohne Doppelte, Konflikte sichtbar | NOT STARTED | NOT STARTED | BLOCKED |
| 14 | Der PC kann am Mac nur, was auf der Liste steht; alles steht im Audit | NOT STARTED | NOT STARTED | BLOCKED |
| 15 | Kamerabild verschlüsselt zum PC, Anzeige sichtbar, nichts gespeichert | NOT STARTED | NOT STARTED | BLOCKED |
| 16 | Offene Rückfrage überlebt Abbruch und Neustart; Veraltetes führt nichts aus | NOT STARTED | NOT STARTED | BLOCKED |
| 17 | Ohne, mit falschem oder widerrufenem Token keine Verbindung; Token nie im Log | NOT STARTED | NOT STARTED | BLOCKED |

## Umsetzungsschritte (Reihenfolge, noch nicht freigegeben)
| Schritt | Inhalt | Kriterien | Masters Ja nötig |
|---|---|---|---|
| S1 | Sicherheitsentwurf für Token, Aktionsliste und Kameraweg | 9, 17 | zum Entwurf nein |
| S2 | Geräte-Token bauen, standardmäßig aus | 17 | ja, zum Einschalten |
| S3 | Offene Rückfragen dauerhaft speichern, Doppelschutz | 6, 16 | nein, solange nur strenger |
| S4 | Mac als Client am PC-Core, PC läuft ohne Mac | 1 bis 5, 7, 10 | ja |
| S5 | Inventar, Migration mit Prüfung, Quelle bleibt liegen | 8 | ja |
| S6 | Reisemodus und Abgleich | 11 bis 13 | ja |
| S7 | Aktionen PC → Mac | 14 | ja |
| S8 | Kamerabild zum PC | 15 | ja |

## Noch offene Fragen
1. Zählt „Hey Jarvis“ plus Kamerasatz als bewusste Freigabe, auch wenn das Bild zum PC geht?
2. Darf der Reisemodus bei vorhandenem Internet das Cloud-Modell nutzen?
3. Gilt die Token-Pflicht auch für das iPhone?
4. Welche Aktionen stehen am Anfang auf der Liste für den Mac?
5. Gewinnt bei einem Abgleich-Konflikt der PC, oder wird jedes Mal gefragt (Vorschlag: fragen, beides
   behalten)?
