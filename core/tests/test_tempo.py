"""M14.1: Tempo-Messung je Gerät (Attrappe statt Ollama, kein Netz)."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from jarvis_core.evals import tempo

NOW = datetime(2026, 12, 14, 9, 0)


def fake_post(rate: float = 20.0, calls: list[dict[str, Any]] | None = None) -> tempo.Post:
    def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
        if calls is not None:
            calls.append({"url": url, **body})
        return {
            "eval_count": 100,
            "eval_duration": int(100 / rate * 1e9),
            "prompt_eval_count": 50,
            "prompt_eval_duration": int(0.5e9),
            "load_duration": int(2.5e9),
            "total_duration": int(6e9),
        }

    return post


def test_measure_uses_native_url_and_skips_warmup() -> None:
    calls: list[dict[str, Any]] = []
    result = tempo.measure(
        "http://100.64.0.2:11434/v1",
        "qwen3.5:4b",
        "pc",
        post=fake_post(25.0, calls),
        now=lambda: NOW,
    )
    assert len(calls) == len(tempo.PROMPTS) + 1  # Aufwärmen plus feste Aufträge
    assert {c["url"] for c in calls} == {"http://100.64.0.2:11434/api/generate"}
    assert all(c["options"]["temperature"] == 0 and c["think"] is False for c in calls)
    assert result.tokens_pro_s == 25.0
    assert result.prompt_tokens_pro_s == 100.0
    assert result.laden_s == 2.5 and result.gesamt_s == 6.0 and result.geraet == "pc"


def test_public_host_and_silent_model_are_refused() -> None:
    with pytest.raises(tempo.TempoError):
        tempo.native_url("https://api.example.com/v1")
    with pytest.raises(tempo.TempoError):
        tempo.measure("http://127.0.0.1:11434/v1", "x", "mac", post=lambda _u, _b: {})


def test_store_keeps_only_numbers_and_ranks_by_speed(tmp_path: Path) -> None:
    path = tmp_path / "tempo.jsonl"
    for device, model, rate in (("pc", "qwen2.5:7b", 12.0), ("macbook", "qwen2.5:7b", 30.0)):
        tempo.append(
            path, tempo.measure("http://127.0.0.1:11434/v1", model, device, post=fake_post(rate))
        )
    with path.open("a", encoding="utf-8") as fh:
        fh.write("kaputt\n")
    raw = path.read_text(encoding="utf-8")
    assert "Hallo" not in raw and "Himmel" not in raw and "werkzeug_" not in raw
    assert set(json.loads(raw.splitlines()[0])) == {
        "zeit", "geraet", "modell", "laden_s", "tokens_pro_s", "prompt_tokens_pro_s", "gesamt_s",
    }  # fmt: skip
    table = tempo.comparison(tempo.load(path))
    assert table[1].startswith("macbook") and table[2].startswith("pc")
