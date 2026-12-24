# ADR-039: Discord als zweiter Boten-Kanal

Status: angenommen (24.12.2026). Standard: aus.

## Kontext
Master will die Kanäle, die Ultron hat (M17.15). Discord braucht einen Bot, den er selbst anlegt.
Wie bei Telegram kommt der Kanal aus dem Internet, und alles darüber liegt bei Discord.

## Entscheidung
- Kein zweiter Client: `jarvis_telegram/discord.py` übersetzt Direktnachrichten in die Form, die der
  Telegram-Client kennt. Damit gelten alle Grenzen aus ADR-038 unverändert, auch für Sprachnachrichten.
- Nachgefragt wird alle 3 Sekunden über die normale Schnittstelle. Die Dauerverbindung (Gateway)
  brauchte ein weiteres Paket und brächte für einen einzelnen Chat nichts.
- Nur der private Chat mit `[discord] user_id`. Was vor dem Start dort stand, wird nicht ausgeführt.
- Kanal "discord" im Core mit eigener Server-Liste (`[discord] server`) und eigenem Gespräch.
- Sprachnachrichten werden nur von `cdn.discordapp.com` geladen, und zwar ohne das Bot-Token.

## Folgen
- Nur mit Attrappen getestet, noch nie mit echtem Discord. Offen ist, ob Discord von einem neuen Bot
  verlangt, sich einmal über die Dauerverbindung zu melden, bevor er schreiben darf.
- Der Bot muss mit Master auf einem gemeinsamen Server sein, sonst lehnt Discord den Chat ab.
