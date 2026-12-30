"""Die Klatsch-Geste sagt dem HUD, dass es die Kern-Ansicht zeigen und anfliegen soll."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.api import create_app, hud
from jarvis_core.config import Settings
from jarvis_core.hardware import geste
from jarvis_voice import klatschstart
from mcp_servers.pcnode import server


@pytest.fixture(autouse=True)
def marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / ".jarvis" / "geste"
    monkeypatch.setattr(geste, "MARKER", path)
    monkeypatch.setattr(hud, "start_hud", lambda: "gezeigt")
    return path


@pytest.mark.parametrize(("query", "marked"), [("", False), ("?geste=true", True)])
def test_only_the_gesture_marks_the_hud(
    tmp_path: Path, marker: Path, query: str, marked: bool
) -> None:
    app = create_app(Settings(data_dir=tmp_path), TestModel(call_tools=[]), "test")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as client:
        assert client.post(f"/v1/hud/open{query}").status_code == 200
    assert marker.exists() is marked


def test_opening_the_mac_hud_leaves_the_mark(
    tmp_path: Path, marker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[bool] = []
    monkeypatch.setattr(klatschstart, "APP", tmp_path)

    def run(command: list[str]) -> None:
        ran.append(marker.exists())

    monkeypatch.setattr(klatschstart, "_run", run)
    klatschstart._show_hud()  # pyright: ignore[reportPrivateUsage]
    assert ran == [True]  # die Marke liegt, bevor die App nach vorn kommt


@pytest.mark.parametrize(("flag", "path"), [(False, "/v1/hud/open"), (True, "?geste=true")])
def test_the_pc_node_says_when_it_is_the_gesture(
    monkeypatch: pytest.MonkeyPatch, flag: bool, path: str
) -> None:
    seen: list[str] = []

    def send(method: str, url: str, token: str, body: Any, timeout: float) -> bytes:
        seen.append(url)
        return b'{"status": "ok", "hud": "gezeigt"}'

    monkeypatch.setattr(server, "load_access", lambda: ("http://pc.beispiel.ts.net", "geheim"))
    server.hud_data(send, geste=flag)
    assert seen[0].endswith(path)
