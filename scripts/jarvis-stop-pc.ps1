# JARVIS am Windows-PC beenden: Core, Sprachclient und HUD samt Kindprozessen. Ollama bleibt an (sie
# wird beim nächsten Start nur gestartet, wenn sie nicht läuft). Bau-Aufträge an Claude Code laufen
# als eigener Läufer weiter und werden nicht angefasst. Von Hand jederzeit
# oder über die Aufgabe "JARVIS Stop" bei "Gute Nacht" (siehe jarvis-start-pc.ps1 -Einrichten).
$ErrorActionPreference = "Continue"
$Treffer = Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'jarvis%' or Name like 'uv%'" |
    Where-Object {
        $_.CommandLine -match "jarvis" -and
        (($_.CommandLine -match "\bserve\b") -or ($_.CommandLine -match "\bvoice\b" -and $_.CommandLine -match "\brun\b")) -and
        $_.CommandLine -notmatch "tester-core"
    }
# Not-Aus-Marke zuerst: daran erkennt die Wache (jarvis wache), dass das Ende gewollt ist.
$Marke = Join-Path $env:USERPROFILE ".jarvis\not-aus"
New-Item -ItemType Directory -Force -Path (Split-Path $Marke) | Out-Null
Set-Content -LiteralPath $Marke -Value "not-aus"
foreach ($P in $Treffer) {
    & taskkill /PID $P.ProcessId /T /F 2>$null | Out-Null
    Write-Host "Beendet: $($P.ProcessId)"
}
if (-not $Treffer) { Write-Host "JARVIS lief nicht." }

# HUD: nur das gebaute Programm dieses Repos beenden (Tray-Symbol verschwindet mit).
$HudPfad = Join-Path (Split-Path -Parent $PSScriptRoot) "hud\src-tauri\target\release\jarvis-hud.exe"
Get-Process -Name "jarvis-hud" -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -eq $HudPfad } |
    ForEach-Object { Stop-Process -Id $_.Id -Force; Write-Host "HUD beendet: $($_.Id)" }
