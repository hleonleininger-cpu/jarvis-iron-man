# JARVIS auf einem neuen Windows-PC aufbauen (M13.4).
#   powershell -ExecutionPolicy Bypass -File scripts\wiederaufbau.ps1 -Backup D:\jarvis-backups
# Das Skript installiert nichts selbst: fehlt git, uv oder Ollama, nennt es den Befehl und stoppt.
# Zugangsdaten stehen nie im Backup; danach `jarvis secrets set ...` (der Befehl listet, was fehlt).
param(
    [string]$Backup = "",   # Backup-Datei oder Ordner mit Backups (optional)
    [string]$Repo = "https://github.com/hleonleininger-cpu/jarvis-iron-man.git",
    [string]$Ziel = "$HOME\jarvis-iron-man"
)
$ErrorActionPreference = "Stop"

$fehlt = @()
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { $fehlt += "git:    winget install --id Git.Git" }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { $fehlt += "uv:     winget install --id astral-sh.uv" }
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { $fehlt += "Ollama: winget install --id Ollama.Ollama" }
if ($fehlt.Count -gt 0) {
    Write-Host "Es fehlt noch etwas. Bitte installieren und das Skript erneut starten:"
    $fehlt | ForEach-Object { Write-Host "  $_" }
    exit 1
}

if ($Backup -ne "") { $Backup = (Resolve-Path $Backup).Path }   # vor dem Ordnerwechsel absolut machen
if (-not (Test-Path "$Ziel\.git")) { git clone $Repo $Ziel; if ($LASTEXITCODE) { exit $LASTEXITCODE } }
Set-Location "$Ziel\core"
uv sync --locked
if ($LASTEXITCODE) { exit $LASTEXITCODE }

$cliArgs = @("run", "jarvis", "wiederaufbau")
if ($Backup -ne "") { $cliArgs += @("--backup", $Backup) }
& uv @cliArgs
exit $LASTEXITCODE
