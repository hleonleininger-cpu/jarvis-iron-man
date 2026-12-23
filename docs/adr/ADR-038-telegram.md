# ADR-038: Telegram als eng begrenzter Text-Kanal

Status: angenommen (23.12.2026). Standard: aus.

## Kontext
Master will JARVIS per Telegram schreiben (M17.9, von ihm freigegeben). Ein solcher Kanal kommt
aus dem Internet, und alles darüber liegt auch auf den Servern von Telegram.

## Entscheidung
- Dünner Client `jarvis_telegram` (`jarvis telegram run`): fragt selbst bei Telegram nach, öffnet
  keinen Port, spricht mit dem Core über `/v1/chat` mit `telegram: true`.
- Nur der private Chat mit der eingetragenen `chat_id` wird beantwortet. Weitergeleitete Texte
  werden nicht ausgeführt, ältere als 5 Minuten verworfen.
- Kanal "telegram" im Core: nur die unter `[telegram] server` genannten Werkzeug-Server, dort nur
  Lesen und lokales Schreiben. Nie Mail, Bildschirm, Maus oder Tastatur, nie etwas mit
  Bestätigung, keine Nachtschicht. Als privat markierte Ergebnisse werden zurückgehalten.
- Eigenes Gespräch "telegram": der gemeinsame Verlauf geht nie dorthin.
- Das Bot-Token liegt nur im Schlüsselbund; Fehlermeldungen mit der Adresse werden nie ausgegeben.

## Folgen
- Sprachnachrichten (höchstens 60 s, 2 MB) werden auf dem Rechner erkannt, der den Bot ausführt,
  mit demselben lokalen Whisper wie der Sprachclient; nichts wird gespeichert. Die Antwort beginnt
  mit "Verstanden: ...", damit Hörfehler auffallen. Für sie gelten dieselben Grenzen wie für Text.
  Eine Stimmprüfung (Voice ID) gibt es hier nicht: die Absicherung ist die chat_id.
- Mit NVIDIA als Hauptmodell gehen Telegram-Texte wie andere Gespräche auch dorthin.
- Nur mit Attrappen getestet, noch nie mit echtem Telegram.
