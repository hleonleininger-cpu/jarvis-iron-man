#!/usr/bin/env bash
# JARVIS auf einem neuen Linux-/macOS-Rechner aufbauen (M13.4).
#   scripts/wiederaufbau.sh [Backup-Datei-oder-Ordner]
# Installiert nichts selbst: fehlt git, uv oder Ollama, wird das genannt und gestoppt.
set -euo pipefail

BACKUP="${1:-}"
[ -z "$BACKUP" ] || BACKUP="$(realpath "$BACKUP")"   # vor dem Ordnerwechsel absolut machen
REPO="${JARVIS_REPO:-https://github.com/hleonleininger-cpu/jarvis-iron-man.git}"
ZIEL="${JARVIS_ZIEL:-$HOME/jarvis-iron-man}"

fehlt=0
for programm in git uv ollama; do
    if ! command -v "$programm" >/dev/null 2>&1; then
        echo "Es fehlt: $programm (bitte mit dem Paketmanager installieren, dann erneut starten)"
        fehlt=1
    fi
done
[ "$fehlt" -eq 0 ] || exit 1

[ -d "$ZIEL/.git" ] || git clone "$REPO" "$ZIEL"
cd "$ZIEL/core"
uv sync --locked
if [ -n "$BACKUP" ]; then
    uv run jarvis wiederaufbau --backup "$BACKUP"
else
    uv run jarvis wiederaufbau
fi
