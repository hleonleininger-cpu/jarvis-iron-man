"""Echte Engines des Sprachclients. Ohne die Pakete der Gruppe `voice` werden diese Tests
übersprungen; die Modelltests laufen nur, wenn JARVIS_VOICE_MODELS auf einen Ordner mit den
Modellen zeigt (nach `jarvis voice setup`). Mikrofon und Lautsprecher sind Attrappen."""

import asyncio
import os
import sys
import threading
import types
from collections import deque
from pathlib import Path
from typing import Any

import pytest

np = pytest.importorskip("numpy")

from jarvis_voice import engines  # noqa: E402
from jarvis_voice.audio import silence, tone  # noqa: E402
from jarvis_voice.engines import MissingPackage, audio_sounddevice  # noqa: E402
from jarvis_voice.engines.audio_sounddevice import (  # noqa: E402
    SoundDeviceSink,
    SoundDeviceSource,
    find_device,
    list_devices,
)
from jarvis_voice.protocols import (  # noqa: E402
    FRAME_SAMPLES,
    FRAME_SECONDS,
    MicrophoneLost,
    Transcript,
)

pytestmark = pytest.mark.anyio

LOUD = tone(300, FRAME_SECONDS, level=0.5)
QUIET = silence(FRAME_SECONDS)


# ------------------------------------------------------------------------ fehlende Pakete
def test_missing_package_gives_install_hint() -> None:
    with pytest.raises(MissingPackage, match="uv sync --extra voice"):
        engines.need("gibt_es_nicht_xyz", "Test")


# -------------------------------------------------------------------- Audio (Attrappen)
class FakeStream:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.active = False
        self.closed = False
        self.aborted = 0
        self.written: list[int] = []
        self.write_available = 100_000
        self.on_write: Any = None

    def start(self) -> None:
        self.active = True

    def stop(self) -> None:
        self.active = False

    def close(self) -> None:
        self.closed = True

    def abort(self) -> None:
        self.aborted += 1
        self.active = False

    def write(self, samples: Any) -> None:
        self.written.append(len(samples))
        if self.on_write:
            self.on_write()


class FakeSd(types.SimpleNamespace):
    def __init__(self) -> None:
        super().__init__()
        self.inputs: list[FakeStream] = []
        self.outputs: list[FakeStream] = []
        self.restarts: list[str] = []

    def _terminate(self) -> None:
        assert all(s.closed for s in self.inputs + self.outputs)  # sonst stürzt PortAudio ab
        self.restarts.append("aus")

    def _initialize(self) -> None:
        self.restarts.append("an")

    def query_devices(self) -> list[dict[str, Any]]:
        return [
            {"name": "Mikrofon (USB Headset)", "max_input_channels": 1, "max_output_channels": 0},
            {
                "name": "Lautsprecher (USB Headset)",
                "max_input_channels": 0,
                "max_output_channels": 2,
            },
        ]

    def RawInputStream(self, **kwargs: Any) -> FakeStream:  # noqa: N802
        stream = FakeStream(**kwargs)
        self.inputs.append(stream)
        return stream

    def OutputStream(self, **kwargs: Any) -> FakeStream:  # noqa: N802
        stream = FakeStream(**kwargs)
        self.outputs.append(stream)
        return stream


@pytest.fixture
def fake_sd(monkeypatch: pytest.MonkeyPatch) -> FakeSd:
    sd = FakeSd()
    real_need = engines.need

    def need(module: str, why: str) -> Any:
        return sd if module == "sounddevice" else real_need(module, why)

    monkeypatch.setattr(audio_sounddevice, "need", need)
    return sd


def test_device_lookup_by_name_and_helpful_error(fake_sd: FakeSd) -> None:
    assert find_device(fake_sd, None, "input") is None
    assert find_device(fake_sd, "usb headset", "input") == 0
    assert find_device(fake_sd, "usb headset", "output") == 1
    with pytest.raises(ValueError, match="Vorhanden: Mikrofon"):
        find_device(fake_sd, "Bluetooth", "input")
    assert list_devices(fake_sd)[0] == (0, "Mikrofon (USB Headset)", 1, 0)


async def test_source_streams_frames_and_close_really_closes(fake_sd: FakeSd) -> None:
    source = SoundDeviceSource("Mikrofon")
    await source.open()
    stream = fake_sd.inputs[0]
    assert stream.active and stream.kwargs["samplerate"] == 16_000
    assert stream.kwargs["dtype"] == "int16" and stream.kwargs["blocksize"] == FRAME_SAMPLES
    assert stream.kwargs["device"] == 0
    stream.kwargs["callback"](LOUD, FRAME_SAMPLES, None, None)
    stream.kwargs["callback"](QUIET, FRAME_SAMPLES, None, None)
    frames = source.frames()
    assert await asyncio.wait_for(anext(frames), 2) == LOUD
    assert await asyncio.wait_for(anext(frames), 2) == QUIET
    source.close()
    assert stream.closed and not stream.active and not source.is_open  # Mikrofon wirklich zu
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(anext(frames), 2)


async def _lost(source: SoundDeviceSource, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio_sounddevice, "SILENT_SECONDS", 0.05)
    await source.open()
    with pytest.raises(MicrophoneLost):
        await asyncio.wait_for(anext(source.frames()), 2)
    source.close()


