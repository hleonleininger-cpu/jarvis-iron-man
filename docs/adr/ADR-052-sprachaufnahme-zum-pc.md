# ADR-052: Sprachaufnahme nach dem Weckwort zum PC (ADR-047 Abschnitt 6, S4e)

**Status:** gebaut, **ausgeschaltet**. Freigegeben: ADR-047, Freigaben vom 27.12.2026, Frage 8. Nur
automatisch geprüft (Attrappen für Mikrofon und Erkennung), an keinem Gerät.

## Entscheidung
- `POST /v1/erkennen`: roher Rumpf (16 kHz, 16 Bit, Mono), höchstens 120 s, nur mit Geräte-Token und
  Recht `ton`; Antwort `{text, sprache}`. Ohne `[geraete] aktiv` gibt es den Weg nicht (403).
  Nur Arbeitsspeicher; im Audit nur `erkennen` und der Gerätename.
- Erkannt wird am PC mit der vorhandenen lokalen Erkennung (`jarvis_voice`, faster-whisper), an
  `create_app` übergeben. Keine neue Abhängigkeit.
- Am Mac `[voice] erkennung_am_pc` (braucht `geraet_token`; nicht mit `pre_roll_seconds`).
- **Eng ausgelegt:** Zum PC geht nur die erste Äußerung direkt nach "Hey Jarvis", und erst nach der
  Sprecherprüfung am Mac (wenn eingeschaltet). Folgefragen ohne Weckwort, Ja/Nein, Diktat,
  Tastenkürzel, Klatschen und "Hey Ultron" erkennt weiter der Mac.
- Antwortet der PC in 8 s nicht oder lehnt ab, erkennt der Mac selbst.

## Grenzen
- Der Mac braucht weiter sein eigenes Erkennungsmodell.
- Ein "Not-Aus" direkt nach dem Weckwort kann bei hängendem PC bis zu 8 s länger dauern, bevor der
  Mac ihn selbst erkennt. Tastenkürzel und Unterbrechen sind davon nicht betroffen.
- Wird das Weckwort falsch erkannt, geht ein Stück Gespräch an den PC (so freigegeben).
- Die Antwortsprache richtet sich weiter nach `voice.language` des PC (A11).
