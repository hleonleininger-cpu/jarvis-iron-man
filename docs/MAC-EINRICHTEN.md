# JARVIS auf dem Mac einrichten und testen (M2.14)

Für die lokale Claude-Code-Sitzung auf dem MacBook Air (M1, 8 GB). Master soll so wenig wie möglich tun.

## 1. Einrichten
Im Repo-Ordner, Branch `claude/gallant-carson-tp966a` (nicht wechseln):

```bash
git pull
scripts/mac-einrichten.sh
```

Das Skript installiert die Sprachpakete, lädt die Sprachmodelle, schaltet `[voice] enabled` in
`jarvis.toml` ein, holt `qwen3.5:4b`, löst die Mikrofon-Freigabe aus, legt `JARVIS.command` auf den
Schreibtisch und startet `jarvis voice doctor`. Master muss nur auf "OK" für das Mikrofon klicken und
danach in den Systemeinstellungen (Datenschutz & Sicherheit) bei "Eingabeüberwachung" und
"Bedienungshilfen" das Terminal einschalten.

Die Zeile "Spracherkennung (eigene Stimme)" im `doctor` darf rot sein (Testfehler des kleinen Modells).

## 2. Testen (nacheinander, Ergebnis je Punkt notieren)
1. `scripts/jarvis-start.command` starten: Ollama, Core, HUD laufen, das HUD zeigt "Core verbunden".
2. Kalender: `Was steht heute an?` darf nicht hängen (Zeitgrenze 25 s je Anfrage). Hängt es doch, den
   Auszug aus `~/.jarvis/logs/core.log` notieren.
3. Wake Word: "Hey Jarvis" sagen. Die Kugel soll auf "HÖRT ZU" wechseln. Passiert nichts: Strg+Alt+J
   drücken und sprechen, dann `wake_threshold` testweise auf 0.3 setzen.
4. Antwortzeit: `cd core && uv run jarvis voice bench` und die Zeiten notieren.
5. Arbeitsspeicher während des Gesprächs (Aktivitätsanzeige): wie viel ist frei?

## 3. Bericht
Ergebnis in `docs/MAC-TESTBERICHT.md` schreiben (je Punkt ok oder Fehler mit der Meldung, keine
Nachrichteninhalte, keine Zugangsdaten), dann committen und auf denselben Branch pushen. Fehler im
Code nicht selbst beheben, sondern genau beschreiben: der Branch-Partner behebt sie.
