# ADR-029: JARVIS darf am Mac alles, was Master erlaubt

**Status:** angenommen (Master, 13.12.2026). Erweitert ADR-025 (Stimmbestätigung) und M4.

## Kontext
Master will, dass JARVIS jeden Auftrag ausführen kann. Was es kein festes Werkzeug gibt, soll
JARVIS vorschlagen und nach Masters Ja selbst tun. Ausdrücklich auch frei geschriebene Befehle
(Masters Wahl "Auch beliebige Befehle", 13.12.2026). Kaufen und Bezahlen macht Master selbst.

## Entscheidung
- Feste Werkzeuge gehen vor: was ein eigenes Werkzeug hat, läuft darüber (geprüft, getestet).
- Für alles andere gibt es genau ein Werkzeug für frei geschriebene Befehle am Mac (Shell oder
  AppleScript). Klasse `IRREVERSIBLE`: jedes Mal Rückfrage mit dem **vollständigen Befehl** und
  einer Erklärung in einfachen Worten, was er tut. Per Stimme nur mit "Ja, ausführen" und nur mit
  Sprecherprüfung, sonst am Bildschirm.
- Nie, auch nicht nach einem Ja: Kaufen, Bezahlen, Bestellen abschließen; Passwörter, Schlüssel
  oder Tokens lesen, eingeben oder ausgeben; `sudo`; Sicherheits- und Datenschutzeinstellungen,
  Firewall, Gatekeeper, SIP; Löschen ohne Papierkorb (`rm -rf` u. ä.); Formatieren. Das prüft
  ein Sperrfilter im Server, nicht das Modell.
- Nachtschicht, Routinen und Heartbeat dürfen das Werkzeug nie auslösen.
- Audit: Werkzeugname, Klasse, Ergebnis, nie der Befehl oder seine Ausgabe.

## Folgen
- Ein falsch verstandener Satz kann trotz Rückfrage Schaden anrichten, wenn Master die Vorschau
  nicht liest. Deshalb steht die Erklärung zuerst und der Befehl vollständig darunter.
- Der Sperrfilter ist keine Sandbox: ein erlaubter Befehl kann ein Skript starten, das mehr tut.

## Nachtrag 14.12.2026 (Mac-Probe)
Der Sperrfilter (`mcp_servers/pc/freecmd.py`) fängt zusätzlich Skripte mit Code in der Zeile
(`python -c`, `perl -e`, `shutil`, `rmtree`), Papierkorb leeren, `mv ... /dev/` und Platzhalter in
Programmpfaden (`/bin/r?`). Bekannte Grenze bleibt: wer ein Skript aus einer Datei startet oder
einen Befehl aus Teilen zusammensetzt, umgeht ihn. Gegen Schaden schützt vor allem die Rückfrage
mit dem vollständigen Befehl, nicht der Filter.

## Nachtrag 23.12.2026 (Windows, M17.18)
Dasselbe Muster gilt für PowerShell am PC (`run_windows_command`, Klasse IRREVERSIBLE, Rückfrage
nur am Bildschirm, nie per Stimme, nie über Telegram oder aus der Ferne, Ausgabe bleibt lokal).
Gesperrt sind auch Aufrufzeichen, Methodenaufrufe und Typzugriffe, jedes Schreiben, Löschen,
Herunterladen und Starten anderer Programme. Die eigentliche Grenze ist eine feste Liste
lesender Befehle: an jeder Befehlsstelle muss einer davon stehen (anders als am Mac). Auch dieser
Filter ist keine Sandbox. Ausgaben
können Text aus fremden Dateien enthalten; er ist nie ein Befehl.

## Nachtrag 24.12.2026 (Umgehungen geschlossen)
Eine Durchsicht fand Befehle, die trotz Filter durchgekommen wären (nach Masters Ja). Jetzt gesperrt:
- Mac: Weiterreichen an eine zweite Shell (`| /bin/sh`, `bash -c`), Befehlsnamen aus Variablen,
  Leeren und Überschreiben (`truncate`, `>|`, `tee`, `cp /dev/null`, `git clean`), Löschen, Senden
  und Tippen über AppleScript, Hochladen (`curl -T`, `scp`, `nc`), Mails, Nachrichten,
  Browserdaten, Zwischenablage und `~/.jarvis`. Die Shell läuft mit `noclobber`: `>` überschreibt
  keine vorhandene Datei. `mv` und `cp` können das weiterhin.
- Windows: `% Delete` (ruft die Methode ohne Klammern auf), Zuweisungen an `$_`, Wagenrücklauf als
  Trenner, Netzpfade (`\\rechner\x` schickt die Windows-Anmeldung mit).
- Beide: unsichtbare Zeichen und Steuerzeichen, damit die Vorschau zeigt, was läuft.
Beleg: core/tests/test_freecmd_umgehungen.py. Bekannte Grenze bleibt ein Skript aus einer Datei.
