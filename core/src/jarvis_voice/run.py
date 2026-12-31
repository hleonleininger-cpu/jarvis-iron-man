"""`jarvis voice run`: baut die Sitzung aus den echten Engines und lässt sie laufen."""

import asyncio
import contextlib
import functools
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import VoiceConfig
from jarvis_voice import begruessung, klatschstart, wecken
from jarvis_voice.clap import ClapDetector, ClapNotes
from jarvis_voice.cli_parts import ConsoleIndicator, NeverWake, NoSource, NullSink, core_client
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.engines import MissingPackage
from jarvis_voice.fernaktionen import Executor, serve_actions
from jarvis_voice.foto import Photographer
from jarvis_voice.hotkeys import HotkeyListener
from jarvis_voice.models import (
    LANGUAGE_VOICES,
    ModelEntry,
    ModelError,
    load_registry,
    model_path,
    verify,
    voice_entry,
)
from jarvis_voice.protocols import (
    AudioSink,
    AudioSource,
    DeviceMissing,
    HandWatcher,
    SpeakerGate,
    TextTyper,
    WakeWordDetector,
    WindowWatcher,
)
from jarvis_voice.remote_stt import RemoteStt
from jarvis_voice.session import FirstWake, Parts, VoiceSession
from jarvis_voice.speaker import ProfileError, load_profile, profile_path

if TYPE_CHECKING:
    from jarvis_voice.engines.whisper import FasterWhisperStt

# Vorwissen für "Hey Ultron" und das Team: die Namen und die Sätze, die danach wichtig sind.
NAME_HINT = "Hey Ultron, Bildschirm lesen aus. Hey Astra, hey Neon, hey Qwen, hey Athena, stopp."


def models_dir(settings: Settings) -> Path:
    path = settings.voice.models_dir
    return path if path.is_absolute() else settings.data_dir / path


def load_stt(settings: Settings) -> "FasterWhisperStt | None":
    """Nur die Spracherkennung (Telegram, Discord, Geräte am PC). None, wenn Pakete oder Modell
    fehlen (`jarvis voice setup`)."""
    from jarvis_voice.engines.whisper import FasterWhisperStt

    config = settings.voice
    key = f"whisper_{config.stt_model}"
    try:
        registry = load_registry()
        if key not in registry:
            return None
        return FasterWhisperStt(
            model_path(models_dir(settings), registry[key]),
            config.stt_device,
            "float16" if config.stt_device == "cuda" else "int8",
            None if config.language == "auto" else config.language,
        )
    except (MissingPackage, ModelError):
        return None


class AudioIndicator(ConsoleIndicator):
    """Konsolenanzeige plus kurze Hinweistöne über den Lautsprecher."""

    def __init__(self, sink: object) -> None:
        self._sink = sink

    def cue(self, name: str) -> None:
        beep = getattr(self._sink, "beep", None)
        if callable(beep):
            beep(name)


def build_speaker(
    settings: Settings, directory: Path, registry: dict[str, ModelEntry]
) -> SpeakerGate:
    """Sprecherprüfung (M2.9): Modell und angelerntes Profil müssen da sein."""
    from jarvis_voice.engines.speaker_sherpa import SherpaEmbedder, SherpaSpeakerGate

    model = model_path(directory, registry["speaker_titanet"], "nemo_en_titanet_small.onnx")
    try:
        profile, name = load_profile(profile_path(settings.data_dir))
    except ProfileError as exc:
        raise ModelError(str(exc)) from None
    if (
        name != model.name
    ):  # das Profil stammt von einem anderen Modell: Vektoren sind nicht vergleichbar
        raise ModelError(
            f"Das Sprecherprofil gehört zum Modell {name}, geladen ist {model.name}. "
            "Neu anlernen mit: jarvis voice anlernen"
        )
    return SherpaSpeakerGate(SherpaEmbedder(model), profile, settings.voice.speaker_threshold)


