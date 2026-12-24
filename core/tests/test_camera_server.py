"""M17.10: Kamera-Fragen am Mac. Kein echtes Foto und kein Modell in den Tests."""

import asyncio
import sys
from pathlib import Path
from typing import Any

import httpx2
import pytest

from mcp_servers.camera import mac, server
from mcp_servers.screen import vision

JPEG = b"\xff\xd8\xff\xe0 bild \xff\xd9"

needs_sh = pytest.mark.skipif(sys.platform == "win32", reason="Mac-Test: braucht /bin/sh")


class Camera:
    def __init__(self) -> None:
        self.shots = 0

    def __call__(self) -> bytes:
        self.shots += 1
        return JPEG


@pytest.fixture
def camera(monkeypatch: pytest.MonkeyPatch) -> Camera:
    shot = Camera()
    monkeypatch.setattr(server, "_is_mac", lambda: True)
    monkeypatch.setattr(mac, "take_photo", shot)
    server.configure(model="qwen3.5:4b", ollama=server.DEFAULT_OLLAMA)
    return shot


def answer_with(monkeypatch: pytest.MonkeyPatch, text: str) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def describe(image: bytes, question: str, url: str, model: str, **more: Any) -> str:
        calls.append({"image": image, "question": question, "url": url, "model": model, **more})
        return text

    monkeypatch.setattr(vision, "describe", describe)
    return calls


def look(frage: str = "") -> dict[str, Any]:
    return asyncio.run(server.look_data(frage))


def test_one_photo_is_taken_described_locally_and_marked_private(
    monkeypatch: pytest.MonkeyPatch, camera: Camera
) -> None:
    calls = answer_with(monkeypatch, "Eine Tasse auf dem Tisch.")

    result = look("Was halte ich in der Hand?")

    assert result == {"ok": True, "privat": True, "antwort": "Eine Tasse auf dem Tisch."}
    assert camera.shots == 1
    [call] = calls
    assert call["image"] == JPEG
    assert call["question"] == "Was halte ich in der Hand?"
    assert call["instructions"] == server.INSTRUCTIONS


def test_without_a_question_it_asks_what_is_on_the_photo(
    monkeypatch: pytest.MonkeyPatch, camera: Camera
) -> None:
    calls = answer_with(monkeypatch, "Ein Zimmer.")

    look("  ")

    assert calls[0]["question"] == server.QUESTION


def test_without_a_local_image_model_no_photo_is_taken(camera: Camera) -> None:
    server.configure(model=None, ollama=server.DEFAULT_OLLAMA)

    result = look()

    assert result["ok"] is False
    assert camera.shots == 0


def test_a_model_elsewhere_means_no_photo(camera: Camera) -> None:
    server.configure(model="qwen3.5:4b", ollama="http://192.168.1.20:11434")

    result = look()

    assert result["ok"] is False
    assert camera.shots == 0


def test_camera_and_model_failures_are_reported(
    monkeypatch: pytest.MonkeyPatch, camera: Camera
) -> None:
    def denied() -> bytes:
        raise mac.CameraError(mac.DENIED)

    monkeypatch.setattr(mac, "take_photo", denied)

    assert look() == {"ok": False, "fehler": mac.DENIED, "grund": "os_error"}


def test_other_systems_take_no_photo(monkeypatch: pytest.MonkeyPatch, camera: Camera) -> None:
    monkeypatch.setattr(server, "_is_mac", lambda: False)

    assert look()["grund"] == "unsupported"
    assert camera.shots == 0


def test_tools_are_the_photo_and_its_question_for_confirmation() -> None:
    tools = asyncio.run(server.mcp.list_tools())

    assert sorted(tool.name for tool in tools) == [
        "look_at_camera",
        "preview_look_at_camera",
        "preview_scan_document",
        "scan_document",
    ]
    preview = server.preview_look_at_camera("Was ist das?")
    assert preview["ok"] is True
    assert preview["frage"] == "Aufnehmen?"
    assert "Was ist das?" in preview["vorschau"]
    assert "nichts wird gespeichert" in preview["vorschau"]


def test_screen_vision_takes_other_instructions() -> None:
    seen: list[str] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.content.decode())
        return httpx2.Response(200, json={"message": {"content": "ok"}})

    asyncio.run(
        vision.describe(
            b"x",
            "",
            "http://127.0.0.1:11434",
            "m",
            transport=httpx2.MockTransport(reply),
            instructions="Nur das Kamerabild.",
        )
    )

    assert "Nur das Kamerabild." in seen[0]
    assert "Computerbildschirm" not in seen[0]


def helper(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "kamera"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    return script


@needs_sh
def test_photo_comes_from_the_helper_output_not_from_a_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    program = helper(tmp_path, "printf '\\377\\330bild'; exec 1>&-; sleep 5")
    monkeypatch.setattr(mac, "helper_program", lambda: program)

    photo = mac.take_photo()  # wartet nicht, bis das Vorschaufenster wieder zu ist

    assert photo == b"\xff\xd8bild"


@needs_sh
@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("exit 3", mac.DENIED),
        ("echo Geheimnis >&2; exit 1", mac.FAILED),
        ("exit 0", mac.FAILED),
    ],
)
def test_helper_failures_carry_no_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str, message: str
) -> None:
    program = helper(tmp_path, body)
    monkeypatch.setattr(mac, "helper_program", lambda: program)

    with pytest.raises(mac.CameraError) as error:
        mac.take_photo()

    assert str(error.value) == message


def test_helper_is_built_once_from_the_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    builds: list[list[str]] = []

    def build(args: list[str]) -> None:
        builds.append(args)
        Path(args[-1]).write_text("fertig")

    monkeypatch.setattr(mac, "BIN_DIR", tmp_path)
    monkeypatch.setattr(mac, "compile_command", build)

    first = mac.helper_program()
    second = mac.helper_program()

    assert first == second
    assert first.parent == tmp_path
    [command] = builds
    assert command[:2] == ["/usr/bin/xcrun", "swiftc"]
    assert str(mac.SOURCE) in command
    assert mac.SOURCE.is_file()


def test_the_instructions_suggest_nothing_that_is_not_in_the_picture() -> None:
    """Mit "Kamera eines Laptops" sagte das kleine Modell: "Sie halten einen Laptop"."""
    assert "Laptop" not in server.INSTRUCTIONS and " du " in server.INSTRUCTIONS
