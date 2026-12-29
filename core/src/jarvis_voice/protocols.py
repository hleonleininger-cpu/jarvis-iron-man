"""Austauschbare Teile des Sprachclients. Die Gesprächslogik (`session.py`) kennt nur diese
Protokolle; echte Engines (Windows) und Attrappen (Tests) stecken dahinter.

Audio überall: 16 kHz, mono, 16 Bit (little endian) als `bytes`. Ein Frame sind 512 Samples
(32 ms). Aufnahmen bleiben im Arbeitsspeicher und werden nie auf die Platte geschrieben.
"""

from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 512
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE


class State(StrEnum):
    SLEEP = "SCHLAF"  # Mikrofon zu (Ausnahme: Ruhe mit klatsch_start, ADR-023)
    WAITING = "WARTET"  # horcht nur auf das Wake Word
    LISTENING = "HÖRT ZU"
    THINKING = "DENKT"
    SPEAKING = "SPRICHT"
    DICTATION = "DIKTAT"  # Gesprochenes wird als Text in das aktive Fenster getippt
    CONFIRM = "WARTET AUF JA/NEIN"  # Sprachbestätigung (nur mit Sprecherprüfung)


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None = None  # "de", "en" oder None, wenn nicht erkannt


# ---- Ereignisse des Cores (aus dem /v1/chat-Strom) --------------------------------------------
@dataclass(frozen=True)
class CoreDelta:
    text: str


@dataclass(frozen=True)
class CoreConfirm:
    id: str
    tool: str
    preview: str
    question: str
    risk: str
    # ADR-025: der Core sagt, ob ein Ja per Stimme zählt; None = älterer Core (dann nur
    # WRITE_REVERSIBLE wie bisher).
    voice_allowed: bool | None = None


@dataclass(frozen=True)
class CoreNotice:
    message: str


@dataclass(frozen=True)
class CoreDone:
    session_id: str


@dataclass(frozen=True)
class CoreError:
    message: str


CoreEvent = CoreDelta | CoreConfirm | CoreNotice | CoreDone | CoreError


class CoreClient(Protocol):
    def ask(self, text: str, session_id: str | None) -> AsyncGenerator[CoreEvent]: ...
    async def confirm(
        self, request_id: str, approve: bool, by_voice: bool, phrase: str | None = None
    ) -> bool: ...
    async def voice_event(self, event: str) -> None: ...  # Audit ohne Inhalt (Diktat an/aus)
    # Zustand, Mikrofon und Lebenszeichen fürs HUD (M3); nie Inhalte, Fehler werden verschluckt.
    async def status(self, event: str, **fields: str | bool | int) -> None: ...
    async def stop(self) -> None: ...


class DeviceMissing(ValueError):
    """Das eingestellte Mikrofon oder der Lautsprecher ist (gerade) nicht verbunden."""


class MicrophoneLost(Exception):
    """Das Mikrofon ist offen, liefert aber keinen Ton mehr: getrennt, gewechselt oder nach dem
    Ruhezustand stehen geblieben. Oder der Lautsprecher ist weg: Beide werden zusammen neu
    geöffnet."""


class AudioSource(Protocol):
    async def open(self) -> None: ...
    def close(self) -> None: ...
    def frames(self) -> AsyncIterator[bytes]: ...  # MicrophoneLost, wenn der Ton ausbleibt


class AudioSink(Protocol):
    async def play(self, pcm: bytes, sample_rate: int) -> None: ...
    def stop(self) -> None: ...  # sofort verstummen, Warteschlange leeren


class WakeWordDetector(Protocol):
    def process(self, frame: bytes) -> bool: ...
    def reset(self) -> None: ...


class VoiceActivity(Protocol):
    def is_speech(self, frame: bytes) -> bool: ...
    def reset(self) -> None: ...  # Zustand zwischen zwei Äußerungen löschen


class TurnDetector(Protocol):
    """Erkennt das Ende einer Äußerung (M2.4). Bekommt jeden Frame samt VAD-Urteil."""

    def feed(self, frame: bytes, speech: bool) -> bool: ...
    def reset(self) -> None: ...


class SpeechToText(Protocol):
    async def transcribe(self, pcm: bytes) -> Transcript: ...


class TextToSpeech(Protocol):
    metallic: bool  # Stimme wie Ultron (M17.12)

    def synthesize(
        self, text: str, language: str, whisper: bool, pitch: float = 1.0
    ) -> AsyncIterator[tuple[bytes, int]]: ...  # (PCM, Abtastrate)


class SpeakerGate(Protocol):
    """Hört nur auf Master (M2.9). Ohne Gate gilt jede Stimme."""

    def verify(self, pcm: bytes) -> bool: ...


class TextTyper(Protocol):
    """Tippt Text in das aktive Fenster (nur Zeichen, nie Enter/Tab/Steuerzeichen)."""

    def type(self, text: str) -> None: ...


class WindowWatcher(Protocol):
    def current(self) -> object | None: ...  # Kennung des aktiven Fensters, None = unbekannt


class HandWatcher(Protocol):
    """Achtet auf eine offene Hand vor der Kamera (M17.10). Die Kamera läuft nur von `start` bis
    `stop`; `on_stop` kommt in der Event-Loop an."""

    def start(self, on_stop: Callable[[], None]) -> None: ...
    def stop(self) -> None: ...


class Indicator(Protocol):
    """Zeigt Master jederzeit, was das Mikrofon tut (Masterauftrag §6)."""

    def show(self, state: State) -> None: ...
    def cue(self, name: str) -> None: ...  # kurzer Ton: "wake", "listen", "done"
