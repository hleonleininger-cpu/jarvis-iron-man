"""Sprachaufnahme nach dem Weckwort zum PC (ADR-047 Abschnitt 6, ADR-052), standardmäßig aus."""

from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.api import create_app
from jarvis_core.config import Settings
from jarvis_core.config.settings import DevicesConfig, VoiceConfig
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import Transcript
from jarvis_voice.remote_stt import RemoteStt
from tests.test_voice_session import QUIET, SPEECH, FakeCore, FakeStt, Rig, Speaker, answer

pytestmark = pytest.mark.anyio

MAC = "100.64.0.7"
PCM = b"\x11\x22" * 16_000  # eine Sekunde, erkennbar in jeder Datei


class Transcriber:
    def __init__(self) -> None:
        self.got: list[bytes] = []

    async def __call__(self, pcm: bytes) -> tuple[str, str | None]:
        self.got.append(pcm)
        return "geheimer Satz", "de"


def _app(tmp_path: Path, transcribe: Any, on: bool = True) -> FastAPI:
    config = Settings(data_dir=tmp_path / "data", geraete=DevicesConfig(aktiv=on))
    return create_app(config, TestModel(call_tools=[]), "test", transcribe=transcribe)


def _post(app: FastAPI, token: str | None, body: bytes, address: str = MAC) -> httpx2.Response:
    client = TestClient(app, base_url="http://127.0.0.1", client=(address, 5000))
    headers = {"content-type": "application/octet-stream"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    return client.post("/v1/erkennen", content=body, headers=headers)  # pyright: ignore[reportReturnType]


def _device(tmp_path: Path, right: bool = True) -> str:
    registry = DeviceRegistry(tmp_path / "data")
    token = registry.create("mac")
    if right:
        registry.set_right("mac", "ton", True)
    return token


def test_off_by_default() -> None:
    assert VoiceConfig().erkennung_am_pc is False


def test_needs_switch_device_and_right(tmp_path: Path) -> None:
    heard = Transcriber()
    token = _device(tmp_path, right=False)
    assert _post(_app(tmp_path, heard), token, PCM).status_code == 403
    DeviceRegistry(tmp_path / "data").set_right("mac", "ton", True)
    assert _post(_app(tmp_path, heard, on=False), token, PCM).status_code == 403
    assert _post(_app(tmp_path, heard), None, PCM).status_code == 401
    assert _post(_app(tmp_path, heard), None, PCM, "127.0.0.1").status_code == 403
    assert not heard.got


def test_recognized_on_the_pc_and_nothing_is_kept(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    heard = Transcriber()
    response = _post(_app(tmp_path, heard), _device(tmp_path), PCM)
    assert response.status_code == 200
    assert response.json() == {"text": "geheimer Satz", "sprache": "de"}
    assert heard.got == [PCM]
    out = capsys.readouterr()
    assert "geheimer" not in out.out + out.err + caplog.text
    for path in (tmp_path / "data").rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert PCM[:64] not in data and b"geheimer" not in data, path


@pytest.mark.parametrize(
    ("body", "status"),
    [(b"", 400), (b"\x00", 400), (b"\x00" * (120 * 32_000 + 2), 413)],
)
def test_limits(tmp_path: Path, body: bytes, status: int) -> None:
    heard = Transcriber()
    assert _post(_app(tmp_path, heard), _device(tmp_path), body).status_code == status
    assert not heard.got


def test_without_recognition_on_the_pc_it_says_so(tmp_path: Path) -> None:
    assert _post(_app(tmp_path, None), _device(tmp_path), PCM).status_code == 503


# ---------------------------------------------------------------- Client
def test_config_needs_the_device_token_and_no_audio_from_before_the_wake_word() -> None:
    url = "http://100.64.0.1:8765"
    VoiceConfig(core_url=url, geraet_token=True, erkennung_am_pc=True)
    with pytest.raises(ValidationError, match="geraet_token"):
        VoiceConfig(core_url=url, erkennung_am_pc=True)
    with pytest.raises(ValidationError, match="pre_roll"):
        VoiceConfig(core_url=url, geraet_token=True, erkennung_am_pc=True, pre_roll_seconds=2.0)


async def test_remote_recognition_falls_back_to_the_mac() -> None:
    def reply(request: httpx2.Request) -> httpx2.Response:
        if request.content == PCM:
            return httpx2.Response(200, json={"text": "vom PC", "sprache": "de"})
        return httpx2.Response(503)

    client = HttpCoreClient("http://127.0.0.1:1")
    client._http = httpx2.AsyncClient(  # pyright: ignore[reportPrivateUsage]
        base_url="http://127.0.0.1:1", transport=httpx2.MockTransport(reply)
    )
    local = FakeStt(("vom Mac", "de"))
    remote = RemoteStt(client, local)
    assert await remote.transcribe(PCM) == Transcript("vom PC", "de") and local.calls == 0
    assert await remote.transcribe(PCM * 2) == Transcript("vom Mac", "de")


def _rig(**kwargs: Any) -> tuple[Rig, FakeStt]:
    remote = FakeStt(("Wie wird das Wetter?", "de"), ("sollte nie kommen", "de"))
    rig = Rig(**kwargs)
    rig.session.parts.remote_stt = remote
    return rig, remote


async def test_only_the_utterance_right_after_the_wake_word_goes_to_the_pc() -> None:
    local = FakeStt(("Und morgen?", "de"))
    rig, remote = _rig(stt=local, core=FakeCore(answer("Sonnig."), answer("Regen.")))
    await rig.say_something()
    assert (remote.calls, local.calls) == (1, 0)
    await rig.frames(*([SPEECH] * 5 + [QUIET] * 8))  # Folgefrage ohne Weckwort
    await rig.session.wait_idle()
    assert (remote.calls, local.calls) == (1, 1)
    assert [a[0] for a in rig.core.asked] == ["Wie wird das Wetter?", "Und morgen?"]


async def test_a_hotkey_stays_on_the_mac() -> None:
    rig, remote = _rig(stt=FakeStt(("Hallo", "de")), core=FakeCore(answer("Hallo.")))
    rig.session.trigger_listen()
    await rig.frames(*([SPEECH] * 5 + [QUIET] * 8))
    await rig.session.wait_idle()
    assert remote.calls == 0 and rig.core.asked == [("Hallo", None)]


async def test_a_foreign_voice_is_checked_before_anything_leaves_the_mac() -> None:
    rig, remote = _rig(speaker=Speaker(False))
    await rig.say_something()
    assert remote.calls == 0 and rig.core.asked == []


async def test_nothing_is_sent_before_the_wake_word() -> None:
    rig, remote = _rig()
    await rig.frames(*([SPEECH] * 20 + [QUIET] * 20))
    await rig.session.wait_idle()
    assert remote.calls == 0
