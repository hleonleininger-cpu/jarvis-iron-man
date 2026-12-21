# Stimme und Antwortzeit: Messung und Vergleich (21.12.2026)

## Gemessen am PC (Ryzen 5 3600, Radeon RX 570)

| Schritt | Zeit |
|---|---|
| Sprachende erkennen (Einstellung `end_silence_seconds`) | 0,8 s |
| Spracherkennung `whisper base`, 14 bis 15 s Ton | 1,5 s |
| Stimme Piper berechnen, je Satz | 0,1 bis 0,3 s (erster Satz kalt einmal 1,4 s) |
| Fester Befehl (Wetter) bis Antworttext | 3,6 bis 6,2 s |
| Tagesüberblick | 6,8 s |
| Allgemeinwissen ohne Werkzeuge | 8 bis 9 s |
| Frage, die das Modell mit Werkzeug löst | 31 bis 38 s |

**Die Stimme ist nicht die Bremse.** Die Wartezeit entsteht im Sprachmodell: rund 130
Prompt-Tokens je Sekunde auf der Grafikkarte. Satzweises Sprechen während der Antwort gab
es schon.

Heute geändert:
- "Wetter übermorgen" ist jetzt ein fester Befehl: 37,9 auf 3,6 s. Das Modell hatte dabei
  auch den falschen Wochentag genannt.
- Kommt nach 3 s noch keine Antwort, sagt der Sprachclient "Einen Moment." (Test, noch nicht
  am Mikrofon gehört).

Nebenbefund: `whisper base` verhört sich bei Deutsch ("bewölkt" wurde zweimal zu "bewirkt",
Daten wurden verdreht). Gemessen mit Computerstimme, nicht mit Masters Stimme.

## Vergleich der Stimmen

Annahme Nutzung: 20 bis 50 gesprochene Antworten am Tag zu je 150 Zeichen, also etwa
90.000 bis 225.000 Zeichen im Monat. Die Spalte "Natürlichkeit" ist eine Einschätzung nach
Modellart, **ich habe nichts davon angehört**.

| Lösung | Monatliche Kosten | Natürlichkeit | Geschwindigkeit | Lokal/Cloud | Datenschutz |
|---|---:|---|---|---|---|
| Piper `kerstin-low` (jetzt) | 0 € | niedrig | 0,1 bis 0,2 s | lokal | alles bleibt hier |
| Piper `thorsten-medium` (schon geladen) | 0 € | etwas besser | 0,1 bis 0,3 s | lokal | alles bleibt hier |
| Piper `thorsten-high` (110 MB Download) | 0 € | noch etwas besser | nicht gemessen | lokal | alles bleibt hier |
| Chatterbox Multilingual (MIT, kann Deutsch) | 0 € | deutlich besser erwartet | auf der RX 570 (kein CUDA) vermutlich zu langsam, nicht getestet | lokal | alles bleibt hier |
| Google Chirp 3 HD | 0 € bis 1 Mio. Zeichen, danach 30 $ je 1 Mio. | sehr hoch erwartet | nicht gemessen | Cloud | Antworttext geht an Google |
| Azure Neural | 0 € bis 0,5 Mio. Zeichen (F0), danach 15 $ je 1 Mio. | hoch erwartet | nicht gemessen | Cloud | Antworttext geht an Microsoft |
| ElevenLabs | Free 10.000 Credits (zu wenig), Starter 6 $ für 30.000, Creator 22 $ für 121.000 | sehr hoch erwartet | nicht gemessen | Cloud | Antworttext geht an ElevenLabs |

Preise am 21.12.2026 auf den Anbieterseiten gelesen
([Google](https://cloud.google.com/text-to-speech/pricing),
[Azure](https://azure.microsoft.com/en-us/pricing/details/speech/),
[ElevenLabs](https://elevenlabs.io/pricing),
[Chatterbox](https://github.com/resemble-ai/chatterbox)). OpenAI: auf der
[Preisseite](https://developers.openai.com/api/docs/pricing) stand kein Preis für reine
Sprachausgabe, deshalb nicht bewertet. Kokoro und XTTS nicht geprüft beziehungsweise nicht
getestet.

Deutsche Namen und Zahlen: bei Piper nicht per Ohr geprüft, das macht Master mit den zwei
Hörproben (gleiche drei Sätze mit Name, Datum, Geldbetrag).

## Empfehlung

1. **Jetzt:** Hörproben vergleichen. Gefällt `thorsten`, ist es eine Zeile in `jarvis.toml`
   (`tts_voice_de = "de_DE-thorsten-medium"`).
2. **Danach:** `thorsten-high` herunterladen und messen.
3. **Nur wenn das nicht reicht:** Google Chirp 3 HD. Bei der angenommenen Nutzung 0 €, aber
   Google verlangt ein Abrechnungskonto mit Zahlungsdaten und bucht über dem Freibetrag
   automatisch ab. Der Antworttext (auch Termine und Mails) verlässt den Rechner, und die
   Projektregel "keine Cloud-Modelle" müsste Master ausdrücklich ändern. ElevenLabs passt
   nicht ins Budget von 10 €.

## Nächste Schritte gegen die Wartezeit

- Weitere häufige Fragen als feste Befehle (heutige Termine, nächster Punkt in der App).
- Systemprompt und Werkzeugtexte kürzen.
- `whisper small` testen (bessere Erkennung, Download, etwas langsamer).

**Entscheidung 21.12.:** Master wählt `thorsten`. Am PC in `jarvis.toml` eingetragen; der Mac braucht dieselbe Zeile in seiner `jarvis.toml`.
