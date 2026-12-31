"""Gesprächslogik des Sprachclients (M2): Zustandsautomat über Frames und Äußerungen.

WARTET (nur Wake Word) -> HÖRT ZU -> DENKT -> SPRICHT -> (Folgefrage ohne Wake Word) -> ...
Alles läuft gegen die Protokolle aus `protocols.py`; das Mikrofon wird nur geöffnet, solange nicht
SCHLAF ist. Aufnahmen bleiben im Arbeitsspeicher; Log und Audit bekommen nie Transkripte.
"""

import asyncio
import contextlib
import re
import sys
import time
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from jarvis_core.config.settings import TEAM_PITCH, VoiceConfig
from jarvis_voice import begruessung
from jarvis_voice.audio import level as audio_level
from jarvis_voice.clap import ClapDetector
from jarvis_voice.commands import Command, normalize, parse_command
from jarvis_voice.echo import EchoGuard
from jarvis_voice.protocols import (
    FRAME_SECONDS,
    SAMPLE_RATE,
    AudioSink,
    AudioSource,
    CoreClient,
    CoreConfirm,
    CoreDelta,
    CoreDone,
    CoreError,
    HandWatcher,
    Indicator,
    MicrophoneLost,
    SpeakerGate,
    SpeechToText,
    State,
    TextToSpeech,
    TextTyper,
    Transcript,
    TurnDetector,
    VoiceActivity,
    WakeWordDetector,
    WindowWatcher,
)
from jarvis_voice.sentences import SentenceChunker

WAKE_PHRASE_FRAMES = 40  # ca. 1,3 s: so lang ist "Hey Jarvis" samt Nachlauf höchstens
MIN_CONTEXT_FRAMES = 6  # so viel Sprache davor gilt als Gespräch (ca. 0,2 s)
HEARTBEAT_SECONDS = 5.0  # Lebenszeichen ans HUD, wenn sonst nichts zu melden ist
MIC_RETRY_SECONDS = 2.0  # so oft versucht JARVIS, ein verschwundenes Mikrofon wieder zu öffnen
LEVEL_SECONDS = 0.125  # höchstens 8 Pegelmeldungen je Sekunde ans HUD (M3.4)
REPORT_TIMEOUT_SECONDS = 2.0  # höchstens so lange wartet eine Meldung auf den Core
MAX_TEXT_CHARS = 500  # so viel Text tippt das Diktat je Äußerung höchstens
MAX_TURNS = 50  # so viele Zeitmessungen bleiben für `jarvis voice bench` im Speicher
BARGE_IN_FRAMES = 4  # so viele Sprach-Frames in Folge (ca. 130 ms) unterbrechen die Ausgabe
HAND_LINGER_SECONDS = 1.0  # so lange überbrückt die Kamera die Lücke zwischen zwei Sätzen
CONFIRM_SECONDS = 10.0  # Zeitfenster für "Ja, bestätigt"
WHISPER_MAX_SENTENCES = 2
# So beginnen die Fragen zur Webseite (befehle.SITE_MARK; der Import lüde den ganzen Core mit).
SITE_QUESTIONS = "Fragen zur Webseite über "
# So beginnen die offenen Fragen bei "Satz merken" (jarvis_core.agent.buchsaetze, J-027).
QUOTE_QUESTIONS = ("Satz merken:", "Satz verstanden:", "Satz aus „")
QUOTE_LISTEN_SECONDS = 30.0  # Zeit, um die Stelle im Buch zu finden
MESSAGES = {
    "de": {
        "moment": "Einen Moment.",
        "screen": "Bitte am Bildschirm oder am Handy bestätigen.",
        "execute": "Zum Ausführen sage: Ja, ausführen.",
        "sleep": "Gute Nacht.",
        "voice_metal": "So klinge ich jetzt.",
        "voice_normal": "Normale Stimme.",
        "core_down": "Der Kern ist nicht erreichbar.",
        "no_dictation": "Das Diktieren ist hier nicht verfügbar.",
    },
    "en": {
        "moment": "One moment.",
        "screen": "Please confirm on the screen or on your phone.",
        "execute": "To go ahead, say: yes, execute.",
        "sleep": "Good night.",
        "voice_metal": "This is how I sound now.",
        "voice_normal": "Normal voice.",
        "core_down": "The core is not reachable.",
        "no_dictation": "Dictation is not available here.",
    },
    "hi": {
        "moment": "एक क्षण।",
        "screen": "कृपया स्क्रीन या फ़ोन पर पुष्टि करें।",
        "execute": "कृपया स्क्रीन या फ़ोन पर पुष्टि करें।",
        "sleep": "शुभ रात्रि।",
        "core_down": "मुख्य सिस्टम से संपर्क नहीं हो पा रहा है।",
        "no_dictation": "यहाँ श्रुतलेख उपलब्ध नहीं है।",
        "voice_metal": "अब मेरी आवाज़ ऐसी है।",
        "voice_normal": "सामान्य आवाज़।",
    },
    "pt": {
        "moment": "Um momento.",
        "screen": "Confirme na tela ou no celular.",
        "execute": "Confirme na tela ou no celular.",
        "sleep": "Boa noite.",
        "core_down": "O núcleo não está acessível.",
        "no_dictation": "O ditado não está disponível aqui.",
        "voice_metal": "Agora eu soo assim.",
        "voice_normal": "Voz normal.",
    },
}


@dataclass
class Turn:
    """Zeiten einer Runde in Sekunden seit dem Wake Word; nie Inhalte (für `jarvis voice bench`)."""

    wake_at: float
    utterance_end: float | None = None
    transcribed: float | None = None
    first_text: float | None = None
    first_audio: float | None = None

    def stages(self) -> dict[str, float]:
        marks = {
            "aufnahme": self.utterance_end,
            "erkennung": self.transcribed,
            "erster_text": self.first_text,
            "erster_ton": self.first_audio,
        }
        out: dict[str, float] = {}
        previous = self.wake_at
        for name, mark in marks.items():
            if mark is not None:
                out[name] = round(mark - previous, 3)
                previous = mark
        return out


@dataclass
class Parts:
    """Die Bausteine, aus denen die Sitzung besteht (Engines oder Attrappen)."""

    source: AudioSource
    sink: AudioSink
    wake: WakeWordDetector
    vad: VoiceActivity
    turn: TurnDetector
    stt: SpeechToText
    tts: TextToSpeech
    core: CoreClient
    indicator: Indicator
    speaker: SpeakerGate | None = None
    typer: TextTyper | None = None  # Diktiermodus (M2.12); None = nicht verfügbar
    window: WindowWatcher | None = None  # erkennt den Fensterwechsel beim Diktieren
    clap: ClapDetector | None = None  # Doppelklatschen als Start (M2.13)
    # `klatsch_start`: was Doppelklatschen + "Hey Jarvis" öffnet. Gesetzt heißt: Klatschen allein
    # startet das Zuhören nicht mehr. Ergebnis: seit wann das Lied klingt (Uhr der Event-Loop).
    clap_start: Callable[[], Awaitable[float | None]] | None = None
    clap_prepare: Callable[[], Coroutine[Any, Any, None]] | None = None  # beim Klatschen, nur lesen
    clap_cancel: Callable[[], None] | None = None  # Warten auf den PC abbrechen
    clap_rest: Callable[[], Coroutine[Any, Any, None]] | None = None  # Ruhe: Anzeigen ausblenden
    greeting: begruessung.Greeting | None = None  # nach der Klatsch-Geste (ADR-062)
    name_stt: SpeechToText | None = None  # "Hey Ultron"; None = aus
    hand: HandWatcher | None = None  # offene Hand stoppt die Ausgabe (M17.10); None = aus
    remote_stt: SpeechToText | None = None  # Erkennung am PC, nur nach dem Weckwort (ADR-052)
    # Tonlage je Agent (M14.4): Eine Zeile "Astra: ..." spricht Astra.
    pitches: dict[str, float] = field(default_factory=lambda: dict(TEAM_PITCH))


