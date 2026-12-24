# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Umsetzung der Schnittstelle (M4.1): reines ctypes (Win32), psutil und die Windows-
eigenen Programme shutdown.exe, rundll32.exe und PowerShell. Keine zusätzlichen Pakete.

Wird nur unter Windows geladen. Linux-Tests prüfen die Logik mit einer Attrappe; die echte
Wirkung prüft Master am PC (docs/ANLEITUNG-TEST.md, T7).
"""

import contextlib
import ctypes
import os
import re
import subprocess
import time
from collections.abc import Callable
from ctypes import wintypes
from datetime import datetime
from typing import Any

import psutil

from mcp_servers.pc.adapter import (
    Media,
    PcError,
    Position,
    Power,
    StartEntry,
    Volume,
    parse_start_menu,
)

_user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]

WM_CLOSE = 0x0010
SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
MONITOR_DEFAULTTONEAREST = 2
KEYEVENTF_KEYUP = 0x0002
VK_VOLUME = {"stumm": 0xAD, "leiser": 0xAE, "lauter": 0xAF}
VK_MEDIA = {"weiter": 0xB0, "zurueck": 0xB1, "stopp": 0xB2, "start_pause": 0xB3}
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: kein schwarzes Fenster für PowerShell und shutdown

# Startmenü als JSON: Verknüpfungen (Ziel über WScript.Shell) und Store-Apps (App-Kennung mit "!").
# Nur Lesen; nichts wird gestartet. Ausgabe in UTF-8, damit Umlaute in Namen ankommen.
START_MENU_SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sh = New-Object -ComObject WScript.Shell
$out = New-Object System.Collections.ArrayList
$dirs = @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs",
          "$env:APPDATA\Microsoft\Windows\Start Menu\Programs")
foreach ($d in $dirs) {
  if (Test-Path $d) {
    $links = Get-ChildItem -LiteralPath $d -Recurse -Filter *.lnk -ErrorAction SilentlyContinue
    $links | ForEach-Object {
      $t = ""
      try { $t = $sh.CreateShortcut($_.FullName).TargetPath } catch {}
      [void]$out.Add(@{ n = $_.BaseName; p = $_.FullName; t = $t })
    }
  }
}
try {
  Get-StartApps -ErrorAction Stop | Where-Object { $_.AppID -like "*!*" } | ForEach-Object {
    [void]$out.Add(@{ n = $_.Name; p = "shell:AppsFolder\" + $_.AppID; t = $_.AppID })
  }
} catch {}
ConvertTo-Json -InputObject @($out) -Compress
"""

# Wecken (M4.11): eine Aufgabe im Aufgabenplaner unter dem eigenen Konto (keine Adminrechte nötig),
# die den PC aus dem Energiesparen holt (WakeToRun) und sich beim Ausführen selbst löscht.
# Läuft sie wegen eines ausgeschalteten PCs nicht, holt Windows das beim Start nach und räumt auf.
# Exit 5: Zugriff verweigert (Richtlinie oder Adminrechte). Ohne doppelte Anführungszeichen, weil
# Windows sie in der Befehlszeile für -Command anders maskiert.
WAKE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  $a = New-ScheduledTaskAction -Execute 'schtasks.exe' -Argument '/Delete /TN \JARVIS\Wecken /F'
  $t = New-ScheduledTaskTrigger -Once -At ([datetime]::ParseExact('{when}', 's', $null))
  $s = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries
  Register-ScheduledTask -TaskName 'Wecken' -TaskPath '\JARVIS\' -Action $a -Trigger $t `
    -Settings $s -Description 'JARVIS: PC wecken (loescht sich selbst)' -Force | Out-Null
} catch {
  $denied = $_.CategoryInfo.Category -eq 'PermissionDenied'
  if ($denied -or $_.Exception.HResult -eq -2147024891) { exit 5 }
  exit 1
}
"""
CANCEL_WAKE_SCRIPT = r"""
$task = Get-ScheduledTask -TaskPath '\JARVIS\' -TaskName 'Wecken' -ErrorAction SilentlyContinue
if (-not $task) { exit 3 }
try { Unregister-ScheduledTask -InputObject $task -Confirm:$false -ErrorAction Stop }
catch { exit 1 }
"""

_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _setup() -> None:
    """Typen der Win32-Funktionen festlegen (sonst schneidet ctypes 64-Bit-Zeiger ab)."""
    _user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.MonitorFromWindow.restype = wintypes.HANDLE
    _user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.UINT,
    ]  # fmt: skip
    _user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    _user32.SetClipboardData.restype = wintypes.HANDLE
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]


_setup()


def _processes(exe: str) -> list[psutil.Process]:
    wanted = exe.casefold()
    found: list[psutil.Process] = []
    for proc in psutil.process_iter(["name"]):
        name = proc.info.get("name") or ""
        if name.casefold() == wanted:
            found.append(proc)
    return found


def _code(args: list[str], what: str, timeout: float = 15.0) -> tuple[int, bytes]:
    try:
        result = subprocess.run(
            args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        raise PcError(f"{what} hat nicht geklappt.") from None
    return result.returncode, result.stdout


# Windows kennt je Programm eine Medien-Sitzung. Nur die eines Browsers wird angesprochen: die
# Medientaste träfe den zuletzt aktiven Player und startete so auch mal Spotify (22.12. gesehen).
VIDEO_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$mc = 'Windows.Media.Control'
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, $mc, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Op($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $null = $t.Wait(5000); $t.Result }
$manager = Wait-Op ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$browser = $manager.GetSessions() | Where-Object { $_.SourceAppUserModelId -match 'chrome|msedge|firefox|brave|opera' } | Select-Object -First 1
if (-not $browser) { 'keins'; exit 0 }
if (Wait-Op ($browser.ACTION()) ([bool])) { 'ok' } else { 'abgelehnt' }
"""  # noqa: E501