def name_filter(
    config: VoiceConfig, directory: Path, registry: dict[str, ModelEntry]
) -> "FasterWhisperStt | None":
    """Das kleine Whisper-Modell vor dem großen, für "Hey Ultron" (sonst hört das große jeden Satz
    im Raum). None, wenn es nichts spart oder nicht da ist: dann läuft es wie ohne."""
    small = registry["whisper_base"]
    if config.stt_device != "cpu" or config.stt_model == "base" or verify(directory, small):
        return None
    from jarvis_voice.engines.whisper import FasterWhisperStt

    return FasterWhisperStt(model_path(directory, small), language="de", threads=1)


def _note_wake(settings: Settings) -> None:
    AuditLog(settings.audit_db_path).record_tool_call(
        channel="voice", model="-", tool="pc_wecken", risk="WRITE_LOCAL",
        decision="ALLOW", status="ok",
    )  # fmt: skip


def build_hands(config: VoiceConfig) -> HandWatcher | None:
    """Handstopp (M17.10), nur auf Wunsch und nur am Mac. Fehlt etwas, spricht JARVIS ohne ihn."""
    if not config.hand_stop:
        return None
    if sys.platform != "darwin":
        print("Hinweis: Handstopp gibt es nur am Mac.", file=sys.stderr)
        return None
    from jarvis_voice.hand import CameraHands
    from mcp_servers.camera import mac  # lokal: nur mit eingeschaltetem Handstopp

    try:
        return CameraHands(mac.helper_program(mac.HAND_SOURCE, "hand"))
    except (mac.CameraError, OSError):
        print("Hinweis: Handstopp ist aus (Command Line Tools fehlen).", file=sys.stderr)
        return None


