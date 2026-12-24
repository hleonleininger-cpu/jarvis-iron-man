"""Befehle `jarvis voice ...`. Die schweren Sprachpakete werden erst hier und nur bei Bedarf
geladen; der Core läuft ohne sie. Block A: `status` und `text` (Gesprächslogik ohne Mikrofon)."""

import asyncio
import importlib.util
import sys
from collections.abc import AsyncIterator

import httpx2
import typer

from jarvis_core.config import Settings
from jarvis_voice.cli_parts import ConsoleIndicator, NeverWake, NoSource, NullSink, core_client
from jarvis_voice.protocols import MicrophoneLost, State
from jarvis_voice.session import Parts, VoiceSession
from jarvis_voice.turn import EnergyVad, SilenceTurnDetector

# Pakete der Gruppe `voice` (Import-Name -> Zweck); fehlt eines, sagt `status` es.
PACKAGES = {
    "numpy": "Signalverarbeitung",
    "sounddevice": "Mikrofon und Lautsprecher",
    "onnxruntime": "Modelle ausführen",
    "openwakeword": "Wake Word",
    "faster_whisper": "Spracherkennung",
    "piper": "Sprachausgabe",
    "sherpa_onnx": "Sprecherkennung",
    "pynput": "Tastenkürzel und Diktat",
}


class PrintTts:
    """Textmodus: statt zu sprechen wird der Satz ausgegeben."""

    metallic = False

    async def synthesize(
        self, text: str, language: str, whisper: bool, pitch: float = 1.0
    ) -> AsyncIterator[tuple[bytes, int]]:
        suffix = " (flüsternd)" if whisper else ""
        typer.echo(f"JARVIS [{language}]{suffix}: {text}")
        return
        yield b"", 0  # macht daraus einen Generator


class TextStt:
    async def transcribe(self, pcm: bytes) -> object:  # im Textmodus nie aufgerufen
        raise RuntimeError("Der Textmodus hat keine Spracherkennung.")


def installed_packages() -> dict[str, bool]:
    return {name: importlib.util.find_spec(name) is not None for name in PACKAGES}


def status(settings: Settings) -> None:
    config = settings.voice
    typer.echo(
        f"Sprachclient: {'eingeschaltet' if config.enabled else 'aus (jarvis.toml [voice])'}"
    )
    typer.echo(f"Core-Adresse: {config.core_url}")
    typer.echo(
        f"Sprache: {config.language}, Unterbrechen: {config.barge_in}, "
        f"Folgefrage: {config.follow_up_seconds:g} s, Bestätigen per Stimme: "
        f"{'ja' if config.confirm_by_voice else 'nein'}"
    )
    try:
        reply = httpx2.get(f"{config.core_url}/health", timeout=3.0, trust_env=False)
        typer.echo(f"Core: erreichbar ({reply.status_code})")
    except httpx2.HTTPError:
        typer.echo("Core: nicht erreichbar (läuft `jarvis serve`?)")
    from jarvis_voice.speaker import profile_path

    typer.echo(
        f"Sprecherprüfung: {'an' if config.speaker_check else 'aus'}, Profil "
        f"{'vorhanden' if profile_path(settings.data_dir).is_file() else 'nicht angelernt'}"
    )
    typer.echo("Pakete (uv sync --extra voice):")
    for name, present in installed_packages().items():
        typer.echo(f"  {'ja  ' if present else 'fehlt'} {name}: {PACKAGES[name]}")


def text_mode(settings: Settings) -> None:
    """Gesprächslogik ohne Mikrofon: jede eingetippte Zeile gilt als gesprochene Äußerung. So
    lässt sich der Weg zum Core (Kanal "voice", kurze Antworten, Folgefragen) ausprobieren."""
    config = settings.voice
    client = core_client(settings)

    async def loop() -> None:
        session = VoiceSession(
            Parts(
                NoSource(), NullSink(), NeverWake(), EnergyVad(),
                SilenceTurnDetector(config.end_silence_seconds), TextStt(),  # pyright: ignore[reportArgumentType]
                PrintTts(), client, ConsoleIndicator(),
            ),
            config,
        )  # fmt: skip
        typer.echo(
            "Textmodus: Zeile eingeben (Strg+D beendet). Befehle: stopp, gute nacht, flüstere."
        )
        try:
            while line := await asyncio.to_thread(sys.stdin.readline):
                if line.strip():
                    await session.handle_text(line.strip())
                    if session.state is State.SLEEP:
                        typer.echo("(Schlafmodus: im Textmodus ohne Wirkung, weiter mit Eingabe)")
                        session.state = State.WAITING
        finally:
            await client.aclose()
            await session.shutdown()

    asyncio.run(loop())


def setup_command(settings: Settings, only: list[str], yes: bool) -> None:
    from jarvis_voice.models import ModelError
    from jarvis_voice.run import models_dir
    from jarvis_voice.setup import default_keys, run_setup

    voice = settings.voice
    try:
        keys = (
            tuple(only)
            if only
            else default_keys(
                voice.tts_voice_de, voice.tts_voice_en, voice.stt_model, voice.language
            )
        )
    except ModelError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    ok = run_setup(
        models_dir(settings), keys, typer.echo,
        (lambda _q: True) if yes else (lambda q: typer.confirm(q, default=False)),
    )  # fmt: skip
    if not ok:
        raise typer.Exit(1)