def _run(args: list[str], what: str, timeout: float = 15.0) -> bytes:
    code, out = _code(args, what, timeout)
    if code != 0:
        raise PcError(f"{what} hat nicht geklappt (Code {code}).")
    return out


def _powershell(script: str) -> list[str]:
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]


class WindowsAdapter:
    def start_menu(self) -> list[StartEntry]:
        raw = _run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", START_MENU_SCRIPT],
            "Startmenü lesen",
            timeout=30.0,
        )
        return parse_start_menu(raw)

    def running(self, exe: str) -> int:
        return len(_processes(exe))

    def launch(self, target: str) -> None:
        try:
            if os.path.isfile(target) or re.match(r"[a-z][a-z0-9+.-]+:", target, re.IGNORECASE):
                # Über den Explorer: sonst beendet der Job des Servers das Programm gleich wieder.
                opener = subprocess.Popen(["explorer.exe", target])  # noqa: S603, S607
                # Erst wenn der Explorer fertig ist, hat er den Start übergeben. Endet der Server
                # vorher, stirbt er mit und die App kommt nie (22.12. live gesehen).
                with contextlib.suppress(subprocess.TimeoutExpired):
                    opener.wait(timeout=10)
            else:  # bloßer Programmname: nur Windows selbst findet ihn
                os.startfile(target)  # type: ignore[attr-defined]  # wie ein Doppelklick
        except OSError:
            raise PcError(
                "Das Programm wurde nicht gefunden. Pfad in jarvis.toml prüfen."
            ) from None

    def close(self, exe: str) -> int:
        pids = {proc.pid for proc in _processes(exe)}
        if not pids:
            return 0
        windows: list[int] = []

        def collect(hwnd: int, _param: int) -> bool:
            pid = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids and _user32.IsWindowVisible(hwnd):
                windows.append(hwnd)
            return True

        _user32.EnumWindows(_ENUM_PROC(collect), 0)
        for hwnd in windows:  # wie ein Klick auf X: die App darf "Speichern?" fragen
            _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return len(windows)

    def kill(self, exe: str) -> int:
        procs = _processes(exe)
        for proc in procs:
            try:
                proc.terminate()
            except psutil.Error:
                continue
        return len(procs)

    def arrange(self, position: Position) -> None:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            raise PcError("Es ist kein Fenster im Vordergrund.")
        if position == "maximieren":
            _user32.ShowWindow(hwnd, SW_MAXIMIZE)
            return
        if position == "minimieren":
            _user32.ShowWindow(hwnd, SW_MINIMIZE)
            return
        _user32.ShowWindow(hwnd, SW_RESTORE)
        if position == "wiederherstellen":
            return
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(_MonitorInfo)
        monitor = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor or not _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            raise PcError("Der Bildschirm des Fensters ließ sich nicht bestimmen.")
        work = info.rcWork  # ohne Taskleiste
        width = (work.right - work.left) // 2
        left = work.left if position == "links" else work.left + width
        flags = SWP_NOZORDER | SWP_NOACTIVATE
        if not _user32.SetWindowPos(
            hwnd, None, left, work.top, width, work.bottom - work.top, flags
        ):
            raise PcError("Das Fenster ließ sich nicht verschieben (eventuell ein Admin-Fenster).")

    def volume(self, action: Volume, steps: int) -> None:
        if action in ("an", "aus"):
            self._endpoint(lambda speakers: speakers.SetMute(int(action == "aus"), None))
            return
        key = VK_VOLUME[action]
        for _ in range(1 if action == "stumm" else steps):
            _user32.keybd_event(key, 0, 0, 0)
            _user32.keybd_event(key, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.01)

    def media(self, action: Media) -> None:
        if action in ("video_stopp", "video_weiter"):
            self._video("TryPauseAsync" if action == "video_stopp" else "TryPlayAsync")
            return
        key = VK_MEDIA[action]
        _user32.keybd_event(key, 0, 0, 0)
        _user32.keybd_event(key, 0, KEYEVENTF_KEYUP, 0)

    def _video(self, method: str) -> None:
        script = VIDEO_SCRIPT.replace("ACTION", method)
        said = _run(_powershell(script), "Video steuern").decode("utf-8", "replace").strip()
        if said == "keins":
            raise PcError("Im Browser läuft gerade kein Video, das ich steuern kann.")
        if said != "ok":
            raise PcError("Das Video hat nicht reagiert.")

    def set_volume_percent(self, percent: int) -> None:
        def change(speakers: Any) -> None:
            speakers.SetMute(0, None)
            speakers.SetMasterVolumeLevelScalar(percent / 100, None)

        self._endpoint(change)

    def _endpoint(self, change: Callable[[Any], object]) -> None:
        """Hauptlautstärke des Standard-Ausgabegeräts ändern."""
        try:
            import comtypes  # Teil von pycaw; nur unter Windows installiert
            from pycaw.pycaw import AudioUtilities
        except ImportError:
            raise PcError("Für genaue Lautstärke fehlt pycaw: im Ordner core `uv sync`.") from None
        # Werkzeuge laufen in eigenen Threads: COM dort einschalten (mehrfach ist erlaubt). Kein
        # CoUninitialize, solange pycaw-Objekte leben könnten.
        comtypes.CoInitialize()
        try:
            speakers = AudioUtilities.GetSpeakers()
            if speakers is None:  # pycaw: kein Standard-Ausgabegerät
                raise OSError
            change(speakers.EndpointVolume)
        except Exception:  # COMError ist kein OSError
            raise PcError("Die Lautstärke ließ sich nicht setzen (kein Ausgabegerät?).") from None

    def brightness(self, percent: int) -> None:
        script = (
            "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
            "-ErrorAction SilentlyContinue; if (-not $m) { exit 3 }; "
            "$m | Invoke-CimMethod -MethodName WmiSetBrightness "
            f"-Arguments @{{Timeout=1; Brightness={int(percent)}}} | Out-Null"
        )
        try:
            _run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                "Helligkeit",
            )
        except PcError:
            raise PcError(
                "Die Helligkeit lässt sich nur bei eingebauten Bildschirmen (Laptop) einstellen. "
                "Bei einem Monitor am Desktop-PC geht das über dessen Tasten."
            ) from None

    def set_clipboard(self, text: str) -> None:
        data = text.encode("utf-16-le") + b"\x00\x00"
        for _ in range(10):  # eine andere App hält die Zwischenablage oft kurz offen
            if _user32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            raise PcError("Die Zwischenablage ist gerade belegt. Bitte gleich noch einmal.")
        try:
            _user32.EmptyClipboard()
            handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                raise PcError("Kein Speicher für die Zwischenablage.")
            pointer = _kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, data, len(data))
            _kernel32.GlobalUnlock(handle)
            if not _user32.SetClipboardData(CF_UNICODETEXT, handle):
                _kernel32.GlobalFree(handle)  # gehört sonst niemandem
                raise PcError("Die Zwischenablage ließ sich nicht setzen.")
        finally:
            _user32.CloseClipboard()

    def lock(self) -> None:
        if not _user32.LockWorkStation():
            raise PcError("Der PC ließ sich nicht sperren.")

    def power(self, action: Power, seconds: int) -> None:
        if action == "ruhezustand":
            # Energiesparen (bei eingeschaltetem Ruhezustand von Windows: Ruhezustand).
            _run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"], "Energiesparen")
            return
        flag = "/s" if action == "herunterfahren" else "/r"
        _run(["shutdown.exe", flag, "/t", str(int(seconds))], "Herunterfahren")

    def cancel_shutdown(self) -> None:
        _run(["shutdown.exe", "/a"], "Abbrechen des Herunterfahrens")

    def set_wake(self, when: datetime) -> None:
        script = WAKE_SCRIPT.replace("{when}", when.strftime("%Y-%m-%dT%H:%M:%S"))
        code, _ = _code(_powershell(script), "Wecken", timeout=30.0)
        if code == 5:
            raise PcError(
                "Windows lässt mich keine Weckaufgabe anlegen (dafür wären Adminrechte nötig). "
                "Ich habe nichts geändert."
            )
        if code != 0:
            raise PcError(f"Die Weckaufgabe ließ sich nicht anlegen (Code {code}).")

    def cancel_wake(self) -> bool:
        code, _ = _code(_powershell(CANCEL_WAKE_SCRIPT), "Wecken abbrechen", timeout=30.0)
        if code == 3:
            return False
        if code != 0:
            raise PcError(f"Die Weckaufgabe ließ sich nicht löschen (Code {code}).")
        return True
