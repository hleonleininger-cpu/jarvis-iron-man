"""Safari-Seiten, Kurzbefehle und Mitteilungen am Mac (M15.4) mit Attrappe."""

import pytest

from mcp_servers.pc import macextras
from mcp_servers.pc.adapter import PcError


class Mac:
    def __init__(self, shortcuts: str = "Licht aus\nAbendroutine\nMit PayPal bezahlen\n") -> None:
        self.shortcuts = shortcuts
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append(args)
        return self.shortcuts.strip() if args[1:] == ["list"] else ""

    @property
    def changes(self) -> list[list[str]]:
        return [c for c in self.calls if c[1:] != ["list"]]


def test_open_page_passes_address_as_one_argument() -> None:
    mac = Mac()
    assert macextras.open_page("https://example.org/a?b=1&c=$(x)", mac)["ok"]
    assert mac.calls == [["/usr/bin/open", "-a", "Safari", "https://example.org/a?b=1&c=$(x)"]]


@pytest.mark.parametrize(
    "address",
    ["file:///etc/passwd", "javascript:alert(1)", "-a Terminal", "https://u:p@example.org", ""],
)
def test_open_page_refuses_other_addresses(address: str) -> None:
    mac = Mac()
    assert not macextras.open_page(address, mac)["ok"]
    assert not macextras.preview_page(address)["ok"]
    assert mac.calls == []


def test_shortcut_runs_only_by_exact_name() -> None:
    mac = Mac()
    assert "Licht aus" in macextras.preview_shortcut("licht aus", mac)["vorschau"]
    assert mac.changes == []
    assert macextras.run_shortcut("licht aus", mac)["ok"]
    assert mac.changes == [["/usr/bin/shortcuts", "run", "Licht aus"]]


@pytest.mark.parametrize("name", ["Licht", "Mit PayPal bezahlen", "-h", ""])
def test_shortcut_refused(name: str) -> None:
    mac = Mac("Licht aus\nMit PayPal bezahlen\n-h\n")
    assert not macextras.run_shortcut(name, mac)["ok"]
    assert mac.changes == []


def test_notification_text_is_an_argument() -> None:
    mac = Mac()
    assert macextras.notify('-5 Grad "draußen"', mac)["ok"]
    assert mac.calls[0][-2:] == ["--", '-5 Grad "draußen"']


def test_failure_is_reported_honestly() -> None:
    def broken(args: list[str], stdin: str | None = None) -> str:
        raise PcError("kaputt")

    assert macextras.list_shortcuts(broken) == {
        "ok": False,
        "fehler": "kaputt",
        "grund": "os_error",
    }


@pytest.mark.skipif(macextras.sys.platform == "darwin", reason="nur außerhalb des Macs")
def test_not_on_windows() -> None:
    assert macextras.open_page("https://example.org")["grund"] == "not_supported"
    assert macextras.run_shortcut("Licht aus")["grund"] == "not_supported"
    assert macextras.notify("Hallo")["grund"] == "not_supported"
