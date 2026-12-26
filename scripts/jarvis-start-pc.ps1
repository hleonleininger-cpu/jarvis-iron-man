# JARVIS am Windows-PC starten: Ollama, den Core und das HUD, jeweils nur, wenn sie noch nicht laufen
# (der Sprachclient läuft hauptsächlich am Mac; am PC nur mit -MitStimme). Läuft täglich von 14:00 bis 22:30 (Beenden: jarvis-stop-pc.ps1).
# Core und Sprachclient laufen unter "jarvis wache": nach einem Absturz startet sie den Teil neu, höchstens
# fünfmal und nur im Zeitfenster; nach jarvis-stop-pc.ps1, Not-Aus oder Abmelden bleibt er aus.
#   -Einrichten   Verknüpfung im Autostart-Ordner (startet beim Anmelden, aber nur im Zeitfenster)
#                 und zwei geplante Aufgaben: "JARVIS Start" 14:00, "JARVIS Stop" 22:30
#                 (ohne Administratorrechte; ist der PC um 14:00 aus, startet sie beim nächsten Mal)
#   -Entfernen    nimmt Verknüpfung und Aufgaben wieder weg
#   -MitStimme    startet zusätzlich den Sprachclient am PC (Standard: aus, Sprache läuft am Mac)
#   -OhneHud      startet das HUD nicht (z. B. wenn du gerade etwas anderes im Vollbild machst)
#   -NurImFenster nur starten, wenn es zwischen 14:00 und 22:30 ist (so startet die Verknüpfung)
param([switch]$Einrichten, [switch]$Entfernen, [switch]$NurImFenster, [switch]$MitStimme, [switch]$OhneHud)

$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Verknuepfung = Join-Path ([Environment]::GetFolderPath("Startup")) "JARVIS.lnk"

$Aufgaben = @("JARVIS Start", "JARVIS Stop")
$StartUhr = "14:00"
$StoppUhr = "22:30"

if ($Entfernen) {
    Remove-Item -LiteralPath $Verknuepfung -ErrorAction SilentlyContinue
    foreach ($Name in $Aufgaben) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    }
    Write-Host "Autostart und Zeitplan entfernt."
    exit 0
}

if ($Einrichten) {
    # Verknüpfung im Autostart-Ordner des Benutzers: braucht keine Administratorrechte.
    $Link = (New-Object -ComObject WScript.Shell).CreateShortcut($Verknuepfung)
    $Link.TargetPath = "powershell.exe"
    $Link.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`" -NurImFenster"
    $Link.WorkingDirectory = $Repo
    $Link.Save()
    Write-Host "Autostart eingerichtet: $Verknuepfung (nur zwischen $StartUhr und $StoppUhr)"
    # Geplante Aufgaben des Benutzers (laufen nur, solange er angemeldet ist, ohne Administrator).
    $Stopp = Join-Path $PSScriptRoot "jarvis-stop-pc.ps1"
    $Plan = @(
        @{ Name = "JARVIS Start"; Uhr = $StartUhr; Skript = $MyInvocation.MyCommand.Path },
        @{ Name = "JARVIS Stop"; Uhr = $StoppUhr; Skript = $Stopp }
    )
    foreach ($Eintrag in $Plan) {
        $Aktion = New-ScheduledTaskAction -Execute "powershell.exe" -WorkingDirectory $Repo `
            -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$($Eintrag.Skript)`""
        $Ausloeser = New-ScheduledTaskTrigger -Daily -At $Eintrag.Uhr
        $Einstellungen = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
        Register-ScheduledTask -TaskName $Eintrag.Name -Action $Aktion -Trigger $Ausloeser `
            -Settings $Einstellungen -Force | Out-Null
        Write-Host "Aufgabe '$($Eintrag.Name)' täglich um $($Eintrag.Uhr) eingerichtet."
    }
    exit 0
}

if ($NurImFenster) {
    $Jetzt = (Get-Date).TimeOfDay
    if ($Jetzt -lt [TimeSpan]::Parse($StartUhr) -or $Jetzt -ge [TimeSpan]::Parse($StoppUhr)) { exit 0 }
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
        -FilePath "uv" -ArgumentList "run", "--no-sync", "jarvis", "wache", "serve", "--fenster", "$StartUhr-$StoppUhr" `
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
        -FilePath "uv" -ArgumentList "run", "--no-sync", "jarvis", "wache", "voice", "run", "--fenster", "$StartUhr-$StoppUhr" `
        -RedirectStandardOutput (Join-Path $Log "voice.out.log") `
        -RedirectStandardError (Join-Path $Log "voice.err.log")
}

# HUD (Tauri, Release-Build ohne Installer: `npm run tauri build -- --no-bundle` im Ordner hud).
# Fehlt der Build, wird das HUD übersprungen. Das HUD spricht nur mit localhost (ADR-024).
$Hud = Join-Path $Repo "hud\src-tauri\target\release\jarvis-hud.exe"
if (-not $OhneHud -and (Test-Path $Hud) -and -not (Get-Process -Name "jarvis-hud" -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $Hud -WorkingDirectory (Split-Path $Hud)
}
