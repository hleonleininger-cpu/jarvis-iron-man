# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Spracherkennung: faster-whisper (MIT), nur mit lokalen Modellordnern (M2.2). Deutsch und
Englisch werden je Äußerung automatisch erkannt (M2.7)."""

import asyncio
import os
import re
import threading
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from jarvis_voice.engines import need
from jarvis_voice.protocols import Transcript

MIN_LANGUAGE_PROBABILITY = 0.5
# Wörter, die bei JARVIS oft fallen: Whisper rät damit richtig statt "Diktimusus". Nie eine
# Bestätigungsphrase hier eintragen, sonst hört Whisper sie womöglich, wo keine war.
GERMAN_WORDS = (
    "Jarvis, Stopp. Sei still. Flüstermodus an. Diktiermodus an. Diktat Ende. Gute Nacht. "
    "Guten Morgen. Wie geht's dir? Trag einen Termin ein. Stell einen Timer. Spiele Musik auf "
    "Spotify. Nächstes Lied. Voriges Lied. Habe ich neue Mails? Notiere, Einkaufsliste, "
    "Hausaufgaben, Wetter in Dortmund. Countdown. Suit up. Ultron-Stimme an. Normale Stimme. "
    "Teammeeting. Fokusmodus. Scann das Blatt. TextEdit, Editor, Word, Pages."
)

# Aus Rauschen und Brummen "hört" Whisper Abspänne aus seinen Lerndaten (gemessen 23.12.:
# "Copyright WDR 2021"). Das ist keine Äußerung und darf nicht ans Modell.
_INVENTED = re.compile(
    r"(?:copyright\b.*|untertitel(?:ung)? (?:des|der|von|im auftrag)\b.*"
    r"|vielen dank (?:fürs|für das) zuschauen\W*|(?:beep\W*){2,})",
    re.IGNORECASE,
)


def is_invented(text: str) -> bool:
    return _INVENTED.fullmatch(text) is not None


# Hey Ultron mit zwei Modellen: Das kleine hört jeden Sprachfetzen, das große nur, was der Name
# sein könnte. Die Prüfung ist absichtlich großzügig: ein "Ja" kostet nur Rechenzeit.
_CALL = re.compile(r"\W*(?:h[aeiy]\w?|ey|ei|ai|ah)\b", re.IGNORECASE)
_HINT_ECHO = re.compile(r"\W*bildschirm lesen", re.IGNORECASE)  # aus NAME_HINT: es riet nur
SHORT_TOKENS = 16
# Darunter rät das kleine Modell nur (leise, hallig, Lärm): dann fragt es immer das große. Mit
# künstlichen Stimmen gemessen; ohne diese Grenze gingen 3 von 34 fernen Rufen verloren.
SURE_LOGPROB = -0.7
UNCLEAR_LOGPROB = -1.0  # wie bei Whisper selbst: darunter lohnt ein zweiter Versuch


def may_be_name(text: str) -> bool:
    if _CALL.match(text) or _HINT_ECHO.match(text):
        return True
    words = re.findall(r"\w+", text.casefold())[:4]
    return any(SequenceMatcher(None, word, "ultron").ratio() >= 0.6 for word in words)


def _calls(segments: list[Any]) -> bool:
    return bool(segments) and may_be_name(segments[0].text)


class FasterWhisperStt:
    def __init__(
        self, model_dir: Path, device: str = "cpu", compute_type: str = "int8",
        language: str | None = None, threads: int = 0,
    ) -> None:  # fmt: skip
        os.environ["HF_HUB_OFFLINE"] = "1"  # (auch beim Import von jarvis_voice.engines gesetzt)
        self._np = need("numpy", "Signalverarbeitung")
        self._module = need("faster_whisper", "Spracherkennung")
        self._dir = model_dir
        self._device = device
        self._compute = compute_type
        self._threads = threads  # 0 = Vorgabe (4): schneller, braucht aber doppelt Rechenzeit
        self.language = language  # None = automatisch (de/en)
        self._model: object | None = None
        self._lock = threading.Lock()

    def _load(self) -> object:
        with self._lock:
            if self._model is None:  # erst beim ersten Gebrauch (das Laden dauert)
                self._model = self._module.WhisperModel(
                    str(self._dir), device=self._device, compute_type=self._compute,
                    local_files_only=True, cpu_threads=self._threads,
                )  # fmt: skip
            return self._model

    def warm_up(self) -> None:
        self._load()

    def with_hint(self, hint: str, first: "FasterWhisperStt | None" = None) -> "HintedStt":
        """Dieselbe Erkennung (ein geladenes Modell), aber mit Worthinweis auf den Namen. `first`
        ist ein kleines Modell, das vorher aussortiert."""
        return HintedStt(self, hint, first)

    def _run(self, pcm: bytes, hint: str | None = None) -> Transcript:
        np = self._np
        model = self._load()
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        # Undeutliches rechnet Whisper sonst bis zu sechsmal neu, am M1 bis zu 79 s Rechenzeit für
        # einen Fetzen. Beim Mithören auf den Namen reichen zwei Versuche (gemessen 23.12.).
        options = {
            "language": self.language, "beam_size": 1, "vad_filter": False,
            "condition_on_previous_text": False,
            # Mit Hinweis (z. B. auf den Namen) zählt nur dieser als Vorwissen.
            "initial_prompt": hint or (GERMAN_WORDS if self.language == "de" else None),
        }  # fmt: skip
        if hint:
            options["temperature"] = 0.0
        segments, info = model.transcribe(audio, **options)  # type: ignore[attr-defined]
        if hint:
            segments = list(segments)
            if any(s.avg_logprob < UNCLEAR_LOGPROB for s in segments) and not _calls(segments):
                again = list(model.transcribe(audio, **options | {"temperature": 0.2})[0])  # type: ignore[attr-defined]
                segments = again if _calls(again) else segments
        if self.language is None and info.language not in ("de", "en"):
            # Whisper kennt 99 Sprachen und rät bei kurzen Äußerungen gern falsch (z. B.
            # Niederländisch): nur Deutsch und Englisch zählen, also mit der wahrscheinlicheren
            # von beiden noch einmal.
            probabilities = dict(getattr(info, "all_language_probs", None) or [])
            best = max(("de", "en"), key=lambda code: probabilities.get(code, 0.0))
            segments, info = model.transcribe(  # type: ignore[attr-defined]
                audio, language=best, beam_size=1, vad_filter=False,
                condition_on_previous_text=False,
            )  # fmt: skip
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if is_invented(text):
            text = ""
        language = info.language if info.language_probability >= MIN_LANGUAGE_PROBABILITY else None
        return Transcript(text, language if language in ("de", "en") else None)

    def may_hear_name(self, pcm: bytes, hint: str) -> bool:
        """Vorprüfung mit dem kleinen Modell: nur der Anfang, ein Versuch. Im Zweifel True."""
        audio = self._np.frombuffer(pcm, dtype=self._np.int16).astype(self._np.float32) / 32768.0
        segments, _ = self._load().transcribe(  # type: ignore[attr-defined]
            audio, language=self.language, beam_size=1, vad_filter=False,
            condition_on_previous_text=False, initial_prompt=hint,
            max_new_tokens=SHORT_TOKENS, without_timestamps=True, temperature=0.0,
        )  # fmt: skip
        first = next(iter(segments), None)
        return first is None or first.avg_logprob < SURE_LOGPROB or may_be_name(first.text)

    async def transcribe(self, pcm: bytes) -> Transcript:
        return await asyncio.to_thread(self._run, pcm)


class HintedStt:
    def __init__(
        self, stt: FasterWhisperStt, hint: str, first: FasterWhisperStt | None = None
    ) -> None:
        self._stt, self._hint, self._first = stt, hint, first

    async def transcribe(self, pcm: bytes) -> Transcript:
        first = self._first
        if first is not None and not await asyncio.to_thread(first.may_hear_name, pcm, self._hint):
            return Transcript("")
        return await asyncio.to_thread(self._stt._run, pcm, self._hint)
