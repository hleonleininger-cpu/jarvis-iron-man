# JARVIS am Windows-PC starten: Ollama, den Core und das HUD, jeweils nur, wenn sie noch nicht laufen
# (der Sprachclient läuft hauptsächlich am Mac; am PC nur mit -MitStimme). Startet mit der Anmeldung am PC, zu jeder Uhrzeit (Beenden: jarvis-stop-pc.ps1).
# Core und Sprachclient laufen unter "jarvis wache": nach einem Absturz startet sie den Teil neu, höchstens
# fünfmal; nach jarvis-stop-pc.ps1, Not-Aus oder Abmelden bleibt er aus.
#   -Einrichten   Verknüpfung im Autostart-Ordner (startet beim Anmelden) und zwei Aufgaben ohne feste
#                 Zeit: "JARVIS Start" (von Hand) und "JARVIS Stop" (von Hand und für "Gute Nacht",
#                 [geraete] gute_nacht_beendet); ohne Administratorrechte
#   -Entfernen    nimmt Verknüpfung und Aufgaben wieder weg
#   -MitStimme    startet zusätzlich den Sprachclient am PC (Standard: aus, Sprache läuft am Mac)
#   -OhneHud      startet das HUD nicht (z. B. wenn du gerade etwas anderes im Vollbild machst)
param([switch]$Einrichten, [switch]$Entfernen, [switch]$MitStimme, [switch]$OhneHud)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Verknuepfung = Join-Path ([Environment]::GetFolderPath("Startup")) "JARVIS.lnk"

$Aufgaben = @("JARVIS Start", "JARVIS Stop")

if ($Entfernen) {
    Remove-Item -LiteralPath $Verknuepfung -ErrorAction SilentlyContinue
    foreach ($Name in $Aufgaben) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    }
    Write-Host "Autostart und Aufgaben entfernt."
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
    # Geplante Aufgaben des Benutzers (laufen nur, solange er angemeldet ist, ohne Administrator).
    $Stopp = Join-Path $PSScriptRoot "jarvis-stop-pc.ps1"
    $Plan = @(
        @{ Name = "JARVIS Start"; Skript = $MyInvocation.MyCommand.Path },
        @{ Name = "JARVIS Stop"; Skript = $Stopp }
    )
    foreach ($Eintrag in $Plan) {
        $Aktion = New-ScheduledTaskAction -Execute "powershell.exe" -WorkingDirectory $Repo `
            -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$($Eintrag.Skript)`""
        $Einstellungen = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
        Register-ScheduledTask -TaskName $Eintrag.Name -Action $Aktion `
            -Settings $Einstellungen -Force | Out-Null
        Write-Host "Aufgabe '$($Eintrag.Name)' eingerichtet."
    }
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
        -FilePath "uv" -ArgumentList "run", "--no-sync", "jarvis", "wache", "serve" `
        -RedirectStandardOutput (Join-Path $Log "serve.out.log") `
        -RedirectStandardError (Join-Path $Log "serve.err.log")
}

# Sprachclient (jarvis voice run) nur mit -MitStimme: braucht den Core, läuft nur einmal und beendet
# sich selbst mit einer Meldung, wenn [voice] in jarvis.toml aus ist oder das Mikrofon fehlt.
for ($i = 0; $i -lt 60 -and -not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue); $i++) {
    Start-Sleep -Seconds 1
}
$Stimme = Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'jarvis%' or Name like 'uv%'" |
    Where-Object { $_.CommandLine -match "jarvis" -and $_.CommandLine -match "\bvoice\b" -and $_.CommandLine -match "\brun\b" }
if ($MitStimme -and -not $Stimme) {
    Start-Process -WindowStyle Hidden -WorkingDirectory (Join-Path $Repo "core") `
        -FilePath "uv" -ArgumentList "run", "--no-sync", "jarvis", "wache", "voice", "run" `
        -RedirectStandardOutput (Join-Path $Log "voice.out.log") `
        -RedirectStandardError (Join-Path $Log "voice.err.log")
}

# HUD (Tauri, Release-Build ohne Installer: `npm run tauri build -- --no-bundle` im Ordner hud).
# Fehlt der Build, wird das HUD übersprungen. Das HUD spricht nur mit localhost (ADR-024).
$Hud = Join-Path $Repo "hud\src-tauri\target\release\jarvis-hud.exe"
if (-not $OhneHud -and (Test-Path $Hud) -and -not (Get-Process -Name "jarvis-hud" -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $Hud -WorkingDirectory (Split-Path $Hud)
}
