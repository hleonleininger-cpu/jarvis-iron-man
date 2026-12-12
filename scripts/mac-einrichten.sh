#!/usr/bin/env bash
# JARVIS auf dem Mac fertig einrichten (M2.14). Einmal ausführen, danach reicht der Doppelklick auf
# dem Schreibtisch. Mehrfaches Ausführen schadet nicht.
#   scripts/mac-einrichten.sh
# Was passiert: Sprachpakete, Sprachmodelle, Sprache in jarvis.toml einschalten, Modell prüfen,
# Mikrofon-Freigabe auslösen, Starter "JARVIS" auf den Schreibtisch legen, Funktionsprüfung.
set -uo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
MODELL="qwen3.5:4b"
ok=0
schritt() { echo; echo "== $1"; }
fehler() { echo "FEHLER: $1"; ok=1; }

for programm in uv ollama node npm; do
    command -v "$programm" >/dev/null 2>&1 || { echo "Es fehlt: $programm (brew install $programm)"; exit 1; }
done
cd "$REPO/core" || exit 1

schritt "1/6 Sprachpakete installieren"
uv sync --extra voice || fehler "uv sync --extra voice"

schritt "2/6 Sprachmodelle laden (einmalig, ca. 290 MB)"
uv run jarvis voice setup --ja || fehler "jarvis voice setup"

schritt "3/6 Sprache in jarvis.toml einschalten"
uv run python - <<'PY' || fehler "jarvis.toml"
import re
from jarvis_core.config import config_path

path = config_path()
text = path.read_text(encoding="utf-8") if path.exists() else ""
if re.search(r"^\[voice\]", text, re.M):
    block = re.search(r"^\[voice\][^\[]*", text, re.M)
    section = block.group(0) if block else ""
    if re.search(r"^enabled\s*=", section, re.M):
        new = re.sub(r"^enabled\s*=.*$", "enabled = true", section, count=1, flags=re.M)
    else:
        new = section.replace("[voice]", "[voice]\nenabled = true", 1)
    text = text.replace(section, new, 1)
else:
    text = text.rstrip("\n") + "\n\n[voice]\nenabled = true\n"
path.write_text(text, encoding="utf-8")
print(f"Sprache eingeschaltet in {path}")
PY

schritt "4/6 Sprachmodell ($MODELL) bereithalten"
if ! curl -fs -o /dev/null http://127.0.0.1:11434/; then
    OLLAMA_CONTEXT_LENGTH=8192 ollama serve >/dev/null 2>&1 &
    OLLAMA_PID=$!
    for _ in $(seq 1 30); do curl -fs -o /dev/null http://127.0.0.1:11434/ && break; sleep 1; done
fi
ollama pull "$MODELL" || fehler "ollama pull $MODELL"
[ -n "${OLLAMA_PID:-}" ] && kill "$OLLAMA_PID" 2>/dev/null

schritt "5/6 Mikrofon freigeben und Starter auf den Schreibtisch legen"
echo "macOS fragt gleich nach dem Mikrofon: bitte auf \"OK\" klicken."
uv run python -c "import sounddevice as sd; sd.rec(1600, 16000, 1, dtype='int16', blocking=True); print('Mikrofon: ok')" \
    || fehler "Mikrofon (Systemeinstellungen, Datenschutz & Sicherheit, Mikrofon, Terminal erlauben)"
STARTER="$HOME/Desktop/JARVIS.command"
printf '#!/usr/bin/env bash\nexec "%s/scripts/jarvis-start.command" "$@"\n' "$REPO" > "$STARTER"
chmod +x "$STARTER"
xattr -d com.apple.quarantine "$STARTER" 2>/dev/null
chmod +x "$REPO/scripts/jarvis-start.command"
"$REPO/scripts/jarvis-start.command" --pruefen || fehler "Starter-Prüfung"
echo "Starter liegt auf dem Schreibtisch: JARVIS.command"

schritt "6/6 Funktionsprüfung"
uv run jarvis voice doctor || fehler "jarvis voice doctor"

echo
if [ "$ok" -eq 0 ]; then
    echo "Fertig. Zwei Freigaben für die Tastenkürzel (Strg+Alt+J) setzt du einmal von Hand:"
else
    echo "Fertig mit Fehlern (siehe oben). Die Tastenkürzel brauchen außerdem zwei Freigaben:"
fi
echo "  Systemeinstellungen > Datenschutz & Sicherheit > Eingabeüberwachung und Bedienungshilfen > Terminal an."
open "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent" 2>/dev/null
exit "$ok"