def build_parts(settings: Settings, with_audio: bool = True) -> Parts:
    """Setzt alle Engines zusammen. Wirft ModelError oder MissingPackage mit deutscher Meldung."""
    from jarvis_voice.engines.piper_tts import PiperTts
    from jarvis_voice.engines.silero import SileroVad
    from jarvis_voice.engines.smart_turn import SmartTurnDetector
    from jarvis_voice.engines.wake_openwakeword import OpenWakeWordDetector
    from jarvis_voice.engines.whisper import FasterWhisperStt

    config = settings.voice
    directory = models_dir(settings)
    registry = load_registry()
    whisper_key = f"whisper_{config.stt_model}"
    if whisper_key in registry:
        whisper_dir = model_path(directory, registry[whisper_key])
    else:  # eigenes Modell: Ordner models_dir/whisper-<name> (CTranslate2-Format)
        whisper_dir = directory / f"whisper-{config.stt_model}"
        needed = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
        if not all((whisper_dir / name).is_file() for name in needed):
            raise ModelError(f"Das Modell '{config.stt_model}' liegt nicht in {whisper_dir}.")
    wake = registry["wake_word"]
    if with_audio:
        from jarvis_voice.engines.audio_sounddevice import SoundDeviceSink, SoundDeviceSource

        output = SoundDeviceSink(config.speaker_device)
        sink: AudioSink = output
        source: AudioSource = SoundDeviceSource(config.mic_device, output)
    else:  # Funktionsprobe und Messung brauchen keine Audiogeräte
        source, sink = NoSource(), NullSink()
    try:
        detector: WakeWordDetector = OpenWakeWordDetector(
            model_path(directory, wake, "hey_jarvis_v0.1.onnx"),
            model_path(directory, wake, "melspectrogram.onnx"),
            model_path(directory, wake, "embedding_model.onnx"),
            config.wake_threshold,
        )
    except MissingPackage:
        if with_audio:
            raise
        detector = NeverWake()  # nur Funktionsprobe/Messung auf Systemen ohne das Wake-Word-Paket
    # Englische Stimme optional: fehlt sie, bleibt die deutsche (Fehler erst bei Englisch).
    german = voice_entry(registry, config.tts_voice_de)
    voices = {"de": model_path(directory, german, f"{config.tts_voice_de}.onnx")}
    english = voice_entry(registry, config.tts_voice_en)
    if not verify(directory, english):
        voices["en"] = model_path(directory, english, f"{config.tts_voice_en}.onnx")
    extra = LANGUAGE_VOICES.get(config.language)
    if extra is not None:  # Hindi, Portugiesisch: ohne die Stimme nicht starten
        entry = voice_entry(registry, extra)
        voices[config.language] = model_path(directory, entry, f"{extra}.onnx")
    speaker = build_speaker(settings, directory, registry) if config.speaker_check else None
    core = core_client(settings)
    typer: TextTyper | None = None
    watcher: WindowWatcher | None = None
    if with_audio:  # Tippen und Fensterwechsel nur im echten Betrieb
        try:
            from jarvis_voice.engines.typer_pynput import PynputTyper
            from jarvis_voice.engines.window_foreground import ForegroundWatcher

            typer, watcher = PynputTyper(), ForegroundWatcher()
        except MissingPackage:
            typer = None  # ohne pynput kein Diktat (und keine Tastenkürzel)
    gesture = prepare = pc = hide = greeting = None
    if with_audio and klatschstart.enabled(config, sys.platform):
        pc = wecken.PcOpener(
            config.pc_wecken_mac,
            config.pc_wecken_router,
            note=functools.partial(_note_wake, settings),
        )
        gesture = functools.partial(klatschstart.open_all, core, pc)
        prepare = core.prepare_song
        core.on_stop = pc.cancel
        hide = functools.partial(klatschstart.hide_all, core)
        greeting = begruessung.build(settings, core)
    return Parts(
        source=source,
        sink=sink,
        wake=detector,
        vad=SileroVad(model_path(directory, registry["silero_vad"], "silero_vad.onnx")),
        turn=SmartTurnDetector(
            model_path(directory, registry["smart_turn"], "smart-turn-v3.2-cpu.onnx"),
            max_silence=max(config.end_silence_seconds, 0.5) + 1.2,
        ),
        stt=(
            stt := FasterWhisperStt(
                whisper_dir,
                config.stt_device,
                "float16" if config.stt_device == "cuda" else "int8",
                None if config.language == "auto" else config.language,
            )
        ),
        name_stt=(
            stt.with_hint(NAME_HINT, name_filter(config, directory, registry))
            if config.wake_ultron
            else None
        ),
        tts=PiperTts(voices, config.tts_pitch, config.tts_metallic),
        core=core,
        pitches=settings.team_pitches(),
        indicator=AudioIndicator(sink),
        speaker=speaker,
        remote_stt=RemoteStt(core, stt) if config.erkennung_am_pc else None,
        typer=typer,
        window=watcher,
        clap=(
            ClapDetector(
                config.clap_threshold,
                ClapNotes(functools.partial(print, flush=True)) if config.klatsch_messen else None,
            )
            if with_audio and (config.clap_wake or gesture is not None)
            else None
        ),
        clap_start=gesture,
        clap_prepare=prepare,
        clap_cancel=None if pc is None else pc.cancel,
        clap_rest=hide,
        greeting=greeting,
        hand=build_hands(config) if with_audio else None,
    )


def start_hotkeys(settings: Settings, session: VoiceSession) -> "HotkeyListener | None":
    """Globale Tastenkürzel (M2.13). Ohne pynput läuft der Client ohne sie weiter."""
    from jarvis_voice.hotkeys import HotkeyListener

    config = settings.voice
    actions = {
        config.hotkey_listen: session.trigger_listen,
        config.hotkey_mute: session.toggle_mute,
        config.hotkey_interrupt: session.request_interrupt,
        config.hotkey_dictation: session.toggle_dictation,
    }
    bindings = {combo: action for combo, action in actions.items() if combo}
    if not bindings:
        return None
    listener = HotkeyListener(bindings, asyncio.get_running_loop())
    try:
        listener.start()
    except MissingPackage as exc:
        print(f"Hinweis: Tastenkürzel sind aus ({exc})", file=sys.stderr)
        return None
    except Exception as exc:  # z. B. kein Zugriff auf die Tastatur (Berechtigung)
        print(f"Hinweis: Tastenkürzel sind aus ({type(exc).__name__}).", file=sys.stderr)
        return None
    return listener


