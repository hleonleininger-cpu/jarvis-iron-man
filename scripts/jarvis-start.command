#!/usr/bin/env bash
# JARVIS auf dem Mac mit einem Doppelklick starten (M2.14): Ollama, Core, HUD und, wenn in
# jarvis.toml eingeschaltet, die Sprachsteuerung. Das HUD öffnet sich als Mac-App, wenn
# "JARVIS HUD" unter /Applications liegt, sonst im Browser.
#   Doppelklick im Finder   oder   scripts/jarvis-start.command
#   scripts/jarvis-start.command --pruefen   prüft nur, ob alles da ist, und startet nichts.
#   --leise          HUD bleibt zu, bis "Hey Jarvis" es holt (so startet der Autostart)
#   --autostart      startet JARVIS ab jetzt bei jeder Anmeldung leise; --autostart-aus nimmt es zurück
# Beenden: Strg+C oder das Terminal-Fenster schließen; es werden nur Programme beendet, die
# dieses Skript selbst gestartet hat.
set -uo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"  # Finder startet ohne Homebrew-Pfad
REPO="$(cd "$(dirname "$0")/.." && pwd)"
CORE_URL="http://127.0.0.1:8765"
HUD_URL="http://127.0.0.1:5173"
APP="/Applications/JARVIS HUD.app"
LOG="$HOME/.jarvis/logs"
mkdir -p "$LOG"

AGENT="$HOME/Library/LaunchAgents/local.jarvis.start.plist"
if [ "${1:-}" = "--autostart" ]; then
    mkdir -p "$HOME/Library/LaunchAgents"
    # Über "open" und Terminal: dort hängen die Mikrofon-Rechte, nicht bei launchd
    cat >"$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.jarvis.start</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/open</string><string>-g</string><string>$REPO/scripts/jarvis-leise.command</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLIST
    echo "Autostart eingerichtet: $AGENT"
    exit 0
fi
if [ "${1:-}" = "--autostart-aus" ]; then
    rm -f "$AGENT"
    echo "Autostart entfernt."
    exit 0
fi
leise=0
[ "${1:-}" = "--leise" ] && leise=1

fehlt=0
for programm in uv node npm curl; do
    command -v "$programm" >/dev/null 2>&1 || { echo "Es fehlt: $programm (brew install $programm)"; fehlt=1; }
done
command -v ollama >/dev/null 2>&1 || { echo "Es fehlt: ollama (brew install ollama)"; fehlt=1; }
[ -d "$REPO/core" ] && [ -d "$REPO/hud" ] || { echo "Ordner core oder hud fehlt in $REPO"; fehlt=1; }
if [ "$fehlt" -ne 0 ]; then
    echo "Bitte das Fehlende installieren und noch einmal starten."
    read -r -p "Enter zum Schließen" _
    exit 1
fi
if [ "${1:-}" = "--pruefen" ]; then
    echo "Alles vorhanden. Es wird nichts gestartet."
    exit 0
fi

pids=()
core=""    # diese zwei startet die Wache am Ende neu, wenn sie abstürzen
stimme=""
starte_core() {
    (cd "$REPO/core" && exec uv run jarvis serve) >>"$LOG/core.log" 2>&1 &
    core=$!
}
starte_stimme() {
    (cd "$REPO/core" && exec uv run jarvis voice run) >>"$LOG/voice.log" 2>&1 &
    stimme=$!
}
baum() {  # PID samt aller Kindprozesse ("uv run" reicht ein Signal nicht zuverlässig durch)
    local kind
    for kind in $(pgrep -P "$1" 2>/dev/null); do baum "$kind"; done
    echo "$1"
}
aufraeumen() {
    trap - INT TERM HUP EXIT
    echo
    echo "JARVIS wird beendet ..."
    local pid i alle=() rest=()
    for pid in "${pids[@]:-}" "$core" "$stimme"; do
        [ -n "$pid" ] && alle+=($(baum "$pid"))
    done
    [ "${#alle[@]}" -gt 0 ] && kill "${alle[@]}" 2>/dev/null
    # Höchstens 5 Sekunden: ein offener Ereignisstrom (HUD) hält den Server sonst am Leben, und
    # das Mikrofon bliebe offen.
    for ((i = 0; i < 5; i++)); do
        rest=()
        for pid in "${alle[@]:-}"; do
            [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && rest+=("$pid")
        done
        [ "${#rest[@]}" -eq 0 ] && break
        sleep 1
    done
    [ "${#rest[@]}" -gt 0 ] && kill -9 "${rest[@]}" 2>/dev/null
    exit 0
}
trap aufraeumen INT TERM HUP EXIT

warte_auf() {  # URL, Sekunden
    local i
    for ((i = 0; i < $2; i++)); do
        curl -fs -o /dev/null "$1" && return 0
        sleep 1
    done
    return 1
}

# 1. Ollama (das Modell läuft lokal)
if ! curl -fs -o /dev/null http://127.0.0.1:11434/; then
    echo "Starte Ollama ..."
    # Kontextfenster wie in jarvis.toml (context_tokens), sonst warnt der Core
    ctx="$(cd "$REPO/core" && uv run python -c "from jarvis_core.config import load_settings; print(load_settings().context_tokens)" 2>/dev/null | tail -1)"
    case "$ctx" in ''|*[!0-9]*) ctx=4096 ;; esac
    OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-$ctx}" ollama serve >"$LOG/ollama.log" 2>&1 &
    pids+=($!)
    warte_auf http://127.0.0.1:11434/ 30 || { echo "Ollama startet nicht (siehe $LOG/ollama.log)."; exit 1; }