def doctor_command(settings: Settings, deep: bool) -> None:
    from jarvis_voice.doctor import run_doctor

    checks = run_doctor(settings, deep)
    for check in checks:
        typer.echo(f"{'OK    ' if check.ok else 'FEHLT '} {check.name}: {check.detail}")
    if not all(c.ok for c in checks):
        raise typer.Exit(1)


def bench_command(settings: Settings, runs: int) -> None:
    from jarvis_voice.doctor import TARGET_FIRST_SOUND_SECONDS, estimate_first_sound, measure
    from jarvis_voice.engines import MissingPackage
    from jarvis_voice.models import ModelError

    try:
        stages = measure(settings, runs)
    except (ModelError, MissingPackage, ValueError) as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    for name, value in stages.items():
        typer.echo(f"{name:24} {value * 1000:9.1f} ms")
    total = estimate_first_sound(stages)
    seconds = stages.get("stt_aufnahme_sekunden", 0.0)
    if seconds:
        typer.echo(f"Erkennung: {stages.get('stt_je_aufnahme', 0.0) / seconds:.2f} x Echtzeit")
    if "core_erster_text" not in stages:
        typer.echo(
            "Hinweis: Der Core war nicht erreichbar (jarvis serve?). Die Zeit bis zum ersten Satz "
            "des Modells fehlt in der Schätzung; mit einem lokalen Modell kommen typisch 2 bis "
            "8 Sekunden dazu."
        )
    verdict = "erreicht" if total <= TARGET_FIRST_SOUND_SECONDS else "NICHT erreicht"
    typer.echo(
        f"Geschätzt vom Satzende bis zum ersten Ton: {total:.1f} s "
        f"(Ziel auf CPU: höchstens {TARGET_FIRST_SOUND_SECONDS:.0f} s) - {verdict}"
    )


SPEAKER_PROMPTS = (
    "Heute ist ein guter Tag, um etwas Neues zu lernen.",
    "Bitte lies mir die Nachrichten von heute Morgen vor.",
    "Der schnelle braune Fuchs springt über den faulen Hund.",
    "Wie wird das Wetter morgen in Dortmund und am Wochenende?",
    "Stelle bitte einen Wecker für sieben Uhr dreißig.",
)
ENROLL_SECONDS = 7.0


def speaker_enroll_command(settings: Settings) -> None:
    """Nimmt Masters Stimme auf (5 Sätze) und speichert NUR den Vektor, nie das Audio."""
    from jarvis_voice.engines.speaker_sherpa import SherpaEmbedder
    from jarvis_voice.models import ModelError, load_registry, model_path
    from jarvis_voice.run import models_dir
    from jarvis_voice.speaker import ProfileError, average, cosine, profile_path, save_profile

    directory = models_dir(settings)
    try:
        model = model_path(
            directory, load_registry()["speaker_titanet"], "nemo_en_titanet_small.onnx"
        )
    except ModelError:
        typer.echo("Das Sprechermodell fehlt. Laden mit: jarvis voice setup --nur speaker_titanet")
        raise typer.Exit(1) from None
    embedder = SherpaEmbedder(model)

    async def record_all() -> list[bytes]:
        from jarvis_voice.engines.audio_sounddevice import SoundDeviceSource

        source = SoundDeviceSource(settings.voice.mic_device)
        clips: list[bytes] = []
        for index, sentence in enumerate(SPEAKER_PROMPTS, 1):
            typer.echo(f'\n{index}/{len(SPEAKER_PROMPTS)}: Lies in Ruhe vor:\n  "{sentence}"')
            await asyncio.to_thread(input, "Enter drücken, dann sprechen ... ")
            await source.open()
            audio = bytearray()
            typer.echo(f"● NIMMT AUF ({ENROLL_SECONDS:.0f} s) ...")
            end = asyncio.get_running_loop().time() + ENROLL_SECONDS
            async for frame in source.frames():
                audio += frame
                if asyncio.get_running_loop().time() >= end:
                    break
            source.close()
            clips.append(bytes(audio))
        return clips

    try:
        clips = asyncio.run(record_all())
    except MicrophoneLost:
        typer.echo("Fehler: Das Mikrofon liefert keinen Ton mehr. Ist es verbunden?", err=True)
        raise typer.Exit(1) from None
    vectors = [embedder.embed(clip) for clip in clips]
    try:
        profile = average(vectors)
    except ProfileError as exc:
        typer.echo(f"Fehler: {exc}", err=True)
        raise typer.Exit(1) from None
    scores = [cosine(v, profile) for v in vectors]
    save_profile(profile_path(settings.data_dir), profile, embedder.model_name)
    typer.echo(
        f"Gespeichert (nur der Vektor, kein Audio). Ähnlichkeit deiner Aufnahmen zum Profil: "
        f"kleinste {min(scores):.2f}, Mittel {sum(scores) / len(scores):.2f}. "
        f"Die Schwelle (speaker_threshold, jetzt {settings.voice.speaker_threshold:.2f}) sollte "
        f"darunter liegen; einschalten mit speaker_check = true."
    )


def speaker_forget_command(settings: Settings) -> None:
    from jarvis_voice.speaker import delete_profile, profile_path

    gone = delete_profile(profile_path(settings.data_dir))
    typer.echo("Sprecherprofil gelöscht." if gone else "Es gab kein Sprecherprofil.")
