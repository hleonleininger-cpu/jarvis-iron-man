"""Sprachnachrichten (M17.9): die Datei von Telegram wird auf diesem Rechner erkannt.

Genutzt wird dieselbe lokale Spracherkennung wie beim Sprachclient; nichts davon geht an einen
weiteren Dienst, und nichts wird gespeichert."""

import io
from collections.abc import Awaitable, Callable
from typing import Any

from jarvis_core.config import Settings
from jarvis_voice.engines import MissingPackage, need
from jarvis_voice.models import ModelError, load_registry, model_path
from jarvis_voice.run import models_dir

Listen = Callable[[bytes], Awaitable[str]]
MAX_PCM_BYTES = 90 * 16_000 * 2  # 90 s; eine kleine Datei kann sehr viel Ton enthalten


def pcm_from(data: bytes) -> bytes:
    """Ogg/Opus (oder ein anderes Tonformat) -> 16 kHz, 16 Bit, Mono.

    Selbst dekodiert: `faster_whisper.decode_audio` passt nicht zu jeder Version von `av`."""
    av: Any = need("av", "Ton lesen")
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16_000)
    pcm = bytearray()
    with av.open(io.BytesIO(data)) as container:
        for frame in [*container.decode(audio=0), None]:  # None leert den Umrechner
            for part in resampler.resample(frame):
                pcm += part.to_ndarray().tobytes()
            if len(pcm) > MAX_PCM_BYTES:
                raise ValueError("Aufnahme zu lang")
    return bytes(pcm)


def load_listener(settings: Settings) -> Listen | None:
    """None, wenn Pakete oder Modell fehlen (`jarvis voice setup`)."""
    from jarvis_voice.engines.whisper import FasterWhisperStt

    config = settings.voice
    key = f"whisper_{config.stt_model}"
    try:
        registry = load_registry()
        if key not in registry:
            return None
        stt = FasterWhisperStt(
            model_path(models_dir(settings), registry[key]),
            config.stt_device,
            "float16" if config.stt_device == "cuda" else "int8",
            None if config.language == "auto" else config.language,
        )
    except (MissingPackage, ModelError):
        return None

    async def listen(data: bytes) -> str:
        return (await stt.transcribe(pcm_from(data))).text.strip()

    return listen
