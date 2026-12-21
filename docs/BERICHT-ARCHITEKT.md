# Bericht für den Architekten (21.12.2026)

## Zwischenbericht zum Architekturauftrag (21.12., abends)

1. **Umgesetzt:** Sprachweg vermessen; "Wetter übermorgen" ohne Modell; "Einen Moment." nach
   3 s; Stimmenvergleich mit aktuellen Preisen (`docs/SPRACHE-VERGLEICH.md`); zwei Hörproben.
2. **Live geprüft:** Wetter jetzt (6,2 s) und übermorgen (3,6 s).
3. **PARTIAL:** "Einen Moment." (nur Test), Kalender, Mail, Disziplin-App, Sprache am Mikrofon.
4. **Verglichen:** Piper (kerstin, thorsten), Chatterbox, Google Chirp 3 HD, Azure Neural,
   ElevenLabs.
5. **Kosten:** beste kostenlose Wahl ist lokal `thorsten` (0 €). Beste bezahlbare: Google Chirp
   3 HD, 0 € im Freibetrag, aber Cloud und Zahlungsdaten nötig.
6. **Sprechbeginn:** fester Befehl etwa 6 bis 9 s ab Sprachende (gerechnet aus den
   Einzelzeiten, nicht am Mikrofon gemessen); Fragen mit Modell und Werkzeug 33 bis 40 s,
   davor künftig "Einen Moment.".
7. **Blockiert:** Mail- und App-Zugang fehlen, Kalender-Livetest braucht Masters Ja,
   Mikrofontest braucht Master, Git laut Auftrag nur mit Ja.
8. **Master selbst:** Stimme wählen, Zugänge eintragen, Ja oder Nein zum Test-Termin.
9. **Nächster Schritt:** Kalender live, danach YouTube-Wiedergabe.

## Masters Ziel bis 31.12.2026

JARVIS als alltäglicher Assistent. Nächstes Jahr kommen die großen Zusatzfunktionen.
Er soll per Sprache:

1. Wetter jetzt, morgen, übermorgen sagen.
2. Webseiten bauen, auch: 5 Restaurants ohne richtige Webseite suchen und für eines bauen.
3. Eine Seite aus Masters Liste (z. B. Euro Wellness) stark verbessern, Ziel: unter den
   besten im Schwimmbadbau.
4. Natürlich klingen, fast wie ein Mensch.
5. YouTube öffnen und ein Video abspielen.
6. Sagen, wie die Börse gerade steht, und beim Investieren helfen.
7. Helfen, ein kleines Geschäft aufzubauen (Wunsch: 500 € in einem Monat).
8. Neue E-Mails vorlesen und auf Zuruf beantworten.
9. Disziplin-App: Wasser eintragen, sagen was als Nächstes ansteht.

## Stand heute

| Wunsch | Stand | Bis 31.12. |
|---|---|---|
| Wetter | geht (live 19.12.; "übermorgen" nicht einzeln geprüft) | ja |
| Webseite bauen | geht (Testlauf und Schulseite gebaut, Vorschau) | ja |
| Restaurants ohne Webseite finden, eine bauen | Bausteine da, Ablauf nie am Stück geprüft | ja, Treffer prüft Master |
| Euro Wellness verbessern | "Mach Euro-Wellness besser" geht (live 18.12.) | verbessern ja, "Top 3" nicht zusagbar |
| Natürliche Stimme | synthetisch (Piper, `de_DE-kerstin-low`), Antworten 9 bis 35 s | nur etwas besser, nicht menschlich |
| YouTube | öffnet YouTube; ein bestimmtes Video abspielen ist nicht gebaut | ja |
| Börsenzahlen | kein Werkzeug | Zahlen lesen möglich (Quelle klären), keine Anlageempfehlung |
| Geschäft 500 € im Monat | Ideen- und Interessentenliste, Webseitenbau | Werkzeuge ja, Geld nicht zusagbar |
| E-Mail | am PC nicht eingerichtet; am Mac Senden mit Rückfrage bestätigt | ja, wenn Master den Zugang einträgt; Vorlesen bei neuer Mail ist zu bauen |
| Disziplin-App | Lesen eingetragen, Zugang fehlt; Wasser-Werkzeug gebaut, nicht eingeschaltet | ja, wenn Master den Zugang einträgt |

Weitere offene Punkte: Kalender nie gegen echtes iCloud geprüft, Stimme und HUD zusammen nie
beobachtet, Spiegel mit wachem Mac nicht gesehen, kleines Modell (`qwen3.5:4b`) macht Fehler.

## Vorschlag: Reihenfolge (10 Tage)

1. 22. bis 23.12.: Disziplin-App (lesen, Wasser), E-Mail am PC, Kalender live.
2. 24. bis 26.12.: Sprache am Mikrofon prüfen, schneller antworten, Stimme `thorsten` vergleichen.
3. 27. bis 28.12.: YouTube abspielen, Börsenzahlen (nur lesen).
4. 29. bis 30.12.: Restaurant-Ablauf und Euro Wellness einmal komplett durchspielen.
5. 31.12.: Abnahme: jeder Wunsch einmal per Stimme, Ergebnis ehrlich notiert.

## Das muss Master selbst tun

- App-Zugang eintragen (`uv run jarvis secrets set disziplin`).
- Mail-Zugang eintragen (`uv run jarvis secrets set mail`, iCloud) und Block einschalten.
- Ja für einen Test-Termin im echten Kalender.
- Mikrofon-Tests (PC und Mac sind erst ab 15 Uhr an).

## Grenzen (bitte nicht wegplanen)

- Kostenlos und lokal, keine Cloud-Modelle. Grafikkarte RX 570 begrenzt Tempo und Modellgröße.
- Senden, Eintragen, Veröffentlichen immer mit Rückfrage.
- Keine Anlageempfehlung. Geschäfte und Verträge: bei Minderjährigen nur mit den Eltern.
- Keine M14-Agenten, keine Telefonanrufe in diesem Jahr.

## Frage an den Architekten

Was fliegt raus, falls die Zeit nicht reicht? Vorschlag: zuerst Börsenzahlen, dann
der Restaurant-Ablauf.
