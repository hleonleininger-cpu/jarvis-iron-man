"""Probe: Folgefrage am Rechner fasst Gesehenes zusammen, danach fragt das Handy nach."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from test_nur_am_geraet import _say, _service


@pytest.mark.anyio
async def test_follow_up_answer_stays_here(tmp_path: Path) -> None:
    async def retell(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        del info
        yield "Da stand: Kontoauszug." if "Kontoauszug" in str(messages) else "Nichts bekannt."

    first = _service(tmp_path, TestModel(custom_output_text="MODELL", call_tools=["read_screen"]))
    await _say(first, "Erledige das bitte mit deinen Werkzeugen", local=True)
    second = _service(tmp_path / "zwei", FunctionModel(stream_function=retell))
    second.sessions = first.sessions
    told, _ = await _say(second, "Fass das noch einmal kurz zusammen", local=True)
    assert "Kontoauszug" in told
    phone, _ = await _say(second, "Was hast du gesagt?", local=False)
    assert "Kontoauszug" not in phone, phone
