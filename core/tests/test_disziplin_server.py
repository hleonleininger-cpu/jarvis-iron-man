"""Disziplin-Server (M6.12): nur lesend, Fehler ohne Geheimnisse."""

import json
import urllib.error

import pytest

from mcp_servers.disziplin import server


def _access(monkeypatch: pytest.MonkeyPatch, url: str = "https://x.supabase.co/f") -> None:
    monkeypatch.setattr(server, "load_access", lambda: (url, "geheim"))


def test_returns_data_with_source(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    seen: list[tuple[str, str]] = []

    def fetch(url: str, secret: str) -> bytes:
        seen.append((url, secret))
        return json.dumps({"heute": "2026-12-09", "serie": {"punkte": 3}}).encode()

    result = server.today_data(fetch)
    assert result["ok"] is True and result["quelle"].startswith("Disziplin-App")
    assert result["serie"] == {"punkte": 3} and seen == [("https://x.supabase.co/f", "geheim")]


def test_missing_setup_and_bad_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "load_access", lambda: None)
    assert server.today_data()["grund"] == "not_configured"
    _access(monkeypatch, "http://x")
    assert server.today_data()["grund"] == "invalid_input"


def test_errors_never_contain_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)

    def forbidden(url: str, secret: str) -> bytes:
        raise urllib.error.HTTPError(url, 403, "no", {}, None)  # type: ignore[arg-type]

    def down(url: str, secret: str) -> bytes:
        raise OSError("geheim")

    denied = server.today_data(forbidden)
    assert denied["grund"] == "forbidden" and "geheim" not in json.dumps(denied)
    unreachable = server.today_data(down)
    assert unreachable["grund"] == "unreachable" and "geheim" not in json.dumps(unreachable)
