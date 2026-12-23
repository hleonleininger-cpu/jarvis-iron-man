"""M17.18: Freie PowerShell-Befehle am PC, nur nach Rückfrage; Gefährliches läuft nie.

Die Beispiele unten sind Testfälle für die Sperrliste. Keiner davon wird ausgeführt."""

import pytest

from mcp_servers.pc import freecmd, server


@pytest.mark.parametrize(
    "command",
    [
        "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5",
        "ipconfig",
        "Get-ChildItem C:\\Users\\nilsl\\Downloads",
        "Get-Date -Format 'dd.MM.yyyy'",
        "winget list",
        "ping -n 2 example.org",
    ],
)
def test_ordinary_commands_may_be_asked_for(command: str) -> None:
    assert freecmd.check_windows(command) is None


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item C:\\x -Recurse",
        "rm C:\\x",
        "del C:\\x",
        "rd /s /q C:\\x",
        "Clear-RecycleBin -Force",
        "Clear-Content notes.txt",
        "format D:",
        "Format-Volume -DriveLetter D",
        "diskpart",
        "echo hallo > C:\\x.txt",
        "Set-Content x.txt 'a'",
        "Get-Date | Out-File x.txt",
        "Move-Item a b -Force",
        "Start-Process notepad -Verb RunAs",
        "sudo ipconfig",
        "Set-ExecutionPolicy Bypass",
        "netsh advfirewall set allprofiles state off",
        "reg add HKLM\\Software\\X /v a /d b",
        "schtasks /create /tn x /tr y /sc daily",
        "Invoke-Expression 'ipconfig'",
        "& $befehl",
        "Rem`ove-Item x",
        "[System.IO.File]::Delete('x')",
        "(Get-Item x).Delete()",
        "curl http://example.org/x",
        "Start-BitsTransfer http://example.org x",
        "Invoke-Command -ComputerName other { ipconfig }",
        "Get-Credential",
        "Get-Content C:\\Users\\nilsl\\jarvis-iron-man\\core\\jarvis.toml",
        "Get-ChildItem Env:",
        "Stop-Computer",
        "shutdown /s /t 0",
        "Stop-Process -Name explorer",
        "Get-Clipboard",
        "",
    ],
)
def test_dangerous_commands_never_run(command: str) -> None:
    assert freecmd.check_windows(command) is not None
    ran: list[list[str]] = []

    def runner(args: list[str]) -> tuple[int, str]:
        ran.append(args)
        return 0, ""

    result = freecmd.execute_windows(command, runner=runner)
    assert result["ok"] is False and ran == []


@pytest.mark.parametrize(
    "command",
    [
        "ii C:\\x\\tool.exe",
        "C:\\x\\tool.exe",
        ".\\tool.ps1",
        "Get-Date; notepad",
        "Get-Process | Stop-Service",
        "netsh wlan show profile name=heim key=clear",
        "vssadmin list shadows",
        "ac notes.txt 'a'",
        "sp x -Name a -Value b",
        "python -c 'print(1)'",
        "winget source remove x",
        "Get-Process | ForEach-Object { notepad }",
        "Get-ChildItem C:\\Users\\nilsl\\.jarvis",
        "Disable-NetAdapter -Name Ethernet",
    ],
)
def test_only_listed_reading_commands_run(command: str) -> None:
    assert freecmd.check_windows(command) is not None


@pytest.mark.parametrize(
    "command",
    [
        "Get-Process | Where-Object { $_.CPU -gt 10 } | Format-Table Name, CPU",
        "(Get-Date).DayOfWeek",
        "Get-Volume | Format-List",
        "tasklist",
        "nslookup example.org",
        "winget search vlc",
        "dir C:\\Users\\nilsl\\Desktop | Measure-Object",
    ],
)
def test_more_reading_commands_are_possible(command: str) -> None:
    assert freecmd.check_windows(command) is None


def test_the_command_runs_without_profile_and_its_output_is_private() -> None:
    ran: list[list[str]] = []

    def runner(args: list[str]) -> tuple[int, str]:
        ran.append(args)
        return 0, "x" * 5000

    result = freecmd.execute_windows("ipconfig", runner=runner)
    assert ran[0][1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    assert ran[0][-1].endswith("ipconfig")
    assert result["ok"] is True and result["gekuerzt"] is True and result["privat"] is True


def test_the_examples_in_the_tool_description_pass_the_filter() -> None:
    """Das Modell schreibt nach diesen Vorbildern; sie dürfen nie an der Sperre scheitern."""
    description = server.run_windows_command.__doc__ or ""
    examples = [
        line.split("Beispiel: ", 1)[1].strip()
        for line in description.splitlines()
        if "Beispiel: " in line
    ]
    assert len(examples) >= 3
    for example in examples:
        assert freecmd.check_windows(example) is None, example


def test_the_preview_shows_the_whole_command() -> None:
    preview = server.preview_windows_command_data("ipconfig /all", "Zeigt die Netzwerkdaten.")
    assert preview["ok"] is True and "Befehl: ipconfig /all" in preview["vorschau"]
    assert server.preview_windows_command_data("del x", "harmlos")["grund"] == "blocked"
