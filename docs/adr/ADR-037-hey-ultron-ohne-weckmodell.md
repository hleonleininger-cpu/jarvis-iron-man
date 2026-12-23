# ADR-037: "Hey Ultron" über die Spracherkennung, ohne eigenes Weckwort-Modell

Status: angenommen (23.12.2026). Abschaltbar, Standard aus.

## Kontext
Master will zusätzlich zu "Hey Jarvis" mit "Hey Ultron" wecken. openWakeWord hat dafür kein
Modell. Das kleine sherpa-onnx-Schlüsselwortmodell (GigaSpeech 3.3M, mit Masters Ja geladen) hat
"Ultron" in keiner Schreibweise von den deutschen Teststimmen erkannt und wird nicht verwendet.

## Entscheidung
`[voice] wake_ultron = true`: In Bereitschaft geht jeder kurze Sprachfetzen (mindestens 0,3 s
erkannte Sprache) lokal durch Whisper, mit "Hey Ultron" als Vorwissen. Nur was mit "Hey Ultron"
beginnt, wird weitergegeben; alles andere wird sofort verworfen. Die Stimmprüfung gilt wie sonst.

## Folgen
- Es wird in Bereitschaft mehr erkannt als vorher (bisher hörte nur das Weckwort-Modell mit).
  Nichts davon wird gespeichert, protokolliert oder verschickt.
- Mehr Rechenlast bei Gesprächen im Raum.
- Gemessen nur mit künstlichen Stimmen: im echten Ablauf 8 von 8 Testsätzen, keine Fehlweckung
  bei anderen Sätzen. Mit Masters Stimme ungeprüft.
