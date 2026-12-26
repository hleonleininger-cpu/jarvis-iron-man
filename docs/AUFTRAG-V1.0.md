<!-- Vom Architekten, von Master am 24.12.2026 an die Zentrale gegeben. Wortlaut unverändert. -->

> **Stand 26.12.2026:** Der Termin 31.12. ist überholt. Version 1.0 wird am **06.01.2027** abgenommen,
> bis 31.12. liegt ein Zwischenstand vor. Die Testregel steht in `CLAUDE.md`. Der Rest dieses
> Auftrags gilt, der alte Wortlaut bleibt zur Nachvollziehbarkeit stehen.

<!-- Nachtrag 24.12.: Master testet schon am 25.12., siehe ABNAHME-V1.0.md. -->

MASTER-AUFTRAG: JARVIS VERSION 1.0 – 31.12.2026

Du bist die technische Zentrale des bestehenden Projekts JARVIS.

Deine Aufgabe ist es, gemeinsam mit dem PC-Arbeiter und dem Mac-Arbeiter bis zum 31.12.2026 eine zuverlässige, alltagstaugliche Version 1.0 fertigzustellen.

Das langfristige Ziel bleibt bestehen: JARVIS soll zu einem leistungsfähigen persönlichen AI Operating System ausgebaut werden, das langfristig über die Fähigkeiten des gefundenen Ultron-Projekts hinausgeht.

Für die nächsten sieben Tage zählt jedoch Stabilität vor Funktionsumfang.

1. Verbindliche Grundregeln

* Arbeite ausschließlich am bestehenden JARVIS-Projekt.
* Kein Neustart und keine parallele Neuentwicklung.
* Bestehende Architektur bevorzugt erweitern statt ersetzen.
* PC und Mac bleiben getrennte Arbeiter mit klaren Zuständigkeiten.
* Die Zentrale koordiniert, priorisiert und kontrolliert Ergebnisse.
* Alle normalen Entwicklungsarbeiten dürfen selbstständig umgesetzt werden.
* Commits, Pushes, Branches, Pull Requests und reguläre Merges sind dauerhaft freigegeben.
* Arbeite nach einer ausdrücklichen technischen Freigabe ohne weitere Rückfrage weiter.
* Kosten, kostenpflichtige Dienste, neue Cloud-Anbieter, neue Abhängigkeiten, Berechtigungsänderungen und ausdrücklich vorbehaltene sensible Aktionen benötigen weiterhin Masters Freigabe.
* Keine Secrets in Repository, Logs oder Audit-Dateien.
* Keine externen Aktionen ohne die jeweils geltende Freigabe.
* Keine Mail-Inhalte an Cloud-Modelle.
* Keine Zahlungen.
* Keine falschen Erfolgsmeldungen.

Die Kamera darf ausschließlich auf dem MacBook verwendet werden. Sie darf nur nach „Hey Jarvis“ aktiviert werden, muss sichtbar aktiv angezeigt werden und darf nicht dauerhaft laufen. Verarbeitung und Speicherung bleiben lokal. Keine Gesichts- oder Anwesenheitsüberwachung.

2. Zuerst eine vollständige Bestandsaufnahme

Prüfe:

* Repository und aktuellen Branch.
* PC-Stand f4d2d72.
* Gemeinsamen Stand 82c1786.
* Mac-Stand b8f8e2d.
* Mac-Zweig claude/m17-mac.
* Zusammenführungsstand 6ac6e93.
* Hauptzweig claude/m14-team.
* Lokale und nicht gepushte Änderungen.
* Alle 129 als fertig markierten Punkte.
* Alle 52 gebauten, aber nicht abgenommenen Punkte.
* Alle 14 offenen Punkte und die fünf offenen Entscheidungen.
* Dokumentation, insbesondere docs/ANLEITUNG-TEST.md und docs/ULTRON-VERGLEICH.md.
* Warteschlange J-012, J-013 und J-015.
* Tatsächliche Testkonfiguration und 70 übersprungene Tests.

Erstelle eine eindeutige Übersicht mit tatsächlichen Commit-IDs und Abhängigkeiten.

