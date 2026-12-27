"""Spracherkennung am PC (ADR-047, ADR-052): nur für die Äußerung direkt nach "Hey Jarvis".

Antwortet der PC nicht oder lehnt er ab, erkennt dieser Rechner selbst; so bleibt auch "Not-Aus"
möglich, wenn der PC weg ist."""

from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import SpeechToText, Transcript


class RemoteStt:
    def __init__(self, core: HttpCoreClient, local: SpeechToText) -> None:
        self._core = core
        self._local = local

    async def transcribe(self, pcm: bytes) -> Transcript:
        heard = await self._core.recognize(pcm)
        return heard if heard is not None else await self._local.transcribe(pcm)
