# HUD am PC öffnen, wenn JARVIS am Mac startet

## Zweck
Master will das Gehirn auch am PC-Bildschirm haben, ohne dort etwas anzuklicken.

## Verhalten (am 22.12. mit Ja freigegeben)
- Beim Start am Mac prüft der Starter, ob der PC-Core im Tailnet antwortet.
- Antwortet er, erscheint ein Fenster "Auch auf dem PC öffnen?" (Ja/Nein). Nach 20 s ohne Klick gilt Nein.
- Ja: Der PC öffnet nur das HUD im Vollbild. Sprache bleibt am Mac.
- PC nicht erreichbar: Mac startet wie bisher, ohne Frage.

## Sicherheit
Der Mac darf am PC nur "HUD öffnen" auslösen, mit Token (Schlüsselbund, kein Token in Dateien
oder Logs), nur im Tailnet. Kein anderes Programm, keine Parameter.

## Nicht-Ziele
PC aufwecken, Core am PC starten, Sprache am PC, gesprochene Rückfrage.

## Ansätze
- A (gewählt): schmaler Endpunkt am PC-Core, der das HUD öffnet. Klein, nichts anderes auslösbar.
- B: vorhandenen Weg `pcnode`/`ask` nutzen: Modell entscheidet, langsam und unsicher.
- C: SSH vom Mac auf den PC: neuer, viel weiter reichender Zugang.
