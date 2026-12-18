# JARVIS am Windows-PC starten: Ollama und den Core, jeweils nur, wenn sie noch nicht laufen.
# Beim Anmelden gestartet über eine Verknüpfung im Autostart-Ordner (einrichten: -Einrichten, entfernen: -Entfernen).
param([switch]$Einrichten, [switch]$Entfernen)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Verknuepfung = Join-Path ([Environment]::GetFolderPath("Startup")) "JARVIS.lnk"

if ($Entfernen) {
    Remove-Item -LiteralPath $Verknuepfung -ErrorAction SilentlyContinue
    Write-Host "Autostart entfernt."
    exit 0
}

if ($Einrichten) {
    # Verknüpfung im Autostart-Ordner des Benutzers: braucht keine Administratorrechte.
    $Link = (New-Object -ComObject WScript.Shell).CreateShortcut($Verknuepfung)
    $Link.TargetPath = "powershell.exe"
    $Link.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`""
    $Link.WorkingDirectory = $Repo
    $Link.Save()
    Write-Host "Autostart eingerichtet: $Verknuepfung"
    exit 0
}

function Antwortet($Url) {
    try { Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3 | Out-Null; return $true }
    catch { return $false }
}

if (-not (Antwortet "http://127.0.0.1:11434/api/tags")) {
    Start-Process -WindowStyle Hidden -FilePath "ollama" -ArgumentList "serve"
    for ($i = 0; $i -lt 30 -and -not (Antwortet "http://127.0.0.1:11434/api/tags"); $i++) {
        Start-Sleep -Seconds 1
    }
}

$Log = Join-Path $env:USERPROFILE ".jarvis\logs"
New-Item -ItemType Directory -Force -Path $Log | Out-Null
$Laeuft = Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'jarvis%'" |
    Where-Object { $_.CommandLine -match "jarvis" -and $_.CommandLine -match "\bserve\b" }
if (-not $Laeuft) {
    Start-Process -WindowStyle Hidden -WorkingDirectory (Join-Path $Repo "core") `
        -FilePath "uv" -ArgumentList "run", "--no-sync", "jarvis", "serve" `
        -RedirectStandardOutput (Join-Path $Log "serve.out.log") `
        -RedirectStandardError (Join-Path $Log "serve.err.log")
}