async def test_a_microphone_without_sound_is_noticed(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Getrennte AirPods oder ein Gerätewechsel: der Strom bleibt offen, liefert aber nichts."""
    monkeypatch.setattr(audio_sounddevice, "SILENT_SECONDS", 0.05)
    source = SoundDeviceSource()
    await source.open()
    fake_sd.inputs[0].kwargs["callback"](LOUD, FRAME_SAMPLES, None, None)
    frames = source.frames()
    assert await asyncio.wait_for(anext(frames), 2) == LOUD
    with pytest.raises(MicrophoneLost):
        await asyncio.wait_for(anext(frames), 2)


async def test_after_a_loss_the_devices_are_read_again(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    sink = SoundDeviceSink("Lautsprecher")
    await sink.play(LOUD, 22_050)
    source = SoundDeviceSource("Mikrofon", sink)
    await _lost(source, monkeypatch)
    assert fake_sd.restarts == []  # PortAudio kennt bis dahin nur die Geräte vom Start
    devices = fake_sd.query_devices()[::-1]
    monkeypatch.setattr(fake_sd, "query_devices", lambda: devices)
    await source.open()
    assert fake_sd.restarts == ["aus", "an"]
    assert fake_sd.inputs[-1].active and fake_sd.inputs[-1].kwargs["device"] == 1  # neue Nummer
    await sink.play(LOUD, 22_050)
    assert len(fake_sd.outputs) == 2 and fake_sd.outputs[1].kwargs["device"] == 0
    source.close()
    await source.open()  # Schlaf und Wecken danach: ein gewöhnliches Öffnen
    assert fake_sd.restarts == ["aus", "an"]


async def test_a_named_microphone_is_found_when_it_comes_back_later(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AirPods im Etui: Beim ersten Versuch sind sie noch weg, erst danach wieder da."""
    source = SoundDeviceSource("Mikrofon")
    await _lost(source, monkeypatch)
    plugged = known = fake_sd.query_devices()
    here = list(plugged)

    def read_again() -> None:  # PortAudio kennt nur, was bei seinem Start da war
        nonlocal known
        known = list(plugged)

    monkeypatch.setattr(fake_sd, "_initialize", read_again)
    monkeypatch.setattr(fake_sd, "query_devices", lambda: known)
    plugged = here[1:]
    for _ in range(2):
        with pytest.raises(ValueError, match="Kein input-Gerät"):
            await source.open()
        source.close()
    plugged = here
    await source.open()
    assert source.is_open and fake_sd.inputs[-1].active


async def test_reading_the_devices_again_does_not_cut_off_speech(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Der Timer klingelt, während die AirPods weg sind: er wird zu Ende gesprochen."""
    sink = SoundDeviceSink()
    source = SoundDeviceSource(None, sink)
    await _lost(source, monkeypatch)
    monkeypatch.setattr(audio_sounddevice, "SILENT_SECONDS", 5.0)
    speaking, go_on = threading.Event(), threading.Event()

    def on_write() -> None:
        speaking.set()
        go_on.wait(5)

    await sink.play(LOUD, 22_050)
    voice = fake_sd.outputs[0]
    voice.written.clear()
    voice.on_write = on_write
    speech = asyncio.ensure_future(sink.play(bytes(2 * 22_050), 22_050))
    try:
        await asyncio.to_thread(speaking.wait, 2)
        await source.open()
        assert fake_sd.restarts == [] and voice.aborted == 0
    finally:
        go_on.set()
    await asyncio.wait_for(speech, 2)
    assert sum(voice.written) == 22_050  # der ganze Satz
    source.close()
    await source.open()  # beim nächsten Versuch spricht niemand
    assert fake_sd.restarts == ["aus", "an"]


async def test_devices_are_not_read_again_while_the_speaker_is_stuck(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio_sounddevice, "RELEASE_SECONDS", 0.05)
    sink = SoundDeviceSink()
    source = SoundDeviceSource(None, sink)
    await _lost(source, monkeypatch)
    with sink._write_lock:  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
        await source.open()
    assert fake_sd.restarts == [] and fake_sd.inputs[-1].active
    source.close()
    await source.open()  # beim nächsten Versuch geht es
    assert fake_sd.restarts == ["aus", "an"]


async def test_source_drops_old_frames_instead_of_lagging(fake_sd: FakeSd) -> None:
    source = SoundDeviceSource()
    await source.open()
    callback = fake_sd.inputs[0].kwargs["callback"]
    for i in range(audio_sounddevice.QUEUE_FRAMES + 20):
        callback(bytes([i % 256]) * 4, 2, None, None)
    await asyncio.sleep(0.05)
    assert source._queue.qsize() == audio_sounddevice.QUEUE_FRAMES  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    source.close()


async def test_sink_plays_in_blocks_and_stop_cuts_off_immediately(fake_sd: FakeSd) -> None:
    sink = SoundDeviceSink("Lautsprecher")
    pcm = np.zeros(audio_sounddevice.BLOCK_FRAMES * 10, dtype=np.int16).tobytes()
    await sink.play(pcm, 22_050)
    stream = fake_sd.outputs[0]
    assert stream.kwargs["samplerate"] == 22_050 and stream.kwargs["device"] == 1
    assert stream.written == [audio_sounddevice.BLOCK_FRAMES] * 10
    stream.written.clear()
    stream.on_write = sink.stop  # während des ersten Blocks kommt der Stopp
    await sink.play(pcm, 22_050)
    assert len(stream.written) == 1 and stream.aborted == 1  # sofort verstummt
    stream.on_write = None
    await sink.play(pcm, 22_050)  # danach geht Ausgabe wieder
    assert len(stream.written) > 5


class FullStream(FakeStream):
    """Wie PortAudio am Mac: Ist der Puffer voll und der Strom angehalten, kehrt `write` nie zurück
    (am 24.12. mit der echten Bibliothek dreimal von dreimal gesehen)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.write_available = 1500 if kwargs["samplerate"] == 22_050 else 100_000
        self.freed = threading.Event()

    def write(self, samples: Any) -> None:
        if len(samples) > self.write_available:
            self.freed.wait(5)
        self.write_available -= len(samples)
        super().write(samples)


def full_streams(fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch) -> None:
    def output(**kwargs: Any) -> FullStream:
        stream = FullStream(**kwargs)
        fake_sd.outputs.append(stream)
        return stream

    monkeypatch.setattr(fake_sd, "OutputStream", output)


async def test_a_stop_on_the_mac_leaves_nobody_hanging(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio_sounddevice, "WAITS_FOR_ROOM", True)
    full_streams(fake_sd, monkeypatch)
    sink = SoundDeviceSink()
    speech = asyncio.ensure_future(sink.play(bytes(2 * 22_050), 22_050))
    await asyncio.sleep(0.1)
    voice: Any = fake_sd.outputs[0]
    try:
        assert sum(voice.written) == 1500 and not speech.done()  # voll: er wartet auf Platz
        sink.stop()
        await asyncio.wait_for(speech, 1)
        await asyncio.wait_for(sink.play(LOUD, 16_000), 1)  # der Ton beim nächsten "Hey Jarvis"
    finally:
        voice.freed.set()
    assert sum(voice.written) == 1500 and sum(fake_sd.outputs[1].written) == FRAME_SAMPLES


async def test_a_vanished_speaker_ends_the_speech_and_is_opened_again(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nur der Lautsprecher ist weg: sonst bliebe JARVIS für immer in SPRICHT und hörte nichts."""
    monkeypatch.setattr(audio_sounddevice, "WAITS_FOR_ROOM", True)
    monkeypatch.setattr(audio_sounddevice, "SILENT_SECONDS", 0.3)
    full_streams(fake_sd, monkeypatch)
    sink = SoundDeviceSink()
    source = SoundDeviceSource(None, sink)
    await source.open()
    with pytest.raises(OSError, match="Lautsprecher"):
        await asyncio.wait_for(sink.play(bytes(2 * 22_050), 22_050), 2)
    fake_sd.inputs[0].kwargs["callback"](QUIET, FRAME_SAMPLES, None, None)
    with pytest.raises(MicrophoneLost):  # obwohl das Mikrofon noch Ton liefert
        await asyncio.wait_for(anext(source.frames()), 2)
    source.close()
    await source.open()
    assert fake_sd.restarts == ["aus", "an"]
    await sink.play(LOUD, 22_050)  # auf einem neuen Strom
    assert len(fake_sd.outputs) == 2


async def test_beep_plays_a_short_tone(fake_sd: FakeSd) -> None:
    sink = SoundDeviceSink()
    sink.beep("wake")
    await asyncio.sleep(0.1)
    assert fake_sd.outputs and fake_sd.outputs[0].written


# ------------------------------------------------------------------------ Wake Word
def test_wake_detector_buffers_frames_into_80ms_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis_voice.engines import wake_openwakeword as module

    calls: list[int] = []
    models: list[Any] = []
    scores = iter([0.1, 0.2, 0.9, 0.1, 0.1])

    class FakeModel:
        def __init__(self, **kwargs: Any) -> None:
            assert kwargs["wakeword_model_paths"] == ["w.onnx"]
            assert kwargs["melspec_onnx_model_path"] == "m.onnx"
            assert kwargs["embedding_onnx_model_path"] == "e.onnx"
            self.preprocessor = types.SimpleNamespace(raw_data_buffer=deque(maxlen=160_000))
            models.append(self)

        def predict(self, chunk: Any) -> dict[str, float]:
            calls.append(len(chunk))
            return {"hey_jarvis": next(scores)}

        def reset(self) -> None:
            calls.append(-1)

    real_need = engines.need
    fake_module = types.SimpleNamespace(Model=FakeModel)

    def need(name: str, why: str) -> Any:
        return fake_module if name == "openwakeword.model" else real_need(name, why)

    monkeypatch.setattr(module, "need", need)
    detector = module.OpenWakeWordDetector(Path("w.onnx"), Path("m.onnx"), Path("e.onnx"), 0.5)
    hits = [detector.process(LOUD) for _ in range(10)]  # 10 x 512 = 5120 Samples = 4 Stücke
    assert calls[:4] == [1280, 1280, 1280, -1]  # drei Stücke, dann Treffer und Zurücksetzen
    assert any(hits) and detector.last_score >= 0.5
    assert hits.index(True) == 7  # 3 x 1280 Samples sind nach 7,5 Frames à 512 Samples beisammen
    # Das Paket kopiert diesen Puffer alle 80 ms ganz, braucht aber nur ein Stück und 480 davor.
    assert 1280 + 480 <= models[0].preprocessor.raw_data_buffer.maxlen <= 2 * 1280


# ----------------------------------------------- "Hey Ultron": kleines vor großem Modell
def small_whisper(
    monkeypatch: pytest.MonkeyPatch, module: Any, heard: str, logprob: float
) -> tuple[Any, dict[str, Any]]:
    """Kleines Modell als Attrappe: hört `heard` mit dieser Sicherheit."""
    seen: dict[str, Any] = {}

    class FakeModel:
        def __init__(self, path: str, **kwargs: Any) -> None:
            seen.update(kwargs)
            self.hf_tokenizer = "wörter"
            self.model = types.SimpleNamespace(is_multilingual=True, generate=self.generate)

        def feature_extractor(self, audio: Any) -> Any:
            return np.zeros((80, len(audio) // 160 + 1), dtype=np.float32)

        def encode(self, features: Any) -> str:
            seen["frames"] = features.shape[1]
            return "gehört"

        def get_prompt(self, tokenizer: Any, before: list[str], without_timestamps: bool) -> Any:
            return ["vorher", *before, "ohne Zeiten" if without_timestamps else "mit Zeiten"]

        def generate(self, encoded: str, prompts: list[Any], **kwargs: Any) -> Any:
            assert encoded == "gehört" and kwargs["beam_size"] == 1 and kwargs["return_scores"]
            seen.update(prompt=prompts[0], max_length=kwargs["max_length"])
            tokens = [1, 2, 3, 4] if heard else []
            score = logprob * (len(tokens) + 1) / max(len(tokens), 1)
            return [types.SimpleNamespace(sequences_ids=[tokens], scores=[score])]

    class FakeTokenizer:
        def __init__(self, words: str, multilingual: bool, task: str, language: str) -> None:
            assert (words, multilingual, task, language) == ("wörter", True, "transcribe", "de")

        def encode(self, text: str) -> list[str]:
            return [text]

        def decode(self, tokens: list[int]) -> str:
            return heard if tokens else ""

    fakes = {
        "faster_whisper": types.SimpleNamespace(WhisperModel=FakeModel),
        "faster_whisper.tokenizer": types.SimpleNamespace(Tokenizer=FakeTokenizer),
    }
    real_need = engines.need

    def need(name: str, why: str) -> Any:
        return fakes.get(name) or real_need(name, why)

    monkeypatch.setattr(module, "need", need)
    return module.FasterWhisperStt(Path("x"), language="de", threads=1), seen


@pytest.mark.parametrize(
    ("heard", "asks"),
    [
        ("Hey Ultron, wie spät ist es?", True),
        ("Ah Ultron, die Mündung ist aus.", True),  # so hörte das kleine Modell echte Rufe
        ("He will turn, Bildschirm lesen aus.", True),
        ("Ultron, stopp.", True),
        ("Bildschirm lesen aus.", True),  # wiederholt nur den Hinweis: es ist unsicher
        ("Hey, komm mal bitte her.", True),  # lieber einmal zu viel fragen
        ("Wollen wir heute Abend Pizza bestellen?", False),
        ("Kannst du das Fenster zumachen, es ist kalt.", False),
        ("Gestern lief im Kino Ultron.", False),  # der Name muss am Anfang stehen
        ("", False),
    ],
)
def test_the_small_model_only_drops_what_cannot_be_the_name(heard: str, asks: bool) -> None:
    from jarvis_voice.engines.whisper import may_be_name

    assert may_be_name(heard) is asks


@pytest.mark.parametrize("possible", [True, False])
async def test_the_large_model_hears_only_possible_names(possible: bool) -> None:
    from jarvis_voice.engines.whisper import HintedStt

    calls: list[str] = []

    class Model:
        def may_hear_name(self, pcm: bytes, hint: str) -> bool:
            assert (pcm, hint) == (b"ton", "Hey Ultron.")
            calls.append("klein")
            return possible

        def _run(self, pcm: bytes, hint: str | None = None) -> Transcript:
            assert (pcm, hint) == (b"ton", "Hey Ultron.")  # derselbe ganze Ton
            calls.append("groß")
            return Transcript("Hey Ultron, stopp.", "de")

    model: Any = Model()
    result = await HintedStt(model, "Hey Ultron.", model).transcribe(b"ton")
    assert calls == (["klein", "groß"] if possible else ["klein"])
    assert result.text == ("Hey Ultron, stopp." if possible else "")
    calls.clear()
    await HintedStt(model, "Hey Ultron.").transcribe(b"ton")
    assert calls == ["groß"]  # ohne kleines Modell wie bisher


@pytest.mark.parametrize(
    ("heard", "logprob", "possible"),
    [
        ("Hey Ultron, stopp.", -0.3, True),
        ("Das Spiel gestern war gut.", -0.3, False),
        ("Ich bin jetzt einfach mal mit dem.", -0.82, True),  # geraten: war "Hey Ultron?" von fern
        (None, 0.0, True),  # gar nichts gehört: im Zweifel das große
    ],
)
def test_the_small_model_asks_when_it_only_guesses(
    monkeypatch: pytest.MonkeyPatch, heard: str | None, logprob: float, possible: bool
) -> None:
    from jarvis_voice.engines import whisper as module

    stt, seen = small_whisper(monkeypatch, module, heard or "", logprob)
    assert stt.may_hear_name(bytes(3200), "Hey Ultron.") is possible
    assert seen["cpu_threads"] == 1  # ein Faden: halb so viel Rechenzeit wie vier
    assert seen["prompt"] == ["vorher", " Hey Ultron.", "ohne Zeiten"]
    assert seen["max_length"] == 3 + 16  # nur der Anfang


@pytest.mark.parametrize(("seconds", "frames"), [(0.1, 210), (3.0, 500), (6.0, 800), (40.0, 3000)])
def test_the_small_model_computes_only_the_real_sound(
    monkeypatch: pytest.MonkeyPatch, seconds: float, frames: int
) -> None:
    """Whisper füllt sonst jeden Fetzen auf 30 s auf: am M1 780 statt 140 ms Rechenzeit."""
    from jarvis_voice.engines import whisper as module

    stt, seen = small_whisper(monkeypatch, module, "Das Spiel gestern war gut.", -0.3)
    assert stt.may_hear_name(bytes(int(seconds * 16_000) * 2), "Hey Ultron.") is False
    assert seen["frames"] == frames  # je 10 ms, mit zwei Sekunden Ruhe dahinter, höchstens 30 s


@pytest.mark.parametrize(
    ("hint", "tries", "temperatures", "text"),
    [
        # Klar erkannt: ein Versuch, ob Ruf oder nicht.
        ("Hey Ultron.", [("Das war gut.", -0.4)], [0.0], "Das war gut."),
        # Undeutlich, aber der Ruf: gilt. Ein zweiter Versuch machte daraus "Halliholm".
        (
            "Hey Ultron.",
            [("Hey Ultron, du.", -1.3), ("Halliholm.", -0.9)],
            [0.0],
            "Hey Ultron, du.",
        ),
        # Undeutlich und kein Ruf: genau ein zweiter Versuch, er zählt nur, wenn er den Ruf hört.
        ("Hey Ultron.", [("I will.", -1.1), ("Hey Ultron.", -0.9)], [0.0, 0.2], "Hey Ultron."),
        ("Hey Ultron.", [("I will.", -1.1), ("Na gut.", -0.9)], [0.0, 0.2], "I will."),
        # Eine echte Frage behält alle Versuche von Whisper.
        (None, [("Wie spät ist es?", -1.3)], [None], "Wie spät ist es?"),
    ],
)
def test_the_name_is_checked_at_most_twice(
    monkeypatch: pytest.MonkeyPatch,
    hint: str | None,
    tries: list[tuple[str, float]],
    temperatures: list[float | None],
    text: str,
) -> None:
    """Undeutliches rechnet Whisper sonst bis zu sechsmal neu: bis 79 s Rechenzeit am M1."""
    from jarvis_voice.engines import whisper as module

    seen: list[float | None] = []

    class FakeModel:
        def transcribe(self, audio: Any, **kwargs: Any) -> Any:
            heard, logprob = tries[len(seen)]
            seen.append(kwargs.get("temperature"))
            info = types.SimpleNamespace(language="de", language_probability=1.0)
            return iter([types.SimpleNamespace(text=heard, avg_logprob=logprob)]), info

    stt = module.FasterWhisperStt(Path("x"), language="de")
    monkeypatch.setattr(stt, "_load", FakeModel)
    assert stt._run(bytes(3200), hint).text == text  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert seen == temperatures


@pytest.mark.parametrize(
    ("config", "present", "gated"),
    [
        ({"stt_model": "small"}, True, True),
        ({"stt_model": "small"}, False, False),  # Modell nicht geladen: wie bisher
        ({"stt_model": "base"}, True, False),  # schon das kleine
        ({"stt_model": "small", "stt_device": "cuda"}, True, False),  # Grafikkarte: kostet nichts
    ],
)
def test_the_name_filter_is_used_where_it_helps(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    config: dict[str, Any],
    present: bool,
    gated: bool,
) -> None:
    from jarvis_core.config.settings import VoiceConfig
    from jarvis_voice import run as voice_run
    from jarvis_voice.models import load_registry

    def verify(*_: object) -> list[str]:
        return [] if present else ["fehlt"]

    def model_path(directory: Path, *_: object) -> Path:
        return directory

    monkeypatch.setattr(voice_run, "verify", verify)
    monkeypatch.setattr(voice_run, "model_path", model_path)
    made = voice_run.name_filter(VoiceConfig(**config), tmp_path, load_registry())
    assert (made is not None) is gated


# ------------------------------------------------------------------- Satzende-Logik
def _turn(monkeypatch: pytest.MonkeyPatch, probability: float) -> Any:
    from jarvis_voice.engines.smart_turn import SmartTurnDetector

    detector = object.__new__(SmartTurnDetector)
    detector._np = np  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    detector.configure(0.25, 0.25, 1.0, 0.5)
    detector.reset()
    detector.complete_probability = lambda: probability  # type: ignore[method-assign]
    return detector


def test_smart_turn_waits_for_the_model_then_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    done = _turn(monkeypatch, 0.9)
    assert not done.feed(LOUD, True)
    ends = [done.feed(QUIET, False) for _ in range(20)]
    assert ends.index(True) == 7  # 0,25 s Stille = 8 Frames, beim 8. wird geprüft
    assert done.last_probability == 0.9


def test_smart_turn_keeps_waiting_when_the_sentence_is_unfinished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unfinished = _turn(monkeypatch, 0.1)
    unfinished.feed(LOUD, True)
    ends = [unfinished.feed(QUIET, False) for _ in range(40)]
    assert ends.index(True) == 30  # erst nach 1,0 s Stille (max_silence), nicht früher
    unfinished.reset()
    assert not unfinished.feed(QUIET, False)  # Stille ohne Sprache beendet nichts


def test_smart_turn_ignores_silence_before_speech(monkeypatch: pytest.MonkeyPatch) -> None:
    detector = _turn(monkeypatch, 0.9)
    assert not any(detector.feed(QUIET, False) for _ in range(100))
    assert len(detector._audio) == 0  # noqa: SLF001  # Stille vorab wird nicht aufgehoben


# --------------------------------------------------------------------- echte Modelle
MODELS = os.environ.get("JARVIS_VOICE_MODELS")
needs_models = pytest.mark.skipif(not MODELS, reason="JARVIS_VOICE_MODELS nicht gesetzt")


@pytest.fixture(scope="module")
def parts() -> Any:
    pytest.importorskip("faster_whisper")
    pytest.importorskip("piper")
    pytest.importorskip("onnxruntime")
    if sys.platform != "win32":
        pytest.importorskip("openwakeword")
    from jarvis_core.config import Settings
    from jarvis_core.config.settings import VoiceConfig
    from jarvis_voice.run import build_parts

    settings = Settings(voice=VoiceConfig(models_dir=Path(MODELS or ".")))
    return build_parts(settings, with_audio=False)


async def _speech(parts: Any, text: str, language: str) -> bytes:
    from jarvis_voice.doctor import resample_16k

    audio = b""
    async for chunk, rate in parts.tts.synthesize(text, language, False):
        audio += resample_16k(chunk, rate)
    return audio


@needs_models
async def test_tts_speaks_both_languages_and_whisper_is_quieter(parts: Any) -> None:
    from jarvis_voice.audio import rms

    loud = await _speech(parts, "Guten Abend, Master.", "de")
    assert len(loud) > 16_000
    quiet = b""
    async for chunk, _rate in parts.tts.synthesize("Guten Abend, Master.", "de", True):
        quiet += chunk
    assert rms(quiet) < rms(loud)
    assert len(await _speech(parts, "Good evening, sir.", "en")) > 16_000


@needs_models
async def test_stt_recognizes_own_voice_and_the_language(
    parts: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(parts.stt, "language", None)  # "auto"; voreingestellt ist Deutsch
    german = await parts.stt.transcribe(
        await _speech(parts, "Wie wird das Wetter morgen in Dortmund?", "de")
    )
    english = await parts.stt.transcribe(
        await _speech(parts, "What is the weather like tomorrow in London?", "en")
    )
    assert "morgen" in german.text.casefold() and german.language == "de"
    assert "tomorrow" in english.text.casefold() and english.language == "en"


@needs_models
@pytest.mark.parametrize(
    ("said", "possible"),
    [("Hey Ultron, wie spät ist es?", True), ("Wir müssen morgen noch einkaufen gehen.", False)],
)
async def test_the_small_model_sorts_real_sound(parts: Any, said: str, possible: bool) -> None:
    from jarvis_voice.engines.whisper import FasterWhisperStt
    from jarvis_voice.run import NAME_HINT

    small = Path(MODELS or ".") / "whisper-base"
    if not small.is_dir():
        pytest.skip("whisper-base fehlt")
    stt = FasterWhisperStt(small, language="de", threads=1)
    assert stt.may_hear_name(await _speech(parts, said, "de"), NAME_HINT) is possible


@needs_models
async def test_vad_separates_speech_from_silence(parts: Any) -> None:
    audio = await _speech(parts, "Wie wird das Wetter morgen in Dortmund?", "de")
    step = FRAME_SAMPLES * 2
    frames = [audio[i : i + step] for i in range(0, len(audio) - step, step)]
    parts.vad.reset()
    speech = sum(parts.vad.is_speech(f) for f in frames)
    parts.vad.reset()
    assert speech > len(frames) // 3
    assert not any(parts.vad.is_speech(QUIET) for _ in range(20))


@needs_models
async def test_smart_turn_runs_and_ends_by_silence_at_the_latest(parts: Any) -> None:
    audio = await _speech(parts, "Wie wird das Wetter morgen in Dortmund?", "de")
    step = FRAME_SAMPLES * 2
    parts.turn.reset()
    for i in range(0, len(audio) - step, step):
        assert not parts.turn.feed(audio[i : i + step], True)
    probability = parts.turn.complete_probability()
    assert 0.0 <= probability <= 1.0  # ob das Urteil stimmt, zeigt erst echte Sprache am PC
    ended = False
    for _ in range(200):
        if parts.turn.feed(QUIET, False):
            ended = True
            break
    assert ended


@needs_models
async def test_wake_word_does_not_fire_on_ordinary_speech(parts: Any) -> None:
    audio = await _speech(parts, "Bitte schalte das Licht in der Küche ein.", "de")
    step = FRAME_SAMPLES * 2
    hits = [parts.wake.process(audio[i : i + step]) for i in range(0, len(audio) - step, step)]
    assert not any(hits)
    assert 0.0 <= parts.wake.last_score <= 1.0


@needs_models
def test_doctor_function_probe_passes_with_models() -> None:
    from jarvis_core.config import Settings
    from jarvis_core.config.settings import VoiceConfig
    from jarvis_voice.doctor import function_checks

    checks = function_checks(Settings(voice=VoiceConfig(models_dir=Path(MODELS or "."))))
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]
    assert {"Sprachausgabe", "Spracherkennung (eigene Stimme)"} <= {c.name for c in checks}


@needs_models
def test_bench_reports_stages_and_estimate() -> None:
    from jarvis_core.config import Settings
    from jarvis_core.config.settings import VoiceConfig
    from jarvis_voice.doctor import estimate_first_sound, measure

    stages = measure(Settings(voice=VoiceConfig(models_dir=Path(MODELS or "."))), runs=1)
    assert {"tts_erstes_stueck", "stt_je_aufnahme", "vad_je_frame", "satzende_pruefung"} <= set(
        stages
    )
    assert 0 < estimate_first_sound(stages) < 60


# ------------------------------------------------ Prüfrunde-Funde (Block B)
async def test_stop_during_write_swallows_the_portaudio_error(fake_sd: FakeSd) -> None:
    sink = SoundDeviceSink()
    pcm = np.zeros(audio_sounddevice.BLOCK_FRAMES * 4, dtype=np.int16).tobytes()
    await sink.play(pcm, 16_000)
    stream = fake_sd.outputs[0]

    def stop_then_fail() -> None:
        sink.stop()
        raise OSError("PortAudioError: Stream is stopped")

    stream.on_write = stop_then_fail
    await sink.play(pcm, 16_000)  # darf nicht werfen: der Stopp ist der Grund
    stream.on_write = None

    def fail_for_real() -> None:
        raise OSError("Gerät weg")

    stream.on_write = fail_for_real
    with pytest.raises(OSError, match="Gerät weg"):
        await sink.play(pcm, 16_000)  # ein echter Fehler bleibt sichtbar


async def test_a_broken_speaker_is_opened_again_after_a_write_error(fake_sd: FakeSd) -> None:
    """Der Lautsprecher verschwindet und `write` meldet einen Fehler: ohne neues Einlesen der Geräte
    bliebe JARVIS stumm, obwohl das Mikrofon "an" zeigt."""
    sink = SoundDeviceSink()
    source = SoundDeviceSource(None, sink)
    await source.open()
    await sink.play(LOUD, 22_050)
    fake_sd.outputs[0].on_write = lambda: (_ for _ in ()).throw(OSError("Gerät weg"))
    with pytest.raises(OSError, match="Gerät weg"):
        await sink.play(LOUD, 22_050)
    fake_sd.inputs[0].kwargs["callback"](QUIET, FRAME_SAMPLES, None, None)
    with pytest.raises(MicrophoneLost):
        await asyncio.wait_for(anext(source.frames()), 2)
    source.close()
    await source.open()
    assert fake_sd.restarts == ["aus", "an"]
    await sink.play(LOUD, 22_050)
    assert len(fake_sd.outputs) == 2 and sink.lost is False


async def test_a_speaker_that_cannot_start_is_lost_too_but_a_beep_or_a_stop_is_not(
    fake_sd: FakeSd,
) -> None:
    sink = SoundDeviceSink()
    await sink.play(LOUD, 16_000)
    stream = fake_sd.outputs[0]

    def stopped() -> None:
        sink.stop()
        raise OSError("Stream is stopped")

    stream.on_write = stopped
    await sink.play(LOUD, 16_000)
    assert sink.lost is False  # Masters Stopp
    stream.on_write = lambda: (_ for _ in ()).throw(OSError("weg"))
    sink.beep("wake")
    await asyncio.sleep(0.05)
    assert sink.lost is False  # sonst risse der Hinweiston beim Wecken die Frage ab
    stream.active = False
    stream.start = lambda: (_ for _ in ()).throw(OSError("Gerät weg"))
    with pytest.raises(OSError, match="Gerät weg"):
        await sink.play(LOUD, 16_000)
    assert sink.lost is True


async def test_failed_beep_does_not_leave_an_unretrieved_task(fake_sd: FakeSd) -> None:
    sink = SoundDeviceSink()
    sink.beep("wake")
    await asyncio.sleep(0.05)
    fake_sd.outputs[0].on_write = lambda: (_ for _ in ()).throw(OSError("weg"))
    sink.beep("wake")
    await asyncio.sleep(0.05)
    assert not sink._beeps  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


async def test_sink_falls_back_to_the_device_rate_when_the_rate_is_refused(
    fake_sd: FakeSd,
) -> None:
    created: list[int] = []
    original = fake_sd.OutputStream

    def picky(**kwargs: Any) -> FakeStream:
        created.append(kwargs["samplerate"])
        if kwargs["samplerate"] == 22_050:
            raise OSError("Invalid sample rate")
        return original(**kwargs)

    fake_sd.OutputStream = picky  # type: ignore[method-assign]
    fake_sd.query_devices = lambda *a, **k: (  # type: ignore[method-assign]
        {"default_samplerate": 48_000.0} if a else FakeSd.query_devices(fake_sd)
    )
    sink = SoundDeviceSink()
    pcm = np.zeros(audio_sounddevice.BLOCK_FRAMES, dtype=np.int16).tobytes()
    await sink.play(pcm, 22_050)
    assert created == [22_050, 48_000]
    written = fake_sd.outputs[-1].written
    assert written and written[0] == int(audio_sounddevice.BLOCK_FRAMES * 48_000 / 22_050)


def test_device_lookup_prefers_mme(fake_sd: FakeSd) -> None:
    devices = [
        {"name": "Headset (WASAPI)", "max_input_channels": 1, "hostapi": 1},
        {"name": "Headset (MME)", "max_input_channels": 1, "hostapi": 0},
    ]
    fake_sd.query_devices = lambda *a, **k: devices  # type: ignore[method-assign]
    fake_sd.query_hostapis = lambda i: {"name": ["MME", "Windows WASAPI"][i]}  # type: ignore[attr-defined]
    assert find_device(fake_sd, "Headset", "input") == 1


def test_device_lookup_can_pick_the_driver(fake_sd: FakeSd) -> None:
    devices = [
        {"name": "Headset", "max_input_channels": 1, "hostapi": 0},
        {"name": "Headset", "max_input_channels": 1, "hostapi": 1},
    ]
    fake_sd.query_devices = lambda *a, **k: devices  # type: ignore[method-assign]
    fake_sd.query_hostapis = lambda i: {"name": ["MME", "Windows DirectSound"][i]}  # type: ignore[attr-defined]
    assert find_device(fake_sd, "Headset", "input") == 0
    assert find_device(fake_sd, "Headset | DirectSound", "input") == 1
    # Getrennte AirPods bleiben unter Windows bei einem anderen Treiber gelistet (24.12.): "Kein
    # Gerät, vorhanden: AirPods Pro" half da niemandem.
    with pytest.raises(ValueError, match="'Headset' ist bekannt, aber nicht verbunden"):
        find_device(fake_sd, "Headset | WASAPI", "input")
    with pytest.raises(ValueError, match="Kein input-Gerät mit 'Kopfhörer'"):
        find_device(fake_sd, "Kopfhörer | WASAPI", "input")


def test_whisper_reruns_with_de_or_en_when_whisper_guesses_another_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jarvis_voice.engines import whisper as module

    calls: list[str | None] = []

    class Info:
        def __init__(self, language: str, probs: list[tuple[str, float]]) -> None:
            self.language = language
            self.language_probability = 0.9
            self.all_language_probs = probs

    class Segment:
        def __init__(self, text: str) -> None:
            self.text = text

    class FakeModel:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        def transcribe(self, _audio: Any, language: str | None = None, **_k: Any) -> Any:
            calls.append(language)
            if language is None:
                return [Segment("falscher Text")], Info(
                    "nl", [("nl", 0.6), ("de", 0.3), ("en", 0.1)]
                )
            return [Segment("Hallo Welt")], Info(language, [])

    fake = types.SimpleNamespace(WhisperModel=FakeModel)
    real_need = engines.need

    def need(name: str, why: str) -> Any:
        return fake if name == "faster_whisper" else real_need(name, why)

    monkeypatch.setattr(module, "need", need)
    stt = module.FasterWhisperStt(Path("x"))
    result = stt._run(bytes(3200))  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert calls == [None, "de"] and result.text == "Hallo Welt" and result.language == "de"


def test_hf_offline_is_set_before_any_engine_import() -> None:
    assert os.environ.get("HF_HUB_OFFLINE") == "1"


def test_piper_reports_a_missing_voice_file_in_german(tmp_path: Path) -> None:
    pytest.importorskip("piper")
    from jarvis_voice.engines.piper_tts import PiperTts
    from jarvis_voice.models import ModelError

    tts = PiperTts({"de": tmp_path / "gibt-es-nicht.onnx"})
    with pytest.raises(ModelError, match="jarvis voice setup"):
        tts.warm_up("de")


async def test_source_falls_back_to_device_rate_and_resamples(
    fake_sd: FakeSd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gerät nimmt 16 kHz nicht an (Windows WDM-KS): Öffnen mit 48 kHz, Frames auf 16 kHz umrechnen."""

    class DeviceRejected(Exception):
        pass

    real_query = fake_sd.query_devices
    real_stream = fake_sd.RawInputStream
    monkeypatch.setattr(fake_sd, "PortAudioError", DeviceRejected, raising=False)

    def query(*args: Any, **kwargs: Any) -> Any:
        if args:  # query_devices(index, "input"): Infos eines Geräts
            return {"default_samplerate": 48_000.0}
        return real_query(*args, **kwargs)

    def stream(**kwargs: Any) -> FakeStream:
        if kwargs["samplerate"] == 16_000:
            raise DeviceRejected("Invalid device")
        return real_stream(**kwargs)

    monkeypatch.setattr(fake_sd, "query_devices", query)
    monkeypatch.setattr(fake_sd, "RawInputStream", stream)
    source = SoundDeviceSource("Mikrofon")
    await source.open()
    opened = fake_sd.inputs[0]
    assert opened.kwargs["samplerate"] == 48_000
    assert opened.kwargs["blocksize"] == FRAME_SAMPLES * 3
    # 1536 Samples bei 48 kHz werden zu 512 Samples bei 16 kHz
    opened.kwargs["callback"](
        np.zeros(FRAME_SAMPLES * 3, dtype=np.int16).tobytes(), 1536, None, None
    )
    await asyncio.sleep(0.05)
    frame = await source._queue.get()  # pyright: ignore[reportPrivateUsage]  # noqa: SLF001
    assert frame is not None and len(frame) == FRAME_SAMPLES * 2
    source.close()


def test_polish_shortens_silence_and_raises_pitch() -> None:
    from jarvis_voice.engines.piper_tts import polish

    rate = 16_000
    sound = np.full(rate // 10, 8000, dtype=np.int16)  # 100 ms Ton
    quiet = np.zeros(rate // 2, dtype=np.int16)  # 500 ms Stille
    pcm = np.concatenate([quiet, sound, quiet, sound, quiet]).tobytes()

    plain = np.frombuffer(polish(pcm, rate, 1.0), dtype=np.int16)
    assert len(plain) / rate == pytest.approx(0.46, abs=0.02)  # 40+100+110+100+110 ms
    assert int((plain == 8000).sum()) == 2 * len(sound)  # vom Ton geht nichts verloren
    higher = np.frombuffer(polish(pcm, rate, 1.1), dtype=np.int16)
    assert len(higher) == pytest.approx(len(plain) / 1.1, abs=2)


def test_polish_keeps_pure_silence_and_tiny_chunks() -> None:
    from jarvis_voice.engines.piper_tts import polish

    assert polish(b"\x00\x00" * 1000, 16_000, 1.0) == b"\x00\x00" * 1000
    assert polish(b"\x01\x00", 16_000, 1.0) == b"\x01\x00"


@pytest.mark.parametrize(("language", "with_words"), [("de", True), ("en", False)])
def test_whisper_gets_the_german_command_words(
    monkeypatch: pytest.MonkeyPatch, language: str, with_words: bool
) -> None:
    """Ohne die Wörter hörte small 29 von 45 Sätzen richtig, mit ihnen 35 (23.12.)."""
    import types

    from jarvis_voice import engines
    from jarvis_voice.engines import whisper as module

    prompts: list[str | None] = []

    class FakeModel:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        def transcribe(self, _audio: Any, **kwargs: Any) -> Any:
            prompts.append(kwargs.get("initial_prompt"))
            info = types.SimpleNamespace(language=language, language_probability=1.0)
            return [], info

    fake = types.SimpleNamespace(WhisperModel=FakeModel)
    real_need = engines.need

    def need(name: str, why: str) -> Any:
        return fake if name == "faster_whisper" else real_need(name, why)

    monkeypatch.setattr(module, "need", need)
    module.FasterWhisperStt(Path("x"), language=language)._run(bytes(3200))  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    words = prompts[0] or ""
    assert ("Diktiermodus" in words) is with_words
    assert "bestätigt" not in words and "ausführen" not in words  # Zusagen nie vorgeben


@pytest.mark.parametrize(
    ("heard", "invented"),
    [
        ("Copyright WDR 2021", True),
        ("Untertitelung des ZDF, 2020", True),
        ("Vielen Dank fürs Zuschauen!", True),
        ("Beep, beep, beep, beep.", True),
        ("Untertitel an", False),
        ("Vielen Dank", False),
    ],
)
def test_whisper_drops_text_it_invents_from_noise(heard: str, invented: bool) -> None:
    from jarvis_voice.engines.whisper import is_invented

    assert is_invented(heard) is invented


def test_metallic_rings_without_clipping_or_changing_the_length() -> None:
    from jarvis_voice.engines.piper_tts import metallic

    rate = 22_050
    time = np.arange(rate // 2) / rate
    voice = (32000 * np.sin(2 * np.pi * 180 * time)).astype(np.int16)
    out = metallic(voice, rate)
    assert out.dtype == np.int16 and len(out) == len(voice)
    assert int(np.abs(out.astype(np.int32)).max()) <= 32000  # nie lauter als vorher
    assert float(np.abs(out.astype(np.float64) - voice).mean()) > 2000  # hörbar anders
    silent = np.zeros(400, dtype=np.int16)
    assert np.array_equal(metallic(silent, rate), silent)
    assert len(metallic(np.zeros(0, dtype=np.int16), rate)) == 0


class _Chunk:
    sample_rate = 16_000
    audio_int16_bytes = np.full(16_000, 8000, dtype=np.int16).tobytes()


class _Voice:
    configs: list[object] = []

    def synthesize(self, text: str, syn_config: object = None) -> list[_Chunk]:
        _Voice.configs.append(syn_config)
        return [_Chunk()]


async def test_the_metal_voice_is_deeper_and_off_by_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import types

    from jarvis_voice.engines import piper_tts

    def need(*_: str) -> types.SimpleNamespace:
        return types.SimpleNamespace(SynthesisConfig=dict)

    def voice(_language: str) -> _Voice:
        return _Voice()

    monkeypatch.setattr(piper_tts, "need", need)
    tts = piper_tts.PiperTts({"de": tmp_path / "x.onnx"})
    monkeypatch.setattr(tts, "_voice", voice)
    _Voice.configs = []

    plain = b"".join([pcm async for pcm, _ in tts.synthesize("Hallo", "de", False)])
    tts.metallic = True
    metal = b"".join([pcm async for pcm, _ in tts.synthesize("Hallo", "de", False)])

    assert _Voice.configs == [None, {"length_scale": piper_tts.METAL_PITCH}]
    assert plain == _Chunk.audio_int16_bytes  # ohne Effekt bleibt alles wie vorher
    assert len(metal) / len(plain) == pytest.approx(1 / piper_tts.METAL_PITCH, abs=0.01)  # tiefer
