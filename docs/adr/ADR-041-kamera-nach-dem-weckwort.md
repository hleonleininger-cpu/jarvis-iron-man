# ADR-041: Kamera nach „Hey Jarvis“, im Gespräch ohne Rückfrage

Status: gebaut, Vorgabe aus. Eingeschaltet wird erst, wenn Master es am Mac selbst bestätigt.
Ändert für genau einen Fall die Regel aus M17.10 („jedes Foto fragt vorher“).

## Kontext
Eine dauernd laufende Kamera (M11.1 Anwesenheit, M11.3 Gesicht) will Master nicht, am 24.12.2026
über die Zentrale: „Er soll ja wissen, wenn ich ‚Hey Jarvis‘ sage, dann bin ich da und dann stellt
er die Kamera ein.“ Auf die Frage, ob er danach Fotos ohne Rückfrage machen darf: „Ohne
Rückfrage“.

## Entscheidung
- Das Weckwort ist das Zeichen, dass Master da ist. M11.1 und M11.3 werden so nicht gebaut.
- Schalter `im_gespraech_frei = ["look_at_camera"]` unter `[mcp_servers.camera]`, Vorgabe leer.
  Ein anderes Werkzeug nimmt die Konfiguration nicht an.
- Ohne Rückfrage nur, wenn alles zusammenkommt: Sprachgespräch, am selben Rechner, und Master
  sagt den Kamerasatz selbst („Mach ein Foto“, „Was halte ich in der Hand?“).
- Weiter mit Rückfrage: getippt oder im HUD, ein Sprachclient auf einem anderen Gerät, und jedes
  Foto, auf das das Modell von sich aus kommt (eine Webseite oder Mail könnte es dazu bringen).
- Scannen fragt weiter: es legt eine Datei an. Telegram und Discord bleiben ganz gesperrt.
- Die Kamera läuft nur für das eine Foto, nicht das ganze Gespräch über. Der Handstopp öffnet sie
  nicht mehr, wenn JARVIS von sich aus spricht (Erinnerung, Wecker).
- Das HUD zeigt „Kamera an“, solange ein Foto oder Scan bearbeitet wird oder der Handstopp läuft.
- Im Audit steht `ALLOW_CONVERSATION` statt `CONFIRMED`, dazu An und Aus des Handstopps, nie Bild,
  Frage oder Antwort.

## Folgen
- Ohne Stimmprüfung kann jeder in Hörweite „Hey Jarvis, mach ein Foto“ sagen. Das Foto wird wie
  bisher kurz gezeigt, nirgends gespeichert und nur vom lokalen Bildmodell gelesen.
- Woran der Core das Gespräch erkennt, ist die Angabe des Sprachclients. Ein Programm auf demselben
  Rechner mit Zugang zum Core könnte sie nachmachen; für die Bestätigung per Stimme gilt dasselbe.
- Eine Erinnerung oder ein Wecker lässt sich nicht mehr mit der Hand stoppen, nur mit der Taste.
