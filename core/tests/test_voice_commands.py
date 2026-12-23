"""Sprachbefehle, wie man sie wirklich sagt (Masters Sprachtest vom 22.12.)."""

import pytest

from jarvis_core.config.settings import VoiceConfig
from jarvis_voice.commands import Command, parse_command
from jarvis_voice.models import load_registry
from jarvis_voice.setup import default_keys


@pytest.mark.parametrize(
    ("said", "command"),
    [
        ("Flüstermodus an.", Command.WHISPER_ON),
        ("Flüster Modus an", Command.WHISPER_ON),
        ("Aktiviere den Flüstermodus", Command.WHISPER_ON),
        ("Schalte den Flüstermodus ein.", Command.WHISPER_ON),
        ("Mach den Flüstermodus an", Command.WHISPER_ON),
        ("Flüstermodus aktivieren", Command.WHISPER_ON),
        ("Flüstermodus beenden", Command.WHISPER_OFF),
        ("Schalte den Flüstermodus aus", Command.WHISPER_OFF),
        ("Diktiermodus an", Command.DICTATION_ON),
        ("Diktier-Modus an.", Command.DICTATION_ON),
        ("Aktiviere den Diktiermodus", Command.DICTATION_ON),
        ("Starte das Diktat", Command.DICTATION_ON),
        ("Diktat beenden", Command.DICTATION_OFF),
        ("Deaktiviere den Diktiermodus", Command.DICTATION_OFF),
    ],
)
def test_modes_are_understood(said: str, command: Command) -> None:
    assert parse_command(said) is command


@pytest.mark.parametrize(
    "said",
    [
        "Was ist der Flüstermodus",
        "Mach das Licht an",
        "Ich will den Diktiermodus nicht an",
        "Stopp den Timer",
    ],
)
def test_other_sentences_are_no_mode_command(said: str) -> None:
    assert parse_command(said) is None


def test_german_is_the_default_language() -> None:
    assert VoiceConfig().language == "de"


def test_setup_loads_the_chosen_recognition_model() -> None:
    keys = default_keys("de_DE-thorsten-medium", "en_GB-northern_english_male-medium", "small")
    assert "whisper_small" in keys and "whisper_base" not in keys
    assert load_registry()["whisper_small"].folder == "whisper-small"


@pytest.mark.parametrize(
    ("said", "command"),
    [
        ("Ultron Stimme.", Command.METAL_ON),
        ("Hey Jarvis, Ultron-Stimme an", Command.METAL_ON),
        ("Ultronstimme an", Command.METAL_ON),
        ("Ultron-Stimme ein.", Command.METAL_ON),
        ("Sprich wie Ultron", Command.METAL_ON),
        ("Roboterstimme an", Command.METAL_ON),
        ("Ultron Stimme aus", Command.METAL_OFF),
        ("Roboterstimme aus.", Command.METAL_OFF),
        ("Normale Stimme", Command.METAL_OFF),
    ],
)
def test_voice_sound_commands(said: str, command: Command) -> None:
    assert parse_command(said) is command


@pytest.mark.parametrize(
    "said", ["Was ist eine Roboterstimme", "Wer ist Ultron", "Mach die Stimme von Ultron nach"]
)
def test_talking_about_the_voice_is_no_command(said: str) -> None:
    assert parse_command(said) is None


@pytest.mark.parametrize(
    ("said", "command"),
    [
        ("रुको।", Command.STOP),
        ("Pare.", Command.STOP),
        ("शुभ रात्रि", Command.SLEEP),
        ("Boa noite!", Command.SLEEP),
        ("नहीं", Command.NO),
        ("Não.", Command.NO),
    ],
)
def test_stopping_and_refusing_work_in_hindi_and_portuguese(said: str, command: Command) -> None:
    assert parse_command(said) is command
