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

## Nachtrag 31.12.2026: auch das Team hört auf seinen Namen
Masters Wunsch: "Hey Athena", "Hey Astra", "Hey Neon" und "Hey Qwen" wecken wie "Hey Ultron", über
denselben Weg und denselben Schalter `wake_ultron`. Kein neues Modell, keine neuen Rechte.
- Die Anfrage geht mit Anrede an den Core ("Athena, was steht heute an?"); welche Werkzeuge die Rolle
  hat, entscheidet weiter nur der Core. Nach dem Namen allein hört er zu, und genau die nächste
  Äußerung geht an diesen Agenten.
- Es zählt nur der Satzanfang mit "Hey" davor: "Neon" und "Qwen" ("Queen") fallen auch sonst.
- "Stopp" und andere Befehle gelten für alle. Die Klatsch-Geste und das Wecken nach "Gute Nacht"
  bleiben bei "Hey Jarvis" und "Hey Ultron".
- Gemessen am Mac mit drei künstlichen Stimmen: 40 von 48 Rufen des Teams beim ersten Mal erkannt, am
  schwächsten "Hey Neon" ohne Satz dahinter; 48 von 48 anderen Sätzen weckten niemanden ("Ich habe heute
  die Queen gesehen", "Hey, das Neonlicht ist kaputt"). Mit Masters Stimme ungeprüft.
