# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Sprachausgabe: Piper (`piper-tts`, GPL-3, nur lokal) mit je einer Stimme für Deutsch und
Englisch (M2.3). Der Satz wird in Stücken geliefert, damit die Ausgabe sofort beginnt."""

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

from jarvis_voice.engines import need

WHISPER_VOLUME = 0.35  # Flüstermodus: leiser und etwas langsamer
WHISPER_LENGTH_SCALE = 1.15
# Piper lässt am Satzanfang, Satzende und an Kommas lange Stille: klingt abgehackt.
SILENCE_LEVEL = 500
LEAD_MS, PAUSE_MS, TAIL_MS = 40, 110, 110


def polish(pcm: bytes, rate: int, pitch: float) -> bytes:
    """Kürzt Stille (16 Bit, mono) und hebt die Stimme um den Faktor `pitch`. Das Tempo bleibt,
    weil Piper mit `length_scale = pitch` entsprechend langsamer spricht."""
    import numpy as np

    samples = np.frombuffer(pcm, dtype=np.int16)
    window = rate // 100  # 10 ms
    count = len(samples) // window if window else 0
    loud = [
        int(np.abs(samples[i * window : (i + 1) * window].astype(np.int32)).max()) >= SILENCE_LEVEL
        for i in range(count)
    ]
    if any(loud):
        first, last = loud.index(True), count - 1 - loud[::-1].index(True)
        keep: list[int] = []
        quiet = 0
        for i in range(count):
            quiet = 0 if loud[i] else quiet + 1
            if i < first:
                wanted = first - i <= LEAD_MS // 10
            elif i > last:
                wanted = i - last <= TAIL_MS // 10
            else:
                wanted = quiet <= PAUSE_MS // 10
            if wanted:
                keep.append(i)
        samples = np.concatenate([samples[i * window : (i + 1) * window] for i in keep])
    if pitch != 1.0 and len(samples):
        points = np.arange(0, len(samples), pitch)
        samples = np.interp(points, np.arange(len(samples)), samples).astype(np.int16)
    return samples.tobytes()


class PiperTts:
    def __init__(self, voices: dict[str, Path], pitch: float = 1.0) -> None:
        """`voices`: Sprache ("de", "en") -> Pfad der .onnx-Datei (die .json liegt daneben)."""
        self._module = need("piper", "Sprachausgabe")
        self._paths = voices
        self._pitch = pitch
        self._voices: dict[str, object] = {}
        self._lock = threading.Lock()

    def _voice(self, language: str) -> object:
        path = self._paths.get(language) or next(iter(self._paths.values()))
        if not path.is_file():
            from jarvis_voice.models import ModelError

            raise ModelError(
                f"Die Stimme {path.name} fehlt in {path.parent}. Laden mit: jarvis voice setup"
            )
        with self._lock:
            if str(path) not in self._voices:
                self._voices[str(path)] = self._module.PiperVoice.load(
                    str(path), config_path=str(path) + ".json"
                )
            return self._voices[str(path)]

    def warm_up(self, language: str = "de") -> None:
        self._voice(language)

    def _chunks(self, text: str, language: str, whisper: bool) -> Iterator[tuple[bytes, int]]:
        voice = self._voice(language)
        config = None
        if whisper:
            config = self._module.SynthesisConfig(
                volume=WHISPER_VOLUME, length_scale=WHISPER_LENGTH_SCALE * self._pitch
            )
        elif self._pitch != 1.0:
            config = self._module.SynthesisConfig(length_scale=self._pitch)
        for chunk in voice.synthesize(text, syn_config=config):  # type: ignore[attr-defined]
            yield polish(chunk.audio_int16_bytes, chunk.sample_rate, self._pitch), chunk.sample_rate

    async def synthesize(
        self, text: str, language: str, whisper: bool
    ) -> AsyncIterator[tuple[bytes, int]]:
        iterator = self._chunks(text, language, whisper)
        sentinel = (b"", 0)
        while (item := await asyncio.to_thread(next, iterator, sentinel)) is not sentinel:
            yield item
