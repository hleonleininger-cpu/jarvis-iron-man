# Abnahme 1.0: neun Prüfungen (Auftrag des Architekten)

Angenommen sind die neun Abnahmekriterien aus ADR-046. Meint der Architekt andere, bitte den Wortlaut
nennen. Höchstens 30 Minuten am Tag. Ablauf und Vorbereitung: `TESTPLAN-30-MIN.md`.

Status: COMPLETE, PARTIAL, PLANNED, NOT STARTED, BLOCKED. „Automatisch“ heißt Tests mit Attrappen oder
lokalen Prozessen; sie ersetzen den Gerätetest nicht.

Reihenfolge nach Risiko und Abhängigkeit: zuerst der Zugang (9), weil ohne ihn alles andere sinnlos ist;
Datenverlust (8) erst, wenn die Verbindung trägt.

| Reihe | Nr. | Test | Schritte | Erwartet | Automatisch | Am Gerät |
|---|---|---|---|---|---|---|
| 1 | 9 | Sicherheitsgrenzen | Schlüssel an; Aufruf ohne und mit falschem Schlüssel; Not-Aus vom Mac und iPhone | Abgelehnt; PC stoppt | `test_geraete`, `test_zentrale_review` | PARTIAL (Ablehnung und Mac bestanden 28.12., iPhone zurückgestellt (Master, 29.12.)) |
| 2 | 1 | PC ohne Mac | Mac aus; am PC Frage und Erinnerung | Beides geht | vorhandene Core-Tests | PARTIAL (PC-Test 28.12. ohne Mac als Client, nicht mit ausgeschaltetem Mac) |
| 3 | 7 | Mac zeigt „offline“ | PC-Core beenden; Anzeige und Sprache am Mac ansehen | „Getrennt“, keine falsche Antwort | `test_reisemodus`, HUD-Tests | NOT STARTED |
| 4 | 2 | Mac während Aufgabe trennen | Lange Aufgabe am Mac starten, WLAN aus | Am PC kein Abbruch | `test_zentrale_review` (Aufgabe ohne Client) | PARTIAL (31.12.: WLAN rund 26 s aus, während JARVIS sprach; kein Abbruch, nichts doppelt, keine Fehler; die Aufgabe am PC war dabei praktisch fertig, lange Aufgabe ohne Client offen) |
| 5 | 3 | Aufgabe läuft zu Ende | Nach 2 am PC ansehen | Ergebnis liegt vor, höchstens 10 Minuten | wie oben | NOT STARTED |
| 6 | 4 | Neu verbinden | WLAN am Mac an | Aktueller Stand sichtbar | teilweise | PARTIAL (31.12.: nach der Trennung ging alles normal weiter; Stand nicht eigens nachgesehen) |
| 7 | 6 | Keine Doppelten | Während 2 bis 4 auf doppelte Einträge achten; dieselbe Frage nach Abbruch | Alles genau einmal | `test_rueckfragen_dauerhaft` | PARTIAL (31.12.: bei der WLAN-Trennung nichts doppelt) |
| 8 | 5 | PC-Neustart | Offene Rückfrage, PC-Core neu starten | Nichts wird ausgeführt, Stand stimmig | `test_rueckfragen_dauerhaft` | bestanden 31.12. (PC-Neustart: Rückfrage beim Herunterfahren abgebrochen, laut PC-Audit nichts ausgeführt, Core und HUD von selbst da, kein Termin; ein spätes "Ja" nach dem Neustart nicht geprüft) |
| 9 | 8 | Umzug und Abgleich | Probelauf, Meldung lesen; Konflikt mit `jarvis abgleich --fassungen` ansehen; echt erst nach eigenem Ja | Zahlen stimmen, beide Fassungen erhalten, Quelle unverändert | `test_umzug`, `test_abgleich`, `test_abgleich_konflikte` | NOT STARTED |

Verteilung: Tag 2 Reihe 1 bis 3, Tag 3 Reihe 4 bis 8, Tag 4 Reihe 9. Was nicht am Gerät lief, bleibt
in 1.0 offen ausgewiesen.