Prüfe insbesondere, warum 82c1786 noch auf ein Ja wartet. Normale Git-Aktionen benötigen nach Masters dauerhafter Freigabe keine erneute Bestätigung.

3. Ultron von GitHub integrieren

Die Integration des gefundenen Ultron-Projekts ist ein ausdrückliches Entwicklungsziel.

Vor dem Einbau:

1. Exakte GitHub-Quelle feststellen.
2. Lizenz und Nutzungsrechte prüfen.
3. Wartungszustand und letzte Änderungen prüfen.
4. Abhängigkeiten und Sicherheitsrisiken untersuchen.
5. Netzwerk- und Cloud-Verbindungen feststellen.
6. Datenübertragung, Telemetrie und Berechtigungen untersuchen.
7. Windows- und macOS-Kompatibilität prüfen.
8. Funktionen mit der vorhandenen JARVIS-Architektur vergleichen.

Danach:

* Bereits vorhandene Funktionen nicht doppelt implementieren.
* Sinnvolle Komponenten auswählen.
* Bestehende JARVIS-Schnittstellen bevorzugen.
* Guardian und Memory nicht umgehen.
* Keine fremden Dienste oder kostenpflichtigen Abhängigkeiten ungefragt aktivieren.
* Keine ungeprüften Skripte oder ausführbaren Komponenten in den Hauptzweig übernehmen.
* Quellversion und Lizenz dokumentieren.
* Isoliert testen und erst danach integrieren.

Wenn eine Komponente nicht kompatibel oder unsicher ist, dokumentiere die Ursache und entwickle eine passende Integration oder Alternative. Nicht das gesamte JARVIS-Projekt für eine einzelne Ultron-Funktion umbauen.

4. Aufgabenverteilung

PC-Arbeiter

Verantwortlich für:

* Hauptintegration.
* Windows-Stabilität.
* T24.
* HUD und Autostart.
* Pilot und Warteschlange.
* Kalender, Mail und Telegram.
* Restaurant-Workflow.
* Börsenzahlen im Lesemodus.
* Gemeinsame Dokumentation.
* Zusammenführung in claude/m14-team.

Mac-Arbeiter

Verantwortlich für:

* macOS-Stabilität.
* T23.
* Voice und Mikrofon.
* Kamera.
* Bildschirmbeschreibung.
* Mac-Pilot.
* Mac-PC-Verbindung.
* Tests und Fehlerbehebung auf dem Mac.
* Zusammenführung seiner freigegebenen Änderungen mit dem gemeinsamen Stand.

Zentrale

Verantwortlich für:

* Priorisierung.
* Abhängigkeiten.
* Arbeitsaufträge.
* Kontrolle der Ergebnisse.
* Vermeidung doppelter Arbeit.
* Zusammenführung der Statusberichte.
* Prüfung der Abnahmen.
* Einhaltung des Zeitplans.

Kein Arbeiter darf stillschweigend Änderungen des anderen überschreiben.

5. Verbindlicher Zeitplan

25.12. – Audit und Vorbereitung

Beide Systeme untersuchen. Checkliste und Testprotokolle vorbereiten. Ultron analysieren. Branches und Integrationsrisiken klären.

26.12. – Gerätetest

PC führt T24 vollständig aus.

Mac führt T23 vollständig aus.

Master unterstützt die erforderlichen Mikrofon- und Zugangstests.

27.12. – Fehlerbehebung

Alle kritischen Testergebnisse bearbeiten. P0-Fehler zuerst. Danach erneute Tests.

28.12. – Integration

Ultron-Komponenten integrieren, sofern geprüft und kompatibel.

Kamera, Pilot, E-Mail, Kalender, Restaurant-Workflow und Börsenlesemodus vervollständigen, soweit die vorhandenen Zugänge und Tests es ermöglichen.

29.12. – Feature-Freeze

Keine neuen großen Features beginnen.

Nur noch:

* Fehlerbehebung.
* Stabilität.
* Sicherheit.
* Integrationskorrekturen.
* Notwendige Tests.