OPENING_SECONDS = 15.0  # so lange gilt eine zweite Geste als dieselbe Öffnung
CLAP_WINDOW_SECONDS = 5.0  # so lange nach dem Klatschen zählt "Hey Jarvis" als Geste
CLAP_AUDIO_FRAMES = int(2.0 / FRAME_SECONDS)  # so viel davor prüft die Sprecherprüfung
FILLER_AFTER_SECONDS = 8.0  # so lange ohne Antwort, dann "Einen Moment."
ANNOUNCE_WAIT_STEPS = 120  # höchstens eine Minute auf eine Pause warten
_SHORT_UNITS = {
    "Std.": ("Stunde", "Stunden"),
    "Min.": ("Minute", "Minuten"),
    "Sek.": ("Sekunde", "Sekunden"),
}
_DURATION = re.compile(r"(\d+) (Std\.|Min\.|Sek\.)")


def _unit(match: re.Match[str]) -> str:
    one, many = _SHORT_UNITS[match.group(2)]
    return f"{match.group(1)} {one if match.group(1) == '1' else many}"


_AGENT_LINE = re.compile(rf"({'|'.join(TEAM_PITCH)}): +")
PLAIN_ANNOUNCEMENTS = (
    "Jarvis:",  # Morgenmeeting (M14.4)
    "Warnung:",
    "Guten Morgen",
    "Abendrückblick:",
    "Wochenrückblick:",
    "Monatsrückblick:",
    "Jahresrückblick:",
    "Master, ",  # Erinnerung an die Disziplin-App (ADR-059)
)


def spoken_reminder(text: str) -> str:
    """'Timer (5 Min.)' -> 'Erinnerung: Timer, 5 Minuten.' (Abkürzungen ausgeschrieben)."""
    text = _DURATION.sub(_unit, text)
    text = text.replace(" (", ", ").replace(")", "").strip().rstrip(".")
    if text.startswith(PLAIN_ANNOUNCEMENTS):  # Warnung (M4.10), Routinen (M7): ohne Vorsatz
        return f"{text}."
    return f"Erinnerung: {text}."


# "Hey Ultron" (M17.13) ohne eigenes Wake-Word-Modell: kurze Sprachfetzen gehen lokal durch die
# Spracherkennung. Behalten wird davon nur, was mit dem Namen beginnt.
NAME_PRE_ROLL = 10  # Frames vor dem ersten Sprachlaut
NAME_MIN_SPEECH = 10  # ca. 0,3 s Sprache, sonst nicht erst erkennen (Klopfen, Husten)
NAME_END_QUIET = 22  # ca. 0,7 s Stille beenden den Fetzen
NAME_MAX_FRAMES = 190  # ca. 6 s
_NAME = re.compile(
    r"\W*(?:hey|hei|hay|hi|ey|ei|ai)\b\W*(?:ultron|altron|oltron)\b\W*", re.IGNORECASE
)


def after_name(text: str) -> str | None:
    """Was nach "Hey Ultron" kommt ("" = nur der Name), None ohne den Namen am Anfang."""
    found = _NAME.match(text)
    if found is None:
        return None
    rest = text[found.end() :].strip()
    # "Hey, Ultron-Stimme an": der Name gehört dann zum Befehl.
    return f"Ultron {rest}" if rest.casefold().startswith("stimme") else rest


# So schreibt die Spracherkennung die Namen aus dem Team ("I Athena", "IQwen": gemessen 31.12.).
_TEAM_SPELLING = {
    "Astra": "astra|estra",
    "Neon": "neon",
    "Qwen": "qwen|quenn?|queen|kwen",
    "Athena": "athena|athene|atena",
}
_TEAM = [
    (
        name,
        re.compile(
            rf"\W*(?:(?:hey|hei|hay|hi|ey|ei|ai|i)\b\W*|i(?=q)|hei(?=neon))(?:{heard})\b\W*", re.I
        ),
    )
    for name, heard in _TEAM_SPELLING.items()
]


def called(text: str) -> tuple[str, str] | None:
    """Wer am Satzanfang gerufen wird und was danach kommt: ("Athena", "was steht an?"). Bei "Hey
    Ultron" ist der Name leer, also Jarvis selbst. None, wenn niemand gerufen wird."""
    rest = after_name(text)
    if rest is not None:
        return "", rest
    for name, pattern in _TEAM:
        if found := pattern.match(text):
            return name, text[found.end() :].strip()
    return None


def to_agent(name: str, text: str) -> str:
    """Die Anrede, wie der Core sie versteht; "Stopp" und andere Befehle gelten für alle."""
    return f"{name}, {text}" if name and parse_command(text) is None else text


AGREE = frozenset({"ja", "jo", "jep", "klar", "gerne", "gern", "yes"})


@dataclass(frozen=True)
class FirstWake:
    """Was beim ersten Wake Word gefragt wird; `accept` liefert den Satz danach."""

    question: str
    accept: Callable[[], str]


