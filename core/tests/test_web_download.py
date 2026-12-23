"""Datei laden (M16.4): Adressschutz, Größenlimit, keine Programme, nie überschreiben."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_servers.web import netguard, server


@pytest.fixture(autouse=True)
def fresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    server.configure(downloads=tmp_path / "laden")

    def fake(url: str, limit: int) -> bytes:
        return b"inhalt"

    monkeypatch.setattr(server, "downloader", fake)
    yield
    server.configure()


def test_download_saves_once(tmp_path: Path) -> None:
    preview = server.preview_download_data("https://example.org/pfad/Plan%20A.pdf")
    assert "Plan A.pdf" in preview["vorschau"]
    assert not (tmp_path / "laden").exists()
    result = server.download_data("https://example.org/pfad/Plan%20A.pdf")
    assert result["ok"]
    assert Path(result["datei"]).read_bytes() == b"inhalt"
    assert server.download_data("https://example.org/pfad/Plan%20A.pdf")["grund"] == "exists"


@pytest.mark.parametrize(
    ("address", "name"),
    [
        ("https://example.org/setup.exe", ""),
        ("https://example.org/a.pdf", "b.ps1"),
        ("https://example.org/", ""),
        ("https://example.org/con.txt", ""),
        ("file:///C:/a.pdf", ""),
    ],
)
def test_download_refused(address: str, name: str, tmp_path: Path) -> None:
    assert not server.download_data(address, name)["ok"]
    assert not (tmp_path / "laden").exists()


def test_name_cannot_leave_folder(tmp_path: Path) -> None:
    result = server.download_data("https://example.org/x", "../../weg.pdf")
    assert Path(result["datei"]).parent == tmp_path / "laden"


def test_not_configured() -> None:
    server.configure()
    assert server.download_data("https://example.org/a.pdf")["grund"] == "not_configured"


def _opener(body: bytes) -> netguard.Opener:
    def open_(
        scheme: str, host: str, port: int, ip: str, path: str
    ) -> tuple[int, dict[str, str], bytes]:
        return 200, {"content-type": "application/octet-stream"}, body

    return open_


def test_netguard_download_limit_and_address_check() -> None:
    def public(host: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    assert netguard.download("https://example.org/a.zip", 3, public, _opener(b"abc")) == b"abc"
    with pytest.raises(netguard.NetError, match="größer"):
        netguard.download("https://example.org/a.zip", 3, public, _opener(b"abcd"))
    with pytest.raises(netguard.NetError):
        netguard.download("https://10.0.0.1/a.zip", 3, public, _opener(b"abc"))