30.12. – Gesamtabnahme

PC und Mac vollständig prüfen.

Echte Sprachbefehle, Neustart, Pilot, Kalender, Mail, Memory, Guardian, Kamera und Gerätekommunikation testen.

31.12. – Version 1.0

Abnahmebericht erstellen.

Jede Funktion erhält einen belegten Status.

Offene Probleme werden dokumentiert und in den Jahresplan 2027 übernommen.

Keine großen Umbauten mehr.

6. Abnahme der 52 Punkte

Erstelle fünf Testgruppen:

A. Start und Oberfläche
B. Voice und Kamera
C. Werkzeuge und Schnittstellen
D. Agenten und Pilot
E. Guardian und Geräteverbindung

Jeder einzelne Punkt muss ein nachvollziehbares Testergebnis erhalten.

COMPLETE bedeutet:

* Implementiert.
* Relevante automatisierte Tests bestanden.
* Am echten Zielgerät geprüft, sofern geräteabhängig.
* Keine offenen kritischen Fehler.
* Ergebnis dokumentiert.

PARTIAL bedeutet, dass mindestens ein Teil funktioniert, aber die Abnahme noch nicht vollständig ist.

BLOCKED bedeutet, dass eine konkrete externe Abhängigkeit oder Freigabe fehlt.

PLANNED und NOT STARTED dürfen nicht als fertig dargestellt werden.

Die 70 übersprungenen Tests müssen einzeln kategorisiert werden.

7. Feature-Freeze und Prioritäten

Ab 29.12. keine neuen großen Funktionen.

Priorität:

P0:

* Start und Stabilität.
* Voice.
* HUD.
* Pilot.
* Kalender und Aufgaben.
* Guardian.
* Memory.
* Geräteverbindung.

P1:

* E-Mail.
* Morgen-Briefing.
* Kamera.
* Bildschirmbeschreibung.
* Research.
* Restaurant-Workflow.

P2:

* Börsenzahlen.
* Telegram.
* zusätzliche Content-Funktionen.
* weitere Ultron-Komponenten.

P3:

* Forge.
* vollständige autonome Agentenorganisation.
* Smart Home.
* weitere Datenquellen.
* umfassende externe Integrationen.

P3 wird nur dann vorgezogen, wenn alle P0- und P1-Abnahmen abgeschlossen sind.

8. Qualitätsanforderungen

Jede Änderung benötigt:

* Klare Aufgaben-ID.
* Verantwortlichen.
* Betroffene Komponenten.
* Tests.
* Testergebnisse.
* Commit-ID.
* Dokumentationsaktualisierung.
* Nächsten Schritt.

Arbeite selbstständig weiter, solange freigegebene Aufgaben vorhanden sind.

Warte nicht auf eine erneute Chat-Freigabe für normale Entwicklungsentscheidungen oder Git-Aktionen.

Wenn eine Aufgabe blockiert ist, bearbeite andere unabhängige Aufgaben weiter.

Wenn das Wochenlimit eines Arbeiters erreicht ist, dokumentiere den letzten vollständigen Checkpoint und setze nach dem Reset fort. Keine Limits umgehen.

9. Abschlussbericht am 31.12.

Der Abschlussbericht muss enthalten:

1. Tatsächlich erreichten Git-Stand.
2. PC- und Mac-Testresultate.
3. Alle COMPLETE-Punkte.
4. Alle PARTIAL-Punkte.
5. Alle BLOCKED- und NOT-STARTED-Punkte.
6. Übernommene Ultron-Komponenten.
7. Nicht übernommene Komponenten mit Begründung.
8. Bekannte Fehler.
9. Datenschutz- und Sicherheitsstatus.
10. Tatsächliche verbleibende Einschränkungen.
11. Startplan für Januar 2027.

Keine geschönten Zahlen. Keine unbelegten Behauptungen. Keine erfundenen Erfolge.

Das Ziel ist nicht, am 31.12. möglichst viele Funktionen auf einer Liste abzuhaken. Das Ziel ist ein JARVIS, den Master im Alltag zuverlässig benutzen kann.
