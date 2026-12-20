# JARVIS am Windows-PC beenden: Core und Sprachclient samt Kindprozessen. Ollama bleibt an (sie
# wird beim nächsten Start nur gestartet, wenn sie nicht läuft). Bau-Aufträge an Claude Code laufen
# als eigener Läufer weiter und werden nicht angefasst. Läuft täglich um 22:30 (siehe
# jarvis-start-pc.ps1 -Einrichten); von Hand jederzeit möglich.
$ErrorActionPreference = "Continue"
$Treffer = Get-CimInstance Win32_Process -Filter "Name like 'python%' or Name like 'jarvis%' or Name like 'uv%'" |
    Where-Object {
        $_.CommandLine -match "jarvis" -and
        (($_.CommandLine -match "\bserve\b") -or ($_.CommandLine -match "\bvoice\b" -and $_.CommandLine -match "\brun\b")) -and
        $_.CommandLine -notmatch "tester-core"
    }
foreach ($P in $Treffer) {
    & taskkill /PID $P.ProcessId /T /F 2>$null | Out-Null
    Write-Host "Beendet: $($P.ProcessId)"
}
if (-not $Treffer) { Write-Host "JARVIS lief nicht." }
