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

## PC-Zugriff vom Mac (M2.14)

Der Mac schickt Aufträge an den Core des Windows-PCs. Der PC behält seine Regeln: Was er
bestätigen lässt, wartet am PC auf Master, vom Mac aus gibt es keine Rückfrage-Abkürzung.

Am PC (einmal):

1. Tailscale auf PC und Mac anmelden (gleiches Konto).
2. In der `core/jarvis.toml` des PCs `host = "<Tailnet-IP des PCs>"` setzen (Adresse mit
   `tailscale ip -4`). Der Core nimmt nur localhost, private und Tailnet-Adressen an.
3. Token anlegen: `uv run jarvis secrets generate api_token`, den Core neu starten.
4. Windows-Firewall: Port 8765 nur für das Tailscale-Netz freigeben (Windows fragt beim Start).

Am Mac (einmal): `uv run jarvis secrets set pc_knoten` (Adresse `http://<Tailnet-IP>:8765`
und derselbe Token), dann in `jarvis.toml` den Block `[mcp_servers.pcnode]` aus
`jarvis.example.toml` einschalten und JARVIS neu starten. Prüfen: "Ist der PC erreichbar?"

Sprechbeispiele: "Öffne auf dem PC Disziplin", "Stell am PC die Lautstärke auf 30". Stopp: der
Not-Aus am Mac stoppt nur den Mac; "Not-Aus am PC" ruft `pc_notaus`.

Apps öffnen: Disziplin und Schach-Coach stehen in `jarvis.example.toml` als `--app` des PC-Blocks
(sie öffnen im Standardbrowser des PCs). Weitere Apps: eine Zeile `"--app", "NAME=ZIEL"`.
