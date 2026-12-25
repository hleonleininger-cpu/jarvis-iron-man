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

## Handy (Rückfragen und Fragen auf dem iPhone)

1. Tailscale auf Mac und iPhone mit demselben Konto anmelden.
2. In `core/jarvis.toml` oben: `phone_host = "<Adresse aus der Tailscale-App des Macs>"`.
3. Einmal im Terminal (das Token erscheint nur hier, nirgends sonst einfügen):

```bash
cd ~/jarvis-iron-man/core && ~/.local/bin/uv run --no-sync jarvis secrets generate api_token
```

4. JARVIS neu starten. Auf dem iPhone in Safari `http://<Adresse>:8765` öffnen, Token eingeben,
   Teilen, "Zum Home-Bildschirm". Die App offen lassen, dann kommen Rückfragen dort an.

Fehlt das Token oder ist Tailscale getrennt, läuft JARVIS normal weiter, nur ohne Handy-Zugang.

## PC-Zugriff vom Mac (M2.14)

Der Mac schickt Aufträge an den Core des Windows-PCs. Der PC behält seine Regeln: Was er
bestätigen lässt, wartet am PC auf Master, vom Mac aus gibt es keine Rückfrage-Abkürzung.

Am PC (einmal):

1. Tailscale auf PC und Mac anmelden (gleiches Konto).
2. In der `core/jarvis.toml` des PCs `host = "<Tailnet-IP des PCs>"` setzen (Adresse mit
   `tailscale ip -4`). Der Core nimmt nur localhost und Tailnet-Adressen an, keine
   Heimnetz-Adressen.
3. Token anlegen: `uv run jarvis secrets generate api_token`, den Core neu starten.
4. Windows-Firewall: Port 8765 nur für das Tailscale-Netz freigeben (Windows fragt beim Start).

Am Mac (einmal): `uv run jarvis secrets set pc_knoten` (Adresse `http://<Tailnet-IP>:8765`
und derselbe Token), dann in `jarvis.toml` den Block `[mcp_servers.pcnode]` aus
`jarvis.example.toml` einschalten und JARVIS neu starten. Prüfen: "Ist der PC erreichbar?"

HUD am PC beim Mac-Start: Ist `pc_knoten` hinterlegt und antwortet der PC, fragt der Mac-Starter
"Auch auf dem PC öffnen?" (20 s ohne Klick = Nein). Am PC einmal `git pull`, im Ordner `hud`
`npm run tauri build -- --no-bundle`, dann den Core neu starten.

Sprechbeispiele: "Öffne auf dem PC Disziplin", "Stell am PC die Lautstärke auf 30". Stopp: der
Not-Aus am Mac stoppt nur den Mac; "Not-Aus am PC" ruft `pc_notaus`.

Apps öffnen: Disziplin und Schach-Coach stehen in `jarvis.example.toml` als `--app` des PC-Blocks
(sie öffnen im Standardbrowser des PCs). Weitere Apps: eine Zeile `"--app", "NAME=ZIEL"`.

## Mac-App "JARVIS HUD" (M3.2, M3.14)

Einmalig (braucht die Xcode Command Line Tools), im Repo-Ordner:

```bash
brew install rust
```

Bauen und installieren, auch nach jedem `git pull` mit Änderungen unter `hud/` (vorher die App
beenden):

```bash
cd hud && npm ci --ignore-scripts && npm run tauri build && ditto "src-tauri/target/release/bundle/macos/JARVIS HUD.app" "/Applications/JARVIS HUD.app"
```

Danach öffnet `JARVIS.command` die App statt des Browsers. Sie hat ein Symbol in der Menüleiste
(HUD zeigen, Overlay, Not-Aus, beim Anmelden starten, Beenden), den systemweiten Not-Aus ⌃⌥N, das
Overlay ⌃⌥O und holt ihr Fenster nach vorn, sobald "Hey Jarvis" erkannt wird. Das rote X versteckt
das Fenster nur; ein Klick auf das Dock-Symbol holt es zurück. "Beim Anmelden starten" startet nur
das HUD, nicht den Core. Bildschirm lesen und Vormachen gibt es nur unter Windows.

## Nach einem Neustart: Core und Sprachclient starten

Der Mac startet Core und Sprachclient nicht von selbst; "Beim Anmelden starten" öffnet nur das HUD.
Nach jedem Neustart `JARVIS.command` auf dem Schreibtisch doppelklicken. Das Skript
`scripts/jarvis-start.command` startet Ollama, Core, HUD und, wenn `[voice] enabled = true` gilt,
auch den Sprachclient (Mikrofon). Läuft der Core schon, startet es nur das Fehlende. Wird der Core
allein gestartet (`uv run jarvis serve`), hört JARVIS nichts, weil der Sprachclient (`uv run jarvis
voice run`) ein eigener Prozess ist. Prüfen: `pgrep -fl "jarvis voice run"` zeigt genau einen Prozess;
`~/.jarvis/logs/voice.log` endet mit "Bereit. Sage "Hey Jarvis"".

## Kontextfenster auf dem Mac

Die Ollama-App läuft mit 4096 Tokens, eine Anfrage mit allen Werkzeugen ist rund 7.500 Tokens groß.
Darum eine Variante desselben Modells mit 16384 Tokens (kein zusätzlicher Download):

```bash
printf 'FROM qwen3.5:4b\nPARAMETER num_ctx 16384\n' > /tmp/Modelfile && ollama create qwen3.5:4b-16k -f /tmp/Modelfile
```

In `core/jarvis.toml` ganz oben (vor dem ersten `[...]`-Block):

```toml
model = "qwen3.5:4b-16k"
context_tokens = 16384
```

Steht `OLLAMA_CONTEXT_LENGTH` in der Shell auf einem kleineren Wert, warnt der Core beim Start
trotzdem; maßgeblich ist die Spalte `CONTEXT` in `ollama ps`.

## Werkzeugauswahl (schneller)

```bash
ollama pull nomic-embed-text
```

In `core/jarvis.toml` ganz oben:

```toml
tool_select_limit = 8
tool_select_always = ["add_note", "list_notes", "update_note", "complete_note", "list_events", "set_timer", "disziplin_heute"]
```

Findet JARVIS ein Werkzeug nicht mehr, seinen Namen in `tool_select_always` ergänzen oder das Limit
erhöhen.

## Männerstimme

In `core/jarvis.toml` unter `[voice]`: `tts_voice_de = "de_DE-thorsten-high"` (hohe Qualität, 114 MB)
oder `"de_DE-thorsten-medium"` (63 MB), danach im Ordner `core/` einmal `uv run jarvis voice setup`
und JARVIS neu starten. `tts_pitch = 1.1` macht die Stimme etwas heller (0.85 bis 1.2).

## Apps öffnen

"Öffne Spotify", "Mach den Rechner auf" oder "Öffne die Disziplin-App" öffnet die App ohne Modell
und holt sie nach vorne. In `core/jarvis.toml`:

```toml
[mcp_servers.pc]
command = "python"
args = ["-m", "mcp_servers.pc",
  "--app", "Disziplin=https://app-nils-disziplin.vercel.app",
  "--app", "Schach-Coach=https://schach-coach-henna.vercel.app"]

[mcp_servers.pc.tools]
list_apps = "READ"
open_app = "WRITE_LOCAL"
```

Adressen öffnen sich im Standardbrowser (jedes Mal ein neuer Tab). Terminal und Skripteditor werden
nicht angeboten. Schließen und Fenster anordnen geht am Mac noch nicht.
