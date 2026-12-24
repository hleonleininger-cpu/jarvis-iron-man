"""M17.7: das Fenster des eigenen Zeigers am Mac."""

import shutil
import struct
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest

from mcp_servers.input import mac
from mcp_servers.input.mac_pointer import PointerWindow
from mcp_servers.input.pointer import SIZE, Pointer, picture


def _recorder(tmp_path: Path) -> tuple[Path, Path]:
    """Statt des Fensters: schreibt mit, was ankommt."""
    out, program = tmp_path / "gesehen", tmp_path / "zeiger"
    program.write_text(f'#!/bin/sh\necho "$1" > {out}.arg\ncat > {out}\n', encoding="utf-8")
    program.chmod(0o755)
    return program, out


@pytest.mark.skipif(sys.platform == "win32", reason="braucht eine Shell")
def test_the_same_picture_is_sent_only_once(tmp_path: Path) -> None:
    program, out = _recorder(tmp_path)
    window = PointerWindow(lambda: program)
    window.draw(10, 20, picture(), 255)
    window.draw(-5, 21, picture(), 128)
    window.draw(11, 22, picture(0.5), 255)
    window.close()
    seen = out.read_bytes()
    size = SIZE * SIZE * 4
    assert struct.unpack("<4i", seen[:16]) == (10, 20, 255, size)
    assert seen[16 : 16 + size] == picture()
    rest = seen[16 + size :]
    assert struct.unpack("<4i", rest[:16]) == (-5, 21, 128, 0)
    assert struct.unpack("<4i", rest[16:32]) == (11, 22, 255, size)
    assert rest[32:] == picture(0.5)
    assert out.with_suffix(".arg").read_text().strip() == str(SIZE)


@pytest.mark.skipif(sys.platform == "win32", reason="braucht eine Shell")
def test_a_missing_helper_never_holds_up_the_pilot(tmp_path: Path) -> None:
    pointer = Pointer(lambda: PointerWindow(lambda: tmp_path / "fehlt"), lambda: (0, 0))
    started = time.monotonic()
    pointer.show(5, 5)
    pointer.show(6, 6)
    pointer.hide()
    assert time.monotonic() - started < 1


def test_the_mac_adapter_has_a_pointer() -> None:
    assert isinstance(mac.MacInput(api=object()).pointer, Pointer)


# ------------------------------------------------------------------ echtes Fenster
@pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("xcrun") is None, reason="nur am Mac mit Übersetzer"
)
def test_the_real_window_takes_no_clicks_and_no_focus() -> None:
    """Mit Deckkraft 1 von 255: Master sieht davon nichts."""
    if _locked():
        pytest.skip("Mac gesperrt: Fenster sind dann kleiner, und nichts kommt nach vorne")
    from mcp_servers.input.macapi import MacApi

    api = MacApi()
    under = api.window_pid_at(400, 400)
    place = (400 - SIZE // 2, 400 - SIZE // 2, SIZE, SIZE)
    # Wie der Pilot: das erste Bild sofort nach dem Start. Mit einer Pause davor bleibt ein Programm
    # hinten, das macOS sonst nach vorne holt (so am 24.12. zuerst übersehen).
    with closing(PointerWindow()) as window:
        window.draw(400, 400, picture(), 1)
        deadline = time.monotonic() + 5
        shown: list[tuple[int, tuple[int, int, int, int]]] = []
        # macOS lässt ein neues Fenster etwa 10 ms lang auf seine Größe wachsen.
        while place not in [bounds for _, bounds in shown] and time.monotonic() < deadline:
            time.sleep(0.05)
            shown = _windows_of(window.process.pid)
        assert [bounds for _, bounds in shown] == [place]
        layer = shown[0][0]
        assert layer > 0, "der Zeiger ist kein Fenster für den Piloten"
        # Nach vorne holt macOS ein Programm erst kurz nach dem Start: mehrmals nachsehen.
        assert str(window.process.pid) not in {_front_app() for _ in range(8)}
        assert api.window_pid_at(400, 400) == under, "der Pilot träfe sonst den eigenen Zeiger"


def _locked() -> bool:
    script = """
ObjC.import('CoreGraphics'); ObjC.import('AppKit');
const now = ObjC.deepUnwrap(ObjC.castRefToObject($.CGSessionCopyCurrentDictionary()));
const front = $.NSWorkspace.sharedWorkspace.frontmostApplication;
const login = front.isNil() || ObjC.unwrap(front.bundleIdentifier) === 'com.apple.loginwindow';
String(login || Boolean(now && now.CGSSessionScreenIsLocked))"""
    return _osascript(script).strip() == "true"


def _front_app() -> str:
    script = "ObjC.import('AppKit'); $.NSWorkspace.sharedWorkspace.frontmostApplication"
    return _osascript(f"{script}.processIdentifier").strip()


def _osascript(script: str) -> str:
    return subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
        capture_output=True, text=True, timeout=20, check=True,
    ).stdout  # fmt: skip


def _windows_of(pid: int) -> list[tuple[int, tuple[int, int, int, int]]]:
    script = f"""
ObjC.import('CoreGraphics');
const all = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1, 0)));
all.filter(w => w.kCGWindowOwnerPID === {pid}).map(w => {{ const b = w.kCGWindowBounds;
  return [w.kCGWindowLayer, b.X, b.Y, b.Width, b.Height].join(' ') }}).join('\\n')"""
    lines = _osascript(script).splitlines()
    rows = [[int(float(n)) for n in line.split()] for line in lines if line]
    return [(r[0], (r[1], r[2], r[3], r[4])) for r in rows]
