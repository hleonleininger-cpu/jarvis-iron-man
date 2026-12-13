# Testbericht: JARVIS auf dem Mac (M2.14)

Datum: 12.12.2026. Gerät: MacBook Air M1, 8 GB. Stand: c1b2e4b. Ollama-App 0.40.22 (CLI 0.40.18),
Modell qwen3.5:4b. Ausgeführt von der lokalen Claude-Code-Sitzung nach docs/MAC-EINRICHTEN.md.
Am Code wurde nichts geändert.

## Kurzfassung
Einrichtung und Tests 1 bis 3 laufen. Offen: englische Stimme (Fehler A), Antwortzeit über dem Ziel
(8,9 s statt höchstens 6 s), Arbeitsspeicher knapp, Tastenkürzel ungetestet.

## 1. Einrichtung (`scripts/mac-einrichten.sh`)
| Schritt | Ergebnis |
|---|---|
| 1 Sprachpakete | ok |
| 2 Sprachmodelle | **Fehler A** bei `piper_en`, alle anderen ok |
| 3 `[voice] enabled = true` | ok |
| 4 Modell | ok |
| 5 Mikrofon, `JARVIS.command` auf dem Schreibtisch | ok |
| 6 `jarvis voice doctor` | ok, alle Zeilen OK (auch "Spracherkennung (eigene Stimme)") |

Das Skript endet wegen Fehler A mit Status 1.

## 2. Tests
1. **Start über `JARVIS.command`:** ok. Core, HUD und Sprache starten, das HUD zeigt "Core verbunden"
   und "Mikrofon: an". Ollama lief schon (App).
2. **"Was steht heute an?":** ok, kein Hänger. 6,6 s und 4,5 s (über `/v1/chat`). Termine werden
   beantwortet. "Aufgaben: keine Daten" ist erwartet (kein Notizen-Server in `jarvis.toml`).
3. **Wake Word "Hey Jarvis":** ok (von Master bestätigt: hört zu und antwortet). `wake_threshold`
   unverändert. Strg+Alt+J nicht getestet, siehe Punkt C.
4. **Antwortzeit (`jarvis voice bench`):**

   | Messung | Wert |
   |---|---|
   | tts_erstes_stueck | 63,5 ms |
   | stt_je_aufnahme (2,64 s Ton) | 706 ms (0,27 x Echtzeit) |
   | vad_je_frame | 0,2 ms |
   | wake_je_frame | 0,8 ms |
   | satzende_pruefung | 61 ms |
   | core_erster_text | 7847 ms |
   | Satzende bis erster Ton (geschätzt) | **8,9 s, Ziel höchstens 6 s: nicht erreicht** |

   Fast die ganze Zeit ist `core_erster_text`. Gemessen, während die Sprachsteuerung mitlief.
5. **Arbeitsspeicher:** knapp. Mit geladenem Modell, Core, HUD und Sprache 14 % frei, Swap 2,2 GB.
   Nach dem Bench 22 % frei, Swap 3,3 von 4 GB. Daneben lief die Claude-App (rund 1,3 GB).

## Gefundene Probleme (nicht behoben)

**A. Download `piper_en` schlägt immer fehl** (dreimal versucht).
`en_GB-northern_english_male-medium.onnx` hat bei Hugging Face jetzt 63221984 Byte, in
`core/src/jarvis_voice/models.toml` stehen 63201294. Auch die Prüfsumme weicht ab: gemeldet wird
`41199d55776c142c151e018cf77bea80ca5f01b7b834f81cd781df5b751bf2fb`, eingetragen ist
`57a219ae8e638873db7d18893304be5069c42868f392bb95c3ff17f0690d0689`. Vor dem Übernehmen prüfen,
warum sich die Datei geändert hat (ggf. auf eine feste Revision in der URL gehen).
Nebenbei: Die Meldung nennt nur "(OSError)", der Grund "Datei ist größer als in models.toml
angegeben" geht verloren (`models.download`).

**B. Kontextfenster 4096 statt 8192.** `jarvis-start.command` setzt `OLLAMA_CONTEXT_LENGTH=8192` nur,
wenn er Ollama selbst startet. Läuft die Ollama-App schon (Normalfall auf diesem Mac), bleibt es bei
4096 (`ollama ps`). In `jarvis.toml` steht kein `context_tokens`, der Kommentar im Starter
("wie jarvis.toml") passt also nicht.

**C. Tastenkürzel:** Im Sprachprotokoll steht "This process is not trusted! Input event monitoring
will not be possible until it is added to accessibility clients." Die Freigaben "Eingabeüberwachung"
und "Bedienungshilfen" für das Terminal sind noch nicht gesetzt.

**D. Kleinigkeit:** Die Antwort auf "Was steht heute an?" endet mit doppeltem Punkt
("... zu 90 % belegt..").