fi

# 2. Core
if curl -fs -o /dev/null "$CORE_URL/health"; then
    echo "Der Core läuft schon."
else
    echo "Starte den Core ..."
    : >"$LOG/core.log"
    starte_core
    warte_auf "$CORE_URL/health" 90 || { echo "Der Core startet nicht (siehe $LOG/core.log)."; exit 1; }
fi

# 3. HUD (die installierte App bringt ihre Oberfläche selbst mit)
if [ -d "$APP" ]; then
    HUD_URL=""
elif curl -fs -o /dev/null "$HUD_URL/"; then
    echo "Das HUD läuft schon."
else
    echo "Starte das HUD ..."
    [ -d "$REPO/hud/node_modules" ] || (cd "$REPO/hud" && npm ci --ignore-scripts)
    (cd "$REPO/hud" && exec npm run dev -- --host 127.0.0.1) >"$LOG/hud.log" 2>&1 &
    pids+=($!)
    warte_auf "$HUD_URL/" 60 || { echo "Das HUD startet nicht (siehe $LOG/hud.log)."; exit 1; }
fi

# 4. Sprache, nur wenn in jarvis.toml unter [voice] eingeschaltet
if (cd "$REPO/core" && uv run python -c "import sys; from jarvis_core.config import load_settings; sys.exit(0 if load_settings().voice.enabled else 1)") 2>/dev/null; then
    echo "Starte die Sprachsteuerung ..."
    : >"$LOG/voice.log"
    starte_stimme
else
    echo "Sprache ist aus ([voice] enabled in jarvis.toml)."
fi

# 5. Mac wach halten, solange JARVIS läuft (sonst schläft er ein und hört nicht mehr zu).
# Nur der Ruhezustand wird verhindert, der Bildschirm darf ausgehen; endet mit diesem Skript.
if command -v caffeinate >/dev/null 2>&1; then
    caffeinate -i -w $$ &
    pids+=($!)
fi

# Die Frage "auch auf dem PC öffnen?" (Fenster und Stimme) ist aus: Masters Wunsch (23.12.),
# eine andere Lösung folgt. Der Code bleibt (mcp_servers.pcnode.hud, JARVIS_FRAGE_PC).

if [ "$leise" -eq 0 ]; then
    if [ -n "$HUD_URL" ]; then open "$HUD_URL"; else open "$APP"; fi
elif [ -z "$HUD_URL" ]; then
    open -g "$APP" --args --leise
fi
echo "JARVIS läuft. HUD: ${HUD_URL:-App JARVIS HUD}   Protokolle: $LOG"
echo "Zum Beenden Strg+C drücken oder dieses Fenster schließen."

# 6. Wache: Stürzt der Core oder die Sprachsteuerung ab, merkte es sonst niemand, und JARVIS bliebe
# bis zum nächsten Start stumm. Wer sich selbst ordentlich beendet, bleibt aus.
versuche=5
wache() {  # Name, Prozess, Startbefehl
    [ -n "$2" ] && ! kill -0 "$2" 2>/dev/null || return 0
    wait "$2" && { echo "$1 ist beendet."; return 1; }
    [ "$versuche" -gt 0 ] || { echo "$1 bleibt aus, zu viele Abstürze. Protokolle: $LOG"; return 1; }
    versuche=$((versuche - 1))
    echo "$(date +%H:%M) $1 war abgestürzt und startet neu."
    "$3"
}
while :; do
    sleep 5 &
    wait $!
    wache "Der Core" "$core" starte_core || core=""
    wache "Die Sprachsteuerung" "$stimme" starte_stimme || stimme=""
done
