# Test-Core für Informatiker (Windows): eigener Core auf 127.0.0.1:8799 in einem Wegwerf-Ordner.
# Er sieht nichts von deinem JARVIS: eigenes Heimatverzeichnis (Notizen, Gedächtnis, Logs), nur die
# harmlosen Server aus core\jarvis.tester.toml, kein Zugangstoken nötig (nur lokal erreichbar).
# Aufruf: .\scripts\tester-core.ps1 [-Ordner C:\Pfad]    Beenden: Strg+C. Aufräumen: Ordner löschen.
param([string]$Ordner = (Join-Path $env:TEMP "jarvis-tester"))
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force -Path (Join-Path $Ordner "home") | Out-Null
Copy-Item -Force (Join-Path $Repo "core\jarvis.tester.toml") (Join-Path $Ordner "jarvis.toml")
Set-Location $Ordner
$env:USERPROFILE = Join-Path $Ordner "home"
$env:HOME = $env:USERPROFILE
Write-Host "Test-Core auf http://127.0.0.1:8799  (Web-Oberfläche dort, Daten in $Ordner)"
uv run --project (Join-Path $Repo "core") jarvis serve