@dataclass
class VoiceSession:
    parts: Parts
    config: VoiceConfig
    clock: Callable[[], float] = time.monotonic
    state: State = State.WAITING
    whisper: bool = False
    session_id: str | None = None
    turns: list[Turn] = field(default_factory=lambda: [])

    def __post_init__(self) -> None:
        self._buffer = bytearray()
        self._heard = False
        self._deadline = 0.0
        self._speech_frames = 0
        self._cuts = 0  # zählt die Unterbrechungen: was danach noch käme, bleibt stumm
        self._hand_on = False
        self._unprompted = False  # spricht von sich aus (Erinnerung), ohne "Hey Jarvis"
        self._hand_off_later: asyncio.TimerHandle | None = None
        self._echo = EchoGuard()
        self._reply: asyncio.Task[None] | None = None
        self._greet_task: asyncio.Task[None] | None = None
        self._greet_answer: asyncio.Future[str | None] | None = None
        self._turn: Turn | None = None
        language = self.config.language  # auch vor der ersten Äußerung richtig
        self._language = language if language != "auto" else "de"
        self._answer: asyncio.Future[bool | None] | None = None
        self._needs_execute = False  # laufende Rückfrage ist IRREVERSIBLE: nur "Ja, ausführen"
        self._wake_event = asyncio.Event()
        self._tasks: set[asyncio.Task[None]] = set()
        # "Gute Nacht" mit Klatschstart: SCHLAF, aber das Mikrofon bleibt fürs Klatschen offen
        self.resting = False
        self._clapped_at: float | None = None
        self._opened: tuple[float, int] | None = None  # letzte Geste und Stand der Abbrüche
        self._after_clap: deque[bytes] = deque(maxlen=CLAP_AUDIO_FRAMES)
        self._name_frames: list[bytes] = []  # Sprachfetzen für "Hey Ultron", nur im Speicher
        self._name_speech = self._name_quiet = 0
        self._name_task: asyncio.Task[None] | None = None
        # Wake Word mitten im Satz (M2.10): die letzten Sekunden bleiben NUR im Arbeitsspeicher.
        pre_roll = self.config.pre_roll_seconds
        self._ring: deque[bytes] | None = (
            deque(maxlen=max(1, round(pre_roll / FRAME_SECONDS))) if pre_roll > 0 else None
        )
        self._dictating = False
        self._dictation_window: object | None = None
        self._listen_after_wake = False
        self._waking = False
        self._woken = False  # die laufende Aufnahme kam durch das Weckwort selbst
        self._agent = ""  # wer mit "Hey Athena" gerufen wurde: gilt für die nächste Äußerung
        # Einmal nach dem leisen Start gefragt, siehe run.py
        self.first_wake: FirstWake | None = None
        self._offering = False
        # Meldungen ans HUD (M3): laufen über eine eigene Schleife, damit `_set` nie wartet.
        # Je Art nur die neueste Meldung (begrenzt, nie gestaut): ein langsamer Core bekommt
        # den aktuellen Zustand, nicht eine Schlange veralteter.
        self._reports: dict[str, dict[str, str | bool | int]] | None = None
        self._report_ready = asyncio.Event()
        self._level_at: dict[str, float] = {}  # je Quelle: Mikrofon und Ausgabe getrennt
        self._reporter: asyncio.Task[None] | None = None
        self._agent = ""  # wer aus dem Team die nächsten Sätze spricht
        self._site_round = False  # der Core wartet auf Antworten zur Webseite
        self._quote_round = False  # ... auf Satz, Buch oder Seite
        self._agent_shown = ""
        self.parts.indicator.show(self.state)

    # ------------------------------------------------------------------ Zustand und Anzeige
    def _set(self, state: State) -> None:
        if self.state is State.SLEEP and state is not State.SLEEP and not self._waking:
            return  # aus dem Schlaf kommt nur `run()` nach `wake()` heraus
        if self._quote_round and state in (State.WAITING, State.SLEEP):
            # Hier hört niemand mehr zu, der Core hielte die nächste Frage aber für die Antwort.
            self._quote_round = False
            self._spawn(self.parts.core.voice_event("quote_end"))
        if state is not self.state:
            self.state = state
            if state is not State.SPEAKING:
                self._close_hand()
                self._show_agent("")
            self.parts.indicator.show(state)
            self._report("state", state=state.value)

    def _report(self, event: str, **fields: str | bool | int) -> None:
        if self._reports is not None:
            self._reports.pop(event, None)  # neu einreihen: Reihenfolge der letzten Änderung
            self._reports[event] = fields
            self._report_ready.set()

    def _speaker_of(self, sentence: str) -> str:
        """Nimmt "Astra: " vom Satz und merkt sich, wer ab jetzt spricht."""
        found = _AGENT_LINE.match(sentence)
        if found is None:
            return sentence
        self._agent = found[1]
        return sentence[found.end() :]

    def _show_agent(self, name: str) -> None:
        if name != self._agent_shown:
            self._agent_shown = name
            self._report("agent", name=name)

    def _report_level(self, pcm: bytes, source: str) -> None:
        """Pegel des Mikrofons fürs HUD: gedrosselt, nur als Stufe 0..7, nur wenn das HUD zuhören
        kann."""
        if self._reports is None:
            return
        now = self.clock()
        if now - self._level_at.get(source, -LEVEL_SECONDS) < LEVEL_SECONDS:
            return
        self._level_at[source] = now
        self._report("level", level=audio_level(pcm), source=source)

    def _speaker_levels(self, pcm: bytes, rate: int) -> asyncio.Task[None]:
        """Pegel der Ausgabe fürs HUD (M3.4) über die ganze Satzdauer: ein Satz ist oft mehrere
        Sekunden Ton in einem Stück. Der erste Wert geht sofort hinaus, der Rest im Takt der
        Wiedergabe; die Task endet mit der Wiedergabe."""
        step = max(2, int(rate * LEVEL_SECONDS) * 2)
        self._report("level", level=audio_level(pcm[:step]), source="speaker")

        async def follow() -> None:
            loop = asyncio.get_running_loop()
            start = loop.time()
            rest = pcm[step:]
            values = await asyncio.to_thread(
                lambda: [audio_level(rest[i : i + step]) for i in range(0, len(rest), step)]
            )
            for index, value in enumerate(values, start=1):
                # gegen die absolute Zeit planen: sonst läuft der Pegel bei langen Sätzen nach
                await asyncio.sleep(max(0.0, start + index * LEVEL_SECONDS - loop.time()))
                if self.state is not State.SPEAKING:
                    return
                self._report("level", level=value, source="speaker")

        return asyncio.create_task(follow())

    async def _report_loop(self, reports: dict[str, dict[str, str | bool | int]]) -> None:
        """Schickt die neuesten Meldungen; ist länger nichts passiert, ein Lebenszeichen, damit
        das HUD einen abgestürzten Sprachclient erkennt. Jede Meldung hat eine kurze Frist."""
        while True:
            try:
                await asyncio.wait_for(self._report_ready.wait(), HEARTBEAT_SECONDS)
            except TimeoutError:
                reports.setdefault("heartbeat", {})
            self._report_ready.clear()
            while reports:
                event = next(iter(reports))
                fields = reports.pop(event)
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(
                        self.parts.core.status(event, **fields), REPORT_TIMEOUT_SECONDS
                    )

    def _begin_listening(
        self, state: State, timeout: float, seed: list[bytes] | None = None
    ) -> None:
        self._buffer.clear()
        self._woken = False  # Folgefragen, Ja/Nein, Diktat: bleiben auf diesem Rechner
        self._agent = ""
        self._heard = False
        self._speech_frames = 0
        self.parts.turn.reset()
        self.parts.vad.reset()
        self._deadline = self.clock() + timeout
        if self._ring is not None:
            self._ring.clear()  # in jedem Fall: was vor dem Zuhören war, bleibt nicht liegen
        if seed:  # Audio vor dem Wake Word geht mit in die Erkennung (M2.10)
            self._buffer += b"".join(seed)
            # Sprache VOR dem Wake-Word-Satz? Dann ist die Äußerung schon da und endet mit der
            # nächsten Pause. Steht nur "Hey Jarvis" im Puffer, kommt die Frage erst danach.
            body = seed[: max(0, len(seed) - WAKE_PHRASE_FRAMES)]
            speech = [f for f in body if self.parts.vad.is_speech(f)]
            if len(speech) >= MIN_CONTEXT_FRAMES:
                self._heard = True
                self.parts.turn.feed(speech[-1], True)  # der Satzende-Erkenner kennt die Sprache
        self._set(state)

    def _drop_name_audio(self) -> None:
        self._name_frames.clear()
        self._name_speech = self._name_quiet = 0

    def _to_waiting(self) -> None:
        self._drop_name_audio()
        self.parts.wake.reset()
        self._set(State.WAITING)

    # ------------------------------------------------------------------------ Hauptschleife
    async def run(self) -> None:
        """Liest Frames, bis die Quelle endet. In SCHLAF wird das Mikrofon geschlossen."""
        self._reports = {}
        self._reporter = asyncio.create_task(self._report_loop(self._reports))
        self._report("state", state=self.state.value)
        # "an" schon vor dem Öffnen: das HUD zeigt nie "aus", während das Mikrofon offen ist.
        # Scheitert das Öffnen, meldet `shutdown` "aus".
        self._report("mic", on=True)
        await self.parts.source.open()
        try:
            while True:
                if self.state is State.SLEEP and not self.resting:
                    self.parts.source.close()
                    self._report("mic", on=False)
                    self._wake_event.clear()
                    await self._wake_event.wait()
                    self._report("mic", on=True)
                    await self.parts.source.open()
                    self._waking = True
                    self._to_waiting()
                    self._waking = False
                    self.parts.indicator.cue("wake")
                    if self._listen_after_wake:  # Tastenkürzel "zuhören" im Schlaf
                        self._listen_after_wake = False
                        self._start_listening(self.clock())
                try:
                    async for frame in self.parts.source.frames():
                        await self.on_frame(frame)
                        if self.state is State.SLEEP and not self.resting:
                            break
                    else:
                        return  # Quelle zu Ende (Tests)
                except MicrophoneLost:
                    await self._regain_microphone()
        finally:
            await self.shutdown()

    async def _regain_microphone(self) -> None:
        """Das Mikrofon ist verstummt: "aus" zeigen und es öffnen, bis es wieder geht. Timer und
        Erinnerungen spricht JARVIS so lange weiter an."""
        if self.state in (State.LISTENING, State.CONFIRM, State.DICTATION):
            self._timeout()  # es hört niemand mehr zu
        while True:
            self.parts.source.close()
            self._report("mic", on=False)
            await asyncio.sleep(MIC_RETRY_SECONDS)
            if self.state is State.SLEEP and not self.resting:
                return
            self._report("mic", on=True)
            with contextlib.suppress(Exception):  # noch nicht verbunden: nächster Versuch
                await self.parts.source.open()
                return

    async def wait_idle(self) -> None:
        """Wartet, bis alle laufenden Verarbeitungen (Erkennung, Antwort) fertig sind."""
        while pending := [task for task in self._tasks if not task.done()]:
            await asyncio.gather(*pending, return_exceptions=True)

    async def shutdown(self) -> None:
        self.parts.source.close()
        self.parts.sink.stop()
        self._close_hand()
        reporter, self._reporter, self._reports = self._reporter, None, None
        if reporter is not None:  # das HUD soll das geschlossene Mikrofon sofort sehen
            reporter.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await reporter
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.parts.core.status("mic", on=False), 2.0)
        if self._ring is not None:
            self._ring.clear()
        if self._dictating:  # auch bei Strg+C: das Ende gehört ins Audit
            self._dictating = False
            with contextlib.suppress(Exception):
                await self.parts.core.voice_event("dictation_end")
        for task in list(self._tasks):
            task.cancel()
        for task in list(self._tasks):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    # ---------------------------------------------------------------------------- Frames
    async def on_frame(self, frame: bytes) -> None:
        now = self.clock()
        if self.state is State.WAITING:
            if self._ring is not None:
                self._ring.append(frame)
            clap = self.parts.clap
            woken = self.parts.wake.process(frame)
            clapped = not woken and clap is not None and clap.process(frame, now)
            if self.parts.clap_start is not None:
                if woken:
                    self._note_name(now)
                if clapped:
                    self._clapped_at, clapped = now, False
                    self._prepare_gesture(now)
                    self._after_clap.clear()
                    self._drop_name_audio()  # "Hey Ultron" beginnt nach dem Klatschen
                elif self._clapped_at is not None:
                    self._after_clap.append(frame)
                if woken and self._clapped_at is not None:
                    recent = now - self._clapped_at <= CLAP_WINDOW_SECONDS
                    self._clapped_at = None
                    if recent:
                        self._drop_name_audio()
                        self._set(State.THINKING)
                        self._spawn(self._clap_gesture(b"".join(self._after_clap), self._cuts))
                        return
            if woken or clapped:
                self._drop_name_audio()
                offering = self.first_wake is not None  # dann folgt nur eine Ja/Nein-Frage
                self._start_listening(now, with_context=True)
                self._woken = woken and not offering
            elif self.parts.name_stt is not None:
                self._collect_name(frame)
        elif self.state in (State.LISTENING, State.CONFIRM, State.DICTATION):
            self._report_level(frame, "mic")
            self._listen(frame, now)
        elif self.state is State.SPEAKING:
            self._maybe_barge_in(frame, now)
        elif self.resting:
            self._rest_frame(frame, now)

    def _rest_frame(self, frame: bytes, now: float) -> None:
        """Ruhe: nur der Klatsch-Erkenner arbeitet. Erst danach, für wenige Sekunden, hören
        Weckwort und "Hey Ultron" hin; sonst bleibt nichts liegen."""
        clap = self.parts.clap
        if clap is not None and clap.process(frame, now):
            self._clapped_at = now
            self._prepare_gesture(now)
            self._after_clap.clear()
            self._drop_name_audio()
            self.parts.wake.reset()
            return
        if self._clapped_at is None:
            return
        if now - self._clapped_at > CLAP_WINDOW_SECONDS:
            self._clapped_at = None
            self._after_clap.clear()
            self._drop_name_audio()
            return
        self._after_clap.append(frame)
        if self.parts.wake.process(frame):
            self._note_name(now)
            self._clapped_at = None
            self._drop_name_audio()
            self._spawn(self._clap_gesture(b"".join(self._after_clap), self._cuts))
        elif self.parts.name_stt is not None:
            self._collect_name(frame)

    def _note_name(self, now: float, armed: bool | None = None) -> None:
        """Nur mit `klatsch_messen`: wie lange nach dem Klatschen "Hey Jarvis" kam."""
        notes = None if self.parts.clap is None else self.parts.clap.notes
        if notes is None:
            return
        if self._clapped_at is None:
            notes.line('"Hey Jarvis" ohne erkanntes Klatschen davor')
            return
        since = now - self._clapped_at
        if since <= CLAP_WINDOW_SECONDS if armed is None else armed:
            notes.line(f'"Hey Jarvis" {since:.1f} s nach dem Klatschen: Geste erkannt')
        else:
            notes.line(
                f'"Hey Jarvis" kam zu spät: {since:.1f} s nach dem Klatschen '
                f"(höchstens {CLAP_WINDOW_SECONDS:.0f})"
            )

    def _set_resting(self, on: bool) -> None:
        if on != self.resting:
            self.resting = on
            self._report("ruhe", on=on)  # der Core hält dann alles Selbstkommende zurück

    def _end_rest(self) -> None:
        self._set_resting(False)
        self._clapped_at = None
        self._after_clap.clear()
        self._waking = True
        self._to_waiting()
        self._waking = False

    async def _clap_gesture(self, pcm: bytes, cuts: int) -> None:
        """Erst die Stimme prüfen; eine fremde bekommt nur, was "Hey Jarvis" immer tut."""
        assert self.parts.clap_start is not None
        speaker = self.parts.speaker
        known = speaker is None or await asyncio.to_thread(speaker.verify, pcm)
        if cuts != self._cuts:  # inzwischen unterbrochen
            return
        if not known:  # in der Ruhe passiert für eine fremde Stimme gar nichts
            if not self.resting:
                self._start_listening(self.clock())
            return
        self.parts.indicator.cue("wake")
        if self.resting:
            self._end_rest()
        else:
            self._to_waiting()
        await self._open_gesture()

    def _still_opening(self, now: float) -> bool:
        """Läuft die Öffnung der letzten Geste noch, ohne dass jemand sie abgebrochen hat?"""
        return (
            self._opened is not None
            and now - self._opened[0] < OPENING_SECONDS
            and self._opened[1] == self._cuts
        )

    def _prepare_gesture(self, now: float) -> None:
        """Nach dem Klatschen, vor "Hey Jarvis": Titel und Gerät lesen, nichts abspielen."""
        if self.parts.clap_prepare is not None and not self._still_opening(now):
            self._spawn(self._prepared(self.parts.clap_prepare()))

    async def _prepared(self, work: Coroutine[Any, Any, None]) -> None:
        with contextlib.suppress(Exception):  # dann liest erst der Start selbst
            await work

    async def _open_gesture(self) -> None:
        """HUD, Lied und PC; daneben, wenn eingeschaltet, die Begrüßung. Eine zweite Geste während
        der Öffnung (Wiederholung, Schläge im Lied) startet nichts neu."""
        assert self.parts.clap_start is not None
        now = self.clock()
        if self._still_opening(now):
            return
        self.abort_greeting()  # eine neue Geste ersetzt die alte Begrüßung
        self._opened = (now, self._cuts)
        opening = asyncio.ensure_future(self.parts.clap_start())
        if self.parts.greeting is not None:
            self._greet_task = asyncio.ensure_future(
                self._greet(self.parts.greeting, self._cuts, opening)
            )
            self._tasks.add(self._greet_task)
            self._greet_task.add_done_callback(self._tasks.discard)
        try:
            await opening
        except asyncio.CancelledError:
            opening.cancel()
            raise

    # ------------------------------------------------------------ Begrüßung (ADR-062)
    def _greet_free(self, cuts: int) -> bool:
        """Nur, wenn seit der Geste nichts abgebrochen wurde und niemand anderes dran ist."""
        return cuts == self._cuts and self.state is State.WAITING and not self._dictating

    async def _full_song(self, opening: "asyncio.Future[float | None]") -> None:
        """Wartet, bis das Lied volle 10 s klingt. Ohne Lied zählt die Geste; meldet es sich so
        lange gar nicht, geht es weiter (die Pause wartet dann auf den laufenden Start)."""
        loop = asyncio.get_running_loop()
        zero = loop.time()
        with contextlib.suppress(Exception):
            async with asyncio.timeout(begruessung.ANIMATION_SECONDS):
                heard = await asyncio.shield(opening)
            zero = zero if heard is None else heard
        await asyncio.sleep(max(0.0, zero + begruessung.ANIMATION_SECONDS - loop.time()))

    async def _greet(
        self, greeting: begruessung.Greeting, cuts: int, opening: "asyncio.Future[float | None]"
    ) -> None:
        await self._full_song(opening)
        if not self._greet_free(cuts):
            return
        with contextlib.suppress(Exception):  # ohne Pause fragt er trotzdem
            await asyncio.wait_for(greeting.pause(), begruessung.PAUSE_SECONDS)
        if not self._greet_free(cuts):
            return
        self._language = "de"  # feste deutsche Sätze
        try:
            await self._say(begruessung.QUESTION.format(anrede=greeting.address))
            if cuts != self._cuts:
                return
            self._greet_answer = asyncio.get_running_loop().create_future()
            self._begin_listening(State.LISTENING, begruessung.ANSWER_SECONDS)
            answer = await self._greet_answer
            self._greet_answer = None
            if cuts != self._cuts:
                return
            if answer is None:  # keine Antwort: still beenden
                self._to_waiting()
                return
            command = parse_command(answer)
            if command is not None and command in (Command.STOP, Command.EMERGENCY, Command.SLEEP):
                await self._run_command(command)
                return
            await self._say(begruessung.reply(greeting.address, answer))
            if cuts != self._cuts:
                return
            self._to_waiting()  # ab hier gelten "Hey Jarvis" und "Stopp" wieder
            problem = await greeting.open_app()
            if problem and self._greet_free(cuts):
                await self._say(problem)
                if cuts == self._cuts:
                    self._to_waiting()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # nie mit Inhalten, nie hängen bleiben
            print(f"Hinweis: Begrüßung ({type(exc).__name__}).", file=sys.stderr)
            if cuts == self._cuts:
                self._to_waiting()
        finally:
            if self._greet_task is asyncio.current_task():
                self._greet_answer = None

    def _end_greet_answer(self) -> None:
        if self._greet_answer is not None and not self._greet_answer.done():
            self._greet_answer.set_result(None)

    def abort_greeting(self) -> None:
        """Not-Aus am Core (oder eine neue Geste): die Begrüßung endet sofort."""
        self._opened = None
        task, self._greet_task = self._greet_task, None
        if task is None or task.done():
            return
        answering = self._greet_answer is not None
        task.cancel()
        self._greet_answer = None
        if answering:  # eine Antwort, die gerade erkannt wird, verfällt und geht nie zum Core
            self._cuts += 1
        if answering or self.state is State.SPEAKING:
            self.parts.sink.stop()
            self._to_waiting()

    def _collect_name(self, frame: bytes) -> None:
        """Sammelt einen Sprachfetzen und prüft ihn auf "Hey Ultron"."""
        speech = self.parts.vad.is_speech(frame)
        self._name_frames.append(frame)
        self._name_speech += speech
        self._name_quiet = 0 if speech else self._name_quiet + 1
        if not self._name_speech:
            del self._name_frames[:-NAME_PRE_ROLL]
            return
        if self._name_quiet < NAME_END_QUIET and len(self._name_frames) < NAME_MAX_FRAMES:
            return
        pcm = b"".join(self._name_frames)
        enough = self._name_speech >= NAME_MIN_SPEECH
        self._drop_name_audio()
        since = None if self._clapped_at is None else self.clock() - self._clapped_at
        armed = since is not None and since <= CLAP_WINDOW_SECONDS
        if enough and (self._name_task is None or self._name_task.done()):
            self._name_task = asyncio.ensure_future(self._check_name(pcm, armed))
            self._tasks.add(self._name_task)
            self._name_task.add_done_callback(self._tasks.discard)

    async def _check_name(self, pcm: bytes, armed: bool = False) -> None:
        assert self.parts.name_stt is not None
        try:
            found = called((await self.parts.name_stt.transcribe(pcm)).text)
            if found is None:
                return
            agent, rest = found
            armed = armed and not agent  # die Klatsch-Geste gehört Jarvis
            if not (self.state is State.WAITING or (self.resting and armed)):
                return
            speaker = self.parts.speaker
            if speaker is not None and not await asyncio.to_thread(speaker.verify, pcm):
                return
            now = self.clock()
            if self.parts.clap_start is not None and not agent:
                self._note_name(now, armed)  # "Hey Ultron", am Satzende entschieden
            if armed and self.parts.clap_start is not None:  # die Klatsch-Geste
                self._clapped_at = None
                self.parts.indicator.cue("wake")
                if self.resting:
                    self._end_rest()
                await self._open_gesture()
                return
            if not rest:
                self._start_listening(now)
                self._agent = agent
                return
            self._turn = Turn(wake_at=now)
            self._turn.utterance_end = self._turn.transcribed = now
            self.parts.indicator.cue("wake")
            self._set(State.THINKING)
            await self.handle_text(to_agent(agent, rest))
        except asyncio.CancelledError:
            raise
        except Exception:  # Erkennung gescheitert: weiter auf das Wake Word warten
            if not self.resting:
                self._to_waiting()

    def _start_listening(self, now: float, with_context: bool = False) -> None:
        """Wake Word, Doppelklatschen oder Tastenkürzel: ab jetzt zuhören."""
        self._turn = Turn(wake_at=now)
        self.parts.indicator.cue("wake")
        if self.first_wake is not None:
            offer, self.first_wake = self.first_wake, None
            self._set(State.LISTENING)  # holt das HUD nach vorn
            self._spawn(self._offer(offer))
            return
        seed: list[bytes] | None = None
        if with_context and self._ring is not None:
            seed = list(self._ring)
        if self._ring is not None:
            self._ring.clear()  # einmal verwendet, nie aufgehoben
        self._begin_listening(State.LISTENING, self.config.listen_timeout_seconds, seed)

    def _listen(self, frame: bytes, now: float) -> None:
        speech = self.parts.vad.is_speech(frame)
        self._buffer += frame
        if speech:
            self._heard = True
            if self._dictating:  # wer spricht, diktiert noch: die Ruhe-Frist beginnt neu
                self._deadline = now + self.config.dictation_idle_seconds
        ended = self._heard and self.parts.turn.feed(frame, speech)
        too_long = len(self._buffer) / 2 / SAMPLE_RATE >= self.config.max_utterance_seconds
        if ended or too_long:
            self._finish_utterance(now)
        elif not self._heard and now > self._deadline:
            self._timeout()

    def _timeout(self) -> None:
        if self._dictating:  # lange Ruhe: Diktat beenden, nicht ewig mitschreiben
            self._end_dictation()
            return
        if self._greet_answer is not None and not self._greet_answer.done():
            self._set(State.THINKING)
            self._end_greet_answer()
            return
        if self._answer is not None and not self._answer.done():
            self._set(State.THINKING)  # nicht weiter zuhören; die Bestätigung bleibt offen
            self._answer.set_result(None)
            return
        self._to_waiting()

    async def _offer(self, offer: FirstWake) -> None:
        """Erstes "Hey Jarvis": eine Ja/Nein-Frage, danach Bereitschaft (kein Folgefenster)."""
        cuts = self._cuts
        try:
            await asyncio.sleep(0.3)  # erst muss "HÖRT ZU" beim HUD ankommen
            await self._say(offer.question)
            if cuts != self._cuts:
                return
            self._answer = asyncio.get_running_loop().create_future()
            self._offering = True
            self._begin_listening(State.CONFIRM, CONFIRM_SECONDS)
            try:
                answer = await self._answer
            finally:
                self._answer = None
                self._offering = False
            if answer:
                await self._say(await asyncio.to_thread(offer.accept))
        finally:
            if cuts == self._cuts:  # sonst hat die Unterbrechung den Zustand schon gesetzt
                self._to_waiting()

    def _finish_utterance(self, now: float) -> None:
        pcm = bytes(self._buffer)
        self._buffer.clear()
        if self._turn is not None:
            self._turn.utterance_end = now
        self.parts.indicator.cue("listen_done")
        self._heard = False
        self.parts.turn.reset()
        if not self._dictating:  # beim Diktat bleibt die Anzeige "DIKTAT" und das Zuhören an
            self._set(State.THINKING)  # auch bei CONFIRM: nach einer Äußerung nicht weiter zuhören
        woken, self._woken = self._woken, False
        agent, self._agent = self._agent, ""
        self._spawn(
            self._process(pcm, self._cuts, dictation=self._dictating, woken=woken, agent=agent)
        )

    def _maybe_barge_in(self, frame: bytes, now: float) -> None:
        """Unterbrechen per Stimme (nur `barge_in = "voice"`); Wake Word wird hier ignoriert."""
        if self.config.barge_in != "voice":
            return
        user = self.parts.vad.is_speech(frame) and self._echo.is_user_speech(frame, now)
        self._speech_frames = self._speech_frames + 1 if user else 0
        if self._speech_frames >= BARGE_IN_FRAMES:
            # Zustand sofort umsetzen, damit nur EIN Unterbrechen startet.
            self._begin_listening(State.LISTENING, self.config.listen_timeout_seconds)
            self._buffer += frame
            self._heard = True
            self._hush()

    # ---------------------------------------------------------------------- Äußerungen
    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _process(
        self,
        pcm: bytes,
        cuts: int,
        dictation: bool = False,
        woken: bool = False,
        agent: str = "",
    ) -> None:
        try:
            await self._recognize_and_answer(pcm, cuts, dictation, woken, agent)
        except asyncio.CancelledError:
            raise
        except (
            Exception
        ):  # Erkennung oder Ausgabe gescheitert: nicht in DENKT/SPRICHT hängen bleiben
            if cuts != self._cuts:
                return  # inzwischen unterbrochen: der Zustand gehört schon etwas Neuem
            if self._answer is not None and not self._answer.done():
                self._answer.set_result(None)
            self._end_greet_answer()
            self._to_waiting()

    async def _recognize(self, pcm: bytes, woken: bool) -> Transcript:
        remote = self.parts.remote_stt
        if remote is None or not woken:
            return await self.parts.stt.transcribe(pcm)
        # Erst hier prüfen, dann senden: eine fremde Stimme verlässt diesen Rechner nicht.
        speaker = self.parts.speaker
        if speaker is not None and not await asyncio.to_thread(speaker.verify, pcm):
            return Transcript("")
        return await remote.transcribe(pcm)

    async def _recognize_and_answer(
        self, pcm: bytes, cuts: int, dictation: bool, woken: bool = False, agent: str = ""
    ) -> None:
        """`cuts`: Stand der Unterbrechungen, als die Äußerung zu Ende war."""
        transcript = await self._recognize(pcm, woken)
        if self._turn is not None:
            self._turn.transcribed = self.clock()
        text = transcript.text.strip()
        if self.config.language != "auto":
            self._language = self.config.language
        elif transcript.language in ("de", "en"):
            self._language = transcript.language or "de"
        # Mit Sprecherprüfung zählt nur Masters Stimme (M2.9); sonst jede.
        speaker = self.parts.speaker
        # Das Urteil rechnet das Modell: nicht in der Event-Loop, sonst steht alles still.
        if text and speaker is not None and not await asyncio.to_thread(speaker.verify, pcm):
            text = ""
        if cuts != self._cuts:  # Strg+Alt+X, während die Erkennung lief: die Äußerung entfällt
            if parse_command(text) is Command.EMERGENCY:  # nur der Not-Aus gilt immer
                await self.parts.core.stop()
            return
        if self._answer is not None and not self._answer.done():
            self._resolve_answer(text)
            return
        greet = self._greet_answer
        if greet is not None and not greet.done() and not dictation:
            if text:  # bleibt hier: nie zum Core
                greet.set_result(text)
            elif self.clock() < self._deadline:  # Geräusch oder fremde Stimme: weiter warten
                self._begin_listening(State.LISTENING, self._deadline - self.clock())
            else:
                greet.set_result(None)
            return
        if dictation:
            # Eine Äußerung, die beim Diktat aufgenommen wurde, geht NIE zum Core (ADR-023): ist
            # das Diktat inzwischen beendet, wird sie verworfen.
            if self._dictating:
                await self._dictate(text)
            return
        if not text and self._quote_round and self.clock() < self._deadline:
            # Beim Blättern raschelt es: in der Runde bis zur selben Frist weiter zuhören.
            self._begin_listening(State.LISTENING, self._deadline - self.clock())
            return
        if not text:  # nichts oder eine fremde Stimme: kein neues Folgefragen-Fenster öffnen
            self._to_waiting()
            return
        # "Hi Ultron, ..." auch im Zuhörfenster (M17.13): der Name gehört nicht zum Befehl.
        found = called(text)
        if found is not None:
            agent, text = found
            if not text:  # nur der Name: weiter zuhören
                self._start_listening(self.clock())
                self._agent = agent
                return
        if not (self._site_round or self._quote_round):  # dort zählt der Satz als Antwort
            text = to_agent(agent, text)
        await self.handle_text(text)

    async def handle_text(self, text: str, language: str | None = None) -> None:
        """Eine fertig erkannte Äußerung (auch vom Textmodus `jarvis voice text` genutzt)."""
        if language in MESSAGES:
            self._language = language or self._language
        command = parse_command(text)
        # "Abbrechen" muss die Fragen zur Webseite oder zum Buchsatz im Core beenden, sonst gilt
        # der nächste Satz als Antwort.
        if command is Command.STOP and self._quote_round:
            command, text = Command.NO, "abbrechen"
        in_round = self._site_round or self._quote_round
        if command is not None and not (command is Command.NO and in_round):
            await self._run_command(command)
            return
        self._reply = asyncio.ensure_future(self._answer_with_core(text))
        self._tasks.add(self._reply)
        self._reply.add_done_callback(self._tasks.discard)
        with contextlib.suppress(asyncio.CancelledError):
            await self._reply

    async def _run_command(self, command: Command) -> None:
        match command:
            case Command.STOP | Command.EMERGENCY:
                await self.interrupt(listen_again=False, emergency=command is Command.EMERGENCY)
            case Command.SLEEP:
                await self.interrupt(listen_again=False)
                await self._say(MESSAGES[self._language]["sleep"])
                self.sleep(rest=True)
            case Command.WHISPER_ON | Command.WHISPER_OFF:
                self.whisper = command is Command.WHISPER_ON
                self._after_reply()
            case Command.METAL_ON | Command.METAL_OFF:
                metal = command is Command.METAL_ON
                self.parts.tts.metallic = metal
                key = "voice_metal" if metal else "voice_normal"
                await self._say(MESSAGES[self._language][key])
                self._after_reply()
            case Command.DICTATION_ON:
                await self.start_dictation()
            case Command.DICTATION_OFF:  # ohne laufendes Diktat nichts zu beenden
                self._after_reply()
            case _:  # "Ja"/"Nein" ohne offene Rückfrage
                self._after_reply()

    # ------------------------------------------------------------------- Antwort des Cores
    async def _answer_with_core(self, text: str) -> None:
        self._set(State.THINKING)
        self._agent = ""
        self._site_round = False
        asked_quote = False  # erst am Ende übernehmen: bricht die Antwort ab, gilt die alte Runde
        chunker = SentenceChunker()
        spoken = 0
        aborted = False
        failed = False  # der Core meldete einen Fehler: seinen Stand kennen wir nicht mehr
        # Jeder Satz wird schon berechnet, während der vorige läuft: sonst Pausen zwischen Sätzen.
        lines: list[asyncio.Task[None]] = []
        synthesis = asyncio.Lock()  # eine Berechnung zur Zeit (espeak ist nicht threadsicher)
        # Braucht das Modell lange (Werkzeuge: bis 35 s), hört Master sonst nur Stille.
        filler = asyncio.ensure_future(self._filler(lines, synthesis))
        try:
            async with contextlib.aclosing(self.parts.core.ask(text, self.session_id)) as stream:
                async for event in stream:
                    if isinstance(event, CoreDelta | CoreConfirm | CoreError | CoreDone):
                        filler.cancel()
                    if isinstance(event, CoreDelta):
                        self._site_round = self._site_round or event.text.startswith(SITE_QUESTIONS)
                        if event.text.startswith(QUOTE_QUESTIONS):
                            self._quote_round = asked_quote = True
                        if self._turn is not None and self._turn.first_text is None:
                            self._turn.first_text = self.clock()
                        for sentence in chunker.feed(event.text):
                            spoken = self._queue_limited(sentence, spoken, lines, synthesis)
                    elif isinstance(event, CoreConfirm):
                        await self._spoken(lines)
                        await self._handle_confirm(event)
                    elif isinstance(event, CoreDone):
                        self.session_id = event.session_id or self.session_id
                    elif isinstance(event, CoreError):
                        failed = True
                        await self._spoken(lines)
                        await self._say(MESSAGES[self._language]["core_down"])
                    elif "Not-Aus" in event.message:  # CoreNotice: Abbruch durch den Not-Aus
                        aborted = True
                        self.parts.sink.stop()  # auch der gerade laufende Satz verstummt
                        break
                    else:  # Hinweise (z. B. Kontextfenster zu klein) nicht vorlesen, aber zeigen
                        with contextlib.suppress(OSError):
                            print(f"Hinweis vom Core: {event.message}", file=sys.stderr)
            if failed and self._quote_round and not asked_quote:
                # Die Runde endet hier, der Core hält sie aber noch offen: sonst gilt die nächste
                # Frage als Buchsatz.
                self._spawn(self.parts.core.voice_event("quote_end"))
            self._quote_round = asked_quote
            if not aborted:
                for sentence in chunker.flush():
                    spoken = self._queue_limited(sentence, spoken, lines, synthesis)
                await self._spoken(lines)
        except asyncio.CancelledError:
            raise
        finally:
            filler.cancel()
            for line in lines:  # Stopp oder Not-Aus: nichts weiter berechnen oder abspielen
                line.cancel()
            if self._turn is not None:
                self.turns.append(self._turn)
                del self.turns[:-MAX_TURNS]
                self._turn = None
        if aborted:  # Not-Aus von außen (Web, `jarvis stop`): nicht weiter zuhören
            self._to_waiting()
        else:
            self._after_reply()

    async def _filler(self, lines: list[asyncio.Task[None]], synthesis: asyncio.Lock) -> None:
        """Sagt nach einer Weile "Einen Moment.", vor der eigentlichen Antwort."""
        await asyncio.sleep(FILLER_AFTER_SECONDS)
        if not lines:
            self._queue_limited(MESSAGES[self._language]["moment"], 0, lines, synthesis)

    def _queue_limited(
        self,
        sentence: str,
        spoken: int,
        lines: list[asyncio.Task[None]],
        synthesis: asyncio.Lock,
    ) -> int:
        if self.whisper and spoken >= WHISPER_MAX_SENTENCES:
            return spoken
        self._set(State.SPEAKING)
        sentence = self._speaker_of(sentence)
        pitch = self.parts.pitches.get(self._agent, 1.0)
        audio = asyncio.ensure_future(self._synthesize(sentence, synthesis, pitch))
        previous = lines[-1] if lines else None
        lines.append(asyncio.ensure_future(self._play_after(previous, audio, self._agent)))
        return spoken + 1

    async def _synthesize(
        self, sentence: str, lock: asyncio.Lock, pitch: float
    ) -> list[tuple[bytes, int]]:
        async with lock:
            tts = self.parts.tts.synthesize(sentence, self._language, self.whisper, pitch)
            return [chunk async for chunk in tts]

    async def _play_after(
        self,
        previous: asyncio.Task[None] | None,
        audio: asyncio.Future[list[tuple[bytes, int]]],
        agent: str,
    ) -> None:
        try:
            if previous is not None:
                await previous
            sound = await audio
            self._show_agent(agent)
            for pcm, rate in sound:
                await self._play(pcm, rate)
        finally:
            audio.cancel()

    async def _spoken(self, lines: list[asyncio.Task[None]]) -> None:
        """Wartet, bis alles Eingereihte gesprochen ist (Fehler der Ausgabe kommen hier an)."""
        if lines:
            await lines[-1]

    async def _say(self, sentence: str) -> None:
        self._set(State.SPEAKING)
        cuts = self._cuts
        self._agent = ""
        for line in sentence.splitlines():  # Morgenmeeting: je Agent eine Zeile
            said = self._speaker_of(line)
            pitch = self.parts.pitches.get(self._agent, 1.0)
            self._show_agent(self._agent)
            async for pcm, rate in self.parts.tts.synthesize(
                said, self._language, self.whisper, pitch
            ):
                if cuts != self._cuts:  # unterbrochen: auch die restlichen Sätze entfallen
                    return
                await self._play(pcm, rate)

    async def _play(self, pcm: bytes, rate: int) -> None:
        self._set(State.SPEAKING)
        if self._turn is not None and self._turn.first_audio is None:
            self._turn.first_audio = self.clock()
        self._echo.played(pcm, self.clock(), len(pcm) / 2 / rate)
        levels = self._speaker_levels(pcm, rate) if self._reports is not None else None
        self._open_hand()
        try:
            await self.parts.sink.play(pcm, rate)
        finally:
            self._close_hand_soon()
            if levels is not None:
                levels.cancel()

    # ------------------------------------------------------------------- Handstopp (M17.10)
    def _open_hand(self) -> None:
        """Kamera an, solange wirklich Ton läuft (der Zustand SPRICHT dauert auch über eine
        Rückfrage am Bildschirm an). Aus bleibt sie im Schlafmodus und wenn er von sich aus
        spricht: erst "Hey Jarvis" sagt, dass Master da ist (ADR-041)."""
        if self.parts.hand is None or self.state is not State.SPEAKING or self._unprompted:
            return
        if self._hand_off_later is not None:
            self._hand_off_later.cancel()
            self._hand_off_later = None
        if not self._hand_on:
            self._hand_on = True
            self._report("camera", on=True)
            with contextlib.suppress(Exception):  # ohne Kamera spricht er trotzdem
                self.parts.hand.start(self._hand_raised)

    def _close_hand_soon(self) -> None:
        if self._hand_on and self._hand_off_later is None:
            loop = asyncio.get_running_loop()
            self._hand_off_later = loop.call_later(HAND_LINGER_SECONDS, self._close_hand)

    def _close_hand(self) -> None:
        if self._hand_off_later is not None:
            self._hand_off_later.cancel()
            self._hand_off_later = None
        if self._hand_on and self.parts.hand is not None:
            self._hand_on = False
            self._report("camera", on=False)
            with contextlib.suppress(Exception):
                self.parts.hand.stop()

    def _hand_raised(self) -> None:
        """Wie das Kürzel "unterbrechen", nur während er spricht; bestätigt nie etwas."""
        if self._hand_on and self.state is State.SPEAKING:
            self._spawn(self.interrupt())

    async def announce(self, text: str, own: bool = False) -> None:
        """Erinnerung, Timer oder Wecker vorlesen (M4.13). Unterbricht nie: wartet, bis gerade
        nichts gehört, gedacht, gesprochen oder diktiert wird (höchstens ANNOUNCE_WAIT_STEPS
        halbe Sekunden), und spricht dann. Bei Stummschaltung spricht er auch (ein Wecker soll
        wecken), das Mikrofon bleibt dabei zu. In der Ruhe nach "Gute Nacht" nur `own`; die Ruhe
        gilt danach weiter."""
        for _ in range(ANNOUNCE_WAIT_STEPS):
            if self.state in (State.WAITING, State.SLEEP) and not self._dictating:
                break
            await asyncio.sleep(0.5)
        if self.resting and not own:  # in der Ruhe nur, was Master selbst gestellt hat
            return
        sleeping = self.state is State.SLEEP
        self.parts.indicator.cue("wake")
        self._unprompted = True
        try:
            await self._say(spoken_reminder(text))
        finally:
            self._unprompted = False
        if not sleeping and self.state is State.SPEAKING:
            self._to_waiting()

    def _after_reply(self) -> None:
        """Nach der Antwort: Folgefrage ohne Wake Word, sonst zurück zum Warten."""
        if self.state is State.SLEEP:
            return
        seconds = self.config.follow_up_seconds
        if self._quote_round:
            seconds = max(seconds, QUOTE_LISTEN_SECONDS)
        if seconds > 0:
            self.parts.indicator.cue("listen")
            self._begin_listening(State.LISTENING, seconds)
        else:
            self._to_waiting()

    # ---------------------------------------------------------------------- Diktat (M2.12)
    async def start_dictation(self) -> None:
        """Diktiermodus: das Gesprochene wird als Text in das aktive Fenster getippt (nur
        Zeichen, nie Enter/Tab/Steuerzeichen, keine Zwischenablage). Endet mit "Diktat Ende",
        dem Tastenkürzel, bei Fensterwechsel, bei langer Ruhe, beim Schlafmodus."""
        if self.parts.typer is None:
            await self._say(MESSAGES[self._language]["no_dictation"])
            self._after_reply()
            return
        self._end_greet_answer()
        self._dictating = True
        window = self.parts.window
        self._dictation_window = window.current() if window is not None else None
        self.parts.indicator.cue("wake")
        self._begin_listening(State.DICTATION, self.config.dictation_idle_seconds)
        await self.parts.core.voice_event("dictation_start")

    def _end_dictation(self) -> None:
        """Beendet das Diktat sofort; der Audit-Eintrag (nur Ereignis, nie Text) folgt."""
        if not self._dictating:
            return
        self._dictating = False
        self._dictation_window = None
        self.parts.indicator.cue("listen_done")
        self._to_waiting()
        self._spawn(self.parts.core.voice_event("dictation_end"))

    def toggle_dictation(self) -> None:
        """Tastenkürzel: Diktat an oder aus."""
        if self._dictating:
            self._end_dictation()
        elif self.state in (State.WAITING, State.LISTENING):
            self._spawn(self.start_dictation())

    async def _dictate(self, text: str) -> None:
        command = parse_command(text) if text else None
        if command is Command.SLEEP:
            self._end_dictation()
            self.sleep(rest=True)
            return
        if command in (Command.DICTATION_OFF, Command.STOP, Command.EMERGENCY):
            self._end_dictation()
            return
        window = self.parts.window
        if window is not None and window.current() != self._dictation_window:
            self._end_dictation()  # anderes Fenster: nichts tippen, das Diktat endet
            return
        clean = "".join(ch for ch in text if ch.isprintable())[:MAX_TEXT_CHARS].strip()
        if clean and self.parts.typer is not None:
            self.parts.typer.type(clean + " ")
        self._deadline = self.clock() + self.config.dictation_idle_seconds

    # ------------------------------------------------------------------ Rückfragen
    async def _handle_confirm(self, event: CoreConfirm) -> None:
        allowed = (
            event.voice_allowed
            if event.voice_allowed is not None
            else event.risk == "WRITE_REVERSIBLE"  # älterer Core ohne das Feld
        )
        # Per Stimme nur mit Sprecherprüfung (ADR-023); welche Rückfragen, sagt der Core (ADR-025).
        voice_ok = self.config.confirm_by_voice and self.parts.speaker is not None and allowed
        execute = event.risk == "IRREVERSIBLE"
        await self._say(f"{event.preview} {event.question}")
        if not voice_ok:
            await self._say(MESSAGES[self._language]["screen"])
            return
        if execute:
            await self._say(MESSAGES[self._language]["execute"])
        self._answer = asyncio.get_running_loop().create_future()
        self._needs_execute = execute
        self._begin_listening(State.CONFIRM, CONFIRM_SECONDS)
        try:
            answer = await self._answer
        finally:
            self._answer = None
            self._needs_execute = False
        if answer is None:
            await self._say(MESSAGES[self._language]["screen"])
            return
        phrase = ("ausfuehren" if execute else "bestaetigt") if answer else None
        if not await self.parts.core.confirm(event.id, answer, by_voice=True, phrase=phrase):
            await self._say(MESSAGES[self._language]["screen"])  # abgelehnt oder schon erledigt

    def _resolve_answer(self, text: str) -> None:
        command = parse_command(text) if text else None
        answer: bool | None = None
        if command is Command.EXECUTE or (command is Command.YES and not self._needs_execute):
            answer = True  # bei Unumkehrbarem zählt nur "Ja, ausführen"
        elif command is Command.NO:
            answer = False
        if self._offering:  # harmlose Frage: ein schlichtes "Ja" genügt
            words = normalize(text).split()
            answer = bool(words) and words[0] in AGREE
        if self._answer is not None and not self._answer.done():
            self._answer.set_result(answer)

    # -------------------------------------------------------------------- Steuerung
    async def interrupt(self, listen_again: bool = False, emergency: bool = False) -> None:
        """Unterbrechen (Tastenkürzel, "Stopp"): Ausgabe verstummt sofort und die eigene
        Anfrage wird beendet (der Strom wird geschlossen, der Core bricht sie dann ab). Den
        Not-Aus des Cores, der ALLE Anfragen aller Geräte abbricht, löst nur die Phrase "Not-Aus"
        aus (`emergency=True`)."""
        if self.parts.clap_cancel is not None:
            self.parts.clap_cancel()
        if self.state is State.SLEEP:  # am Zustand nichts ändern, nur verstummen
            self._hush()
            return
        self._end_dictation()
        await self._cut_off(emergency)
        if listen_again:
            self._begin_listening(State.LISTENING, self.config.listen_timeout_seconds)
        else:
            self._to_waiting()

    async def _cut_off(self, emergency: bool = False) -> None:
        self._hush()
        if emergency:
            await self.parts.core.stop()

    def _hush(self) -> None:
        """Verstummen und alles Laufende verwerfen, auch eine offene Rückfrage."""
        self._cuts += 1
        self.parts.sink.stop()
        reply = self._reply
        if reply is not None and not reply.done() and reply is not asyncio.current_task():
            reply.cancel()
        if self._answer is not None and not self._answer.done():
            self._answer.set_result(None)  # sonst gälte der nächste Satz als Antwort darauf
        self._end_greet_answer()
        self._speech_frames = 0

    def sleep(self, rest: bool = False) -> None:
        """Mikrofon ganz schließen (harte Stummschaltung): nur `wake()` weckt. `rest` ("Gute
        Nacht") mit Klatschstart: stattdessen Ruhe, das Mikrofon bleibt fürs Klatschen offen."""
        self._set_resting(rest and self.parts.clap_start is not None)
        self.parts.sink.stop()
        current = asyncio.current_task()
        for task in list(self._tasks):  # laufende Antwort und Erkennung enden mit dem Mikrofon
            if task is not current:
                task.cancel()
        self._end_dictation()  # erst danach: sein Audit-Ereignis darf nicht mit abgebrochen werden
        if self._ring is not None:
            self._ring.clear()  # nichts vom Mitgehörten bleibt im Schlaf zurück
        if self.parts.clap is not None:
            self.parts.clap.reset()
        self._clapped_at = None
        self._after_clap.clear()
        if self.parts.clap_cancel is not None:
            self.parts.clap_cancel()
        self._set(State.SLEEP)
        if self.resting and self.parts.clap_rest is not None:
            self._spawn(self.parts.clap_rest())

    def wake(self) -> None:
        """Tastenkürzel: aus dem Schlaf aufwecken (Mikrofon wird wieder geöffnet)."""
        if self.resting:  # das Mikrofon ist schon offen
            self._end_rest()
            return
        self._wake_event.set()
        if self.state is not State.SLEEP:
            self._to_waiting()

    # ------------------------------------------------------------- Tastenkürzel (M2.13)
    def trigger_listen(self) -> None:
        """Tastenkürzel "zuhören": wie das Wake Word, weckt auch aus dem Schlaf und beendet
        eine laufende Antwort."""
        if self.resting:
            self._end_rest()
            self._start_listening(self.clock())
        elif self.state is State.SLEEP:
            self._listen_after_wake = True
            self.wake()
        elif self.state is State.WAITING:
            self._start_listening(self.clock())
        elif self.state in (State.THINKING, State.SPEAKING):
            self._spawn(self.interrupt(listen_again=True))

    def toggle_mute(self) -> None:
        """Tastenkürzel "stumm": Mikrofon ganz schließen oder wieder öffnen."""
        if self.resting:  # stumm heißt zu: aus der Ruhe in den harten Schlaf
            self.sleep()
        elif self.state is State.SLEEP:
            self.wake()
        else:
            self.sleep()

    def request_interrupt(self) -> None:
        """Tastenkürzel "unterbrechen" (aus dem Thread-sicheren Aufruf der Event-Loop)."""
        self._spawn(self.interrupt())

    def latency(self) -> dict[str, float]:
        """Mittelwerte der gemessenen Stufen über alle Runden (nur Zeiten)."""
        sums: dict[str, list[float]] = {}
        for turn in self.turns:
            for name, value in turn.stages().items():
                sums.setdefault(name, []).append(value)
        return {name: round(sum(v) / len(v), 3) for name, v in sums.items()}
