#!/usr/bin/env bash
# Test-Core für Informatiker: eigener Core auf 127.0.0.1:8799 in einem Wegwerf-Ordner.
# Er sieht nichts von deinem JARVIS: eigenes Heimatverzeichnis (Notizen, Gedächtnis, Logs), kein
# Schlüsselbund-Zugriff nötig (lokal ohne Token), nur die harmlosen Server aus core/jarvis.tester.toml.
# Aufruf: scripts/tester-core.sh [Ordner]    Beenden: Strg+C. Aufräumen: den Ordner löschen.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
dir="${1:-${TMPDIR:-/tmp}/jarvis-tester}"
mkdir -p "$dir/home"
cp "$repo/core/jarvis.tester.toml" "$dir/jarvis.toml"
cd "$dir"
export HOME="$dir/home" USERPROFILE="$dir/home"
echo "Test-Core auf http://127.0.0.1:8799  (Web-Oberfläche dort, Daten in $dir)"
exec uv run --project "$repo/core" jarvis serve
