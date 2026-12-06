"""M8.1 Web-Oberfläche als App auf dem Home-Bildschirm (PWA)."""

import json
import re
import struct

from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.api import create_app
from jarvis_core.config import Settings


def _client(settings: Settings) -> TestClient:
    return TestClient(
        create_app(settings, TestModel(custom_output_text="Hallo"), "test"),
        base_url=f"http://{settings.host}",
    )


def _png_size(data: bytes) -> tuple[int, int]:
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])  # type: ignore[return-value]


def test_manifest_is_valid_and_icons_exist(settings: Settings) -> None:
    client = _client(settings)
    response = client.get("/manifest.webmanifest")
    assert response.headers["content-type"].startswith("application/manifest+json")
    manifest = json.loads(response.text)
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    assert manifest["name"] == "JARVIS" and manifest["lang"] == "de"
    for icon in manifest["icons"]:
        size = int(icon["sizes"].split("x")[0])
        assert _png_size(client.get(icon["src"]).content) == (size, size)
    assert {i["sizes"] for i in manifest["icons"]} >= {"192x192", "512x512"}


def test_touch_icon_and_index_link_everything(settings: Settings) -> None:
    client = _client(settings)
    assert _png_size(client.get("/apple-touch-icon.png").content) == (180, 180)
    html = client.get("/").text
    assert 'rel="manifest" href="/manifest.webmanifest"' in html
    assert 'rel="apple-touch-icon" href="/apple-touch-icon.png"' in html
    assert 'name="apple-mobile-web-app-capable" content="yes"' in html
    assert re.search(r'name="theme-color"', html)
    assert "manifest-src 'self'" in client.get("/").headers["content-security-policy"]


def test_manifest_and_icons_need_no_token_but_api_does(settings: Settings) -> None:
    client = TestClient(
        create_app(settings, TestModel(), "test", api_token="geheim"),
        base_url=f"http://{settings.host}",
    )
    assert client.get("/manifest.webmanifest").status_code == 200  # Safari sendet kein Token
    assert client.get("/icon-192.png").status_code == 200
    assert client.get("/v1/tiles").status_code == 401