async def serve_device(settings: Settings, core: object) -> None:
    """Aktionen des PCs auf diesem Rechner (ADR-053), nur wenn hier welche erlaubt sind."""
    config = settings.voice
    if not (config.aktionen or config.kamera_an_pc) or not isinstance(core, HttpCoreClient):
        return
    audit = AuditLog(settings.audit_db_path)
    executor = Executor(actions=config.aktionen, apps=config.aktion_apps, audit=audit)
    photographer = Photographer(core, audit) if config.kamera_an_pc else None
    await serve_actions(core, executor, photographer)


async def announce_reminders(core: object, session: VoiceSession) -> None:
    """Liest fällige Erinnerungen, Timer und Wecker vor (M4.13), solange der Client läuft."""
    reminders = getattr(core, "reminders", None)
    if not callable(reminders):
        return
    stream: AsyncIterator[str] = reminders()  # pyright: ignore[reportAssignmentType]
    async for text in stream:
        try:
            await session.announce(text, own=getattr(text, "own", False))
        except Exception as exc:  # Vorlesen gescheitert: weiter zuhören, nicht abstürzen
            print(f"Hinweis: Erinnerung nicht vorgelesen ({type(exc).__name__}).", file=sys.stderr)


def _open_on_pc() -> str:
    from mcp_servers.pcnode import server  # lokal: nur beim Mac mit eingerichtetem PC

    result = server.hud_data(server.http_send)
    return "Ist offen." if result.get("ok") is True else "Der PC antwortet nicht."


async def run(settings: Settings, echo: object) -> None:
    del echo
    if not settings.voice.enabled:
        raise ValueError(
            "Der Sprachclient ist aus. In jarvis.toml unter [voice] enabled = true setzen."
        )
    parts = build_parts(settings)
    session = VoiceSession(parts, settings.voice)
    _abort_on_emergency_stop(parts, session)
    if os.environ.get("JARVIS_FRAGE_PC") == "1":  # setzt jarvis-start.command beim leisen Start
        session.first_wake = FirstWake("Soll ich JARVIS auch auf dem PC öffnen?", _open_on_pc)
    # Modelle vorab laden, damit die erste Antwort nicht auf das Laden warten muss.
    await asyncio.to_thread(parts.stt.warm_up)  # type: ignore[attr-defined]
    await asyncio.to_thread(parts.tts.warm_up)  # type: ignore[attr-defined]
    hotkeys = start_hotkeys(settings, session)
    announcer = asyncio.create_task(announce_reminders(parts.core, session))
    device = asyncio.create_task(serve_device(settings, parts.core))
    print(
        'Bereit. Sage "Hey Jarvis"'
        + (
            ', "Hey Ultron" oder ein Name aus dem Team, z. B. "Hey Athena"'
            if settings.voice.wake_ultron
            else ""
        )
        + '. Beenden mit Strg+C, schlafen mit "Gute Nacht".',
        file=sys.stderr,
    )
    try:
        await session.run()
    finally:
        announcer.cancel()
        if parts.clap_cancel is not None:
            parts.clap_cancel()
        device.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await device
        if hotkeys is not None:
            hotkeys.stop()
        with contextlib.suppress(Exception):
            await parts.core.aclose()  # type: ignore[attr-defined]


def _abort_on_emergency_stop(parts: Parts, session: VoiceSession) -> None:
    """Der Not-Aus am Core beendet neben dem Wecken auch die Begrüßung (ADR-062)."""
    core = parts.core
    if parts.clap_start is None or not isinstance(core, HttpCoreClient):
        return
    before = core.on_stop

    def stop() -> None:
        if before is not None:
            before()
        session.abort_greeting()

    core.on_stop = stop


def main(settings: Settings) -> None:
    try:
        asyncio.run(run(settings, None))
    except (ModelError, MissingPackage, ValueError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        # 2: ein neuer Versuch hilft nicht (siehe cli/wache.py). Ein Gerät kann gleich da sein.
        raise SystemExit(1 if isinstance(exc, DeviceMissing) else 2) from None
    except KeyboardInterrupt:
        print("Beendet.", file=sys.stderr)
