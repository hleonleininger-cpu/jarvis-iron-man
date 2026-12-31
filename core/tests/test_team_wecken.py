""" "Hey Athena" weckt wie "Hey Ultron" und spricht gleich die Richtige an (ADR-037, Nachtrag)."""

import pytest

from jarvis_core.agent.rollen import AGENTS, agent_name
from jarvis_core.agent.rollen import addressed as core_addressed
from jarvis_voice.engines.whisper import may_be_name
from jarvis_voice.protocols import State
from jarvis_voice.session import called
from tests.test_klatschstart import CLAPS
from tests.test_klatschstart import _rig as clap_rig  # pyright: ignore[reportPrivateUsage]
from tests.test_ruhe import Night
from tests.test_voice_session import CALL, QUIET, SPEECH, FakeCore, FakeStt, Rig, Speaker, answer

pytestmark = pytest.mark.anyio
TEAM = [name for name in AGENTS if name != "Jarvis"]


@pytest.mark.parametrize("name", TEAM)
def test_every_agent_has_an_own_name(name: str) -> None:
    assert called(f"Hey {name}.") == (name, "")
    assert called(f"Hey {name}, was steht heute an?") == (name, "was steht heute an?")
    assert may_be_name(f"Hi {name}.")


@pytest.mark.parametrize(
    ("heard", "name"),
    [  # so schrieb Whisper künstliche Stimmen am 31.12.
        ("Hi Athena.", "Athena"),
        ("I Athena, stopp.", "Athena"),
        ("IQwen, stopp.", "Qwen"),
        ("Heineon.", "Neon"),
        ("Hey Queen, stopp.", "Qwen"),
        ("Hey Quen, stopp.", "Qwen"),
        ("Ey Astra, stopp.", "Astra"),
        ("Hey Ultron, stopp.", ""),
    ],
)
def test_spellings_of_the_recogniser(heard: str, name: str) -> None:
    found = called(heard)
    assert found is not None and found[0] == name
    assert may_be_name(heard)


@pytest.mark.parametrize(
    "heard",
    [
        "Ich habe heute die Queen gesehen.",
        "Neon ist eine Farbe.",
        "Hey, das Neonlicht ist kaputt.",
        "Hey Neonlicht.",
        "Hey, hast du Athena gesehen?",
        "Hey, kennst du Athen?",
        "Ich fahre einen Astra.",
        "Sag mal, hey Athena.",
        "Hey Jarvis, stopp.",  # hört das Weckwort-Modell
        "Ein Neon, bitte.",
    ],
)
def test_the_name_elsewhere_wakes_nobody(heard: str) -> None:
    assert called(heard) is None


def test_the_core_knows_every_name_the_voice_calls() -> None:
    for name in TEAM:
        assert agent_name(name) == name
        assert core_addressed(f"{name}, heute bitte nur Mathe") == (name, "heute bitte nur Mathe")


async def test_name_and_request_in_one_breath() -> None:
    name = FakeStt(("Hey Athena heute bitte nur Mathe.", "de"))
    rig = Rig(name_stt=name, core=FakeCore(answer("Gut.")))
    await rig.frames(*CALL)
    await rig.session.wait_idle()
    assert rig.core.asked == [("Athena, heute bitte nur Mathe.", None)]
    assert "wake" in rig.indicator.cues


async def test_only_the_name_listens_and_then_asks_her() -> None:
    rig = Rig(
        name_stt=FakeStt(("Hey Athena.", "de")),
        stt=FakeStt(("Was steht heute an?", "de")),
        core=FakeCore(answer("Nichts.")),
    )
    await rig.frames(*CALL)
    await rig.session.wait_idle()
    assert rig.session.state is State.LISTENING and rig.core.asked == []
    await rig.frames(*([SPEECH] * 5 + [QUIET] * 8))
    await rig.session.wait_idle()
    assert rig.core.asked == [("Athena, Was steht heute an?", None)]


async def test_the_name_counts_for_one_request_only() -> None:
    rig = Rig(
        name_stt=FakeStt(("Hey Athena.", "de")),
        stt=FakeStt(("Was steht an?", "de"), ("Und morgen?", "de")),
        core=FakeCore(answer("Nichts."), answer("Auch nichts.")),
    )
    await rig.frames(*CALL)
    await rig.session.wait_idle()
    for _ in range(2):
        await rig.frames(*([SPEECH] * 5 + [QUIET] * 8))
        await rig.session.wait_idle()
    assert [text for text, _session in rig.core.asked] == ["Athena, Was steht an?", "Und morgen?"]


@pytest.mark.parametrize("heard", ["Hey Athena, stopp.", "Hey Athena, gute Nacht."])
async def test_commands_stay_commands(heard: str) -> None:
    rig = Rig(name_stt=FakeStt((heard, "de")))
    await rig.frames(*CALL)
    await rig.session.wait_idle()
    assert rig.core.asked == []


async def test_a_listening_window_understands_the_name_too() -> None:
    rig = Rig(stt=FakeStt(("Hey Neon.", "de"), ("Was ist offen?", "de")),
              core=FakeCore(answer("Zwei Sachen.")))  # fmt: skip
    await rig.say_something()
    await rig.session.wait_idle()
    assert rig.session.state is State.LISTENING and rig.core.asked == []
    await rig.frames(*([SPEECH] * 5 + [QUIET] * 8))
    await rig.session.wait_idle()
    assert rig.core.asked == [("Neon, Was ist offen?", None)]


async def test_a_foreign_voice_cannot_call_an_agent() -> None:
    rig = Rig(name_stt=FakeStt(("Hey Athena, was steht an?", "de")), speaker=Speaker(accept=False))
    await rig.frames(*CALL)
    await rig.session.wait_idle()
    assert rig.session.state is State.WAITING and rig.core.asked == []


async def test_clapping_and_an_agent_is_not_the_gesture() -> None:
    rig, opened = clap_rig()
    rig.session.parts.name_stt = FakeStt(("Hey Athena.", "de"))
    await rig.frames(*CLAPS, *CALL)
    await rig.session.wait_idle()
    assert opened == [] and rig.session.state is State.LISTENING


async def test_after_good_night_an_agent_wakes_nothing() -> None:
    night = Night(heard="Hey Athena.")
    night.session.sleep(rest=True)
    await night.hear(*CLAPS, *CALL)
    assert night.session.resting and night.opened == []
