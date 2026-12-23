"""M13.8: Update-Prüfung meldet nur (Attrappen, kein Netz)."""

import json
import subprocess
from pathlib import Path

import pytest

from jarvis_core.selfcare import updates


def test_models_compare_digests_and_report_unknown() -> None:
    registry = {
        "qwen3.5:4b": "bbbb22223333" + "0" * 52,
        "nomic-embed-text": "aaaa11112222" + "0" * 52,
    }
    installed = [
        ("qwen3.5:4b", "aaaa00001111" + "f" * 52),
        ("nomic-embed-text:latest", "aaaa11112222" + "f" * 52),
        ("eigenes:1", "cccc" + "0" * 60),
    ]

    def fetch(name: str) -> str | None:
        return registry.get(name.removesuffix(":latest"))

    outdated, unknown = updates.outdated_models(installed, fetch)
    assert [(u.name, u.current, u.latest) for u in outdated] == [
        ("qwen3.5:4b", "aaaa00001111", "bbbb22223333")
    ]
    assert unknown == ["eigenes:1"]


def test_registry_digest_rejects_foreign_names_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("kein Netz für ungültige Namen")

    monkeypatch.setattr(updates.urllib.request, "urlopen", boom)
    for bad in ("../etc/passwd", "a b", "x;y", "https://evil.example/m", ""):
        assert updates.registry_digest(bad) is None


def test_packages_parse_uv_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    out = json.dumps([
        {"name": "typer", "version": "0.12.0", "latest_version": "0.13.0"},
        {"name": "bad name!", "version": "1", "latest_version": "2"},
        "kein objekt",
    ])  # fmt: skip

    def fake_run(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        assert cmd[:3] == ["uv", "pip", "list"] and "install" not in cmd
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(updates.subprocess, "run", fake_run)
    found = updates.outdated_packages(tmp_path, "python")
    assert found == [updates.Update("paket", "typer", "0.12.0", "0.13.0")]

    def failing(cmd: list[str], **_k: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, "", "")

    monkeypatch.setattr(updates.subprocess, "run", failing)
    assert updates.outdated_packages(tmp_path, "python") is None


def test_report_says_nothing_was_installed() -> None:
    text = updates.format_report([updates.Update("paket", "x", "1", "2")], [], [], 1)
    assert "x: 1 -> 2" in text and "Modelle: alles aktuell" in text
    assert "Es wurde nichts installiert" in text
    assert "nicht möglich" in updates.format_report(None, None, [])


def test_cli_updates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from jarvis_core.cli.main import app

    monkeypatch.chdir(tmp_path)

    def no_packages(_dir: Path, _python: str) -> list[updates.Update]:
        return []

    def one_model(_url: str, timeout: float = 3.0) -> list[tuple[str, str]]:
        return [("m:1", "a" * 64)]

    def newer(_model: str, timeout: float = 10.0) -> str:
        return "b" * 64

    monkeypatch.setattr(updates, "outdated_packages", no_packages)
    monkeypatch.setattr(updates, "local_models", one_model)
    monkeypatch.setattr(updates, "registry_digest", newer)
    result = CliRunner().invoke(app, ["updates"])
    assert result.exit_code == 0, result.output
    assert "m:1: aaaaaaaaaaaa -> bbbbbbbbbbbb" in result.output
    assert CliRunner().invoke(app, ["updates", "--nur", "x"]).exit_code == 1


def test_report_never_says_all_current_when_models_were_not_checkable() -> None:
    nothing = updates.format_report([], [], ["a", "b"], 2)
    assert (
        "Modelle: keines ließ sich prüfen." in nothing
        and "alles aktuell" not in (nothing.split("Modelle:")[1].splitlines()[0])
    )
    some = updates.format_report([], [], ["b"], 2)
    assert "Modelle: alle prüfbaren sind aktuell." in some


def test_registry_digest_reads_the_ollama_header(monkeypatch: pytest.MonkeyPatch) -> None:
    class Response:
        def __init__(self, headers: dict[str, str]) -> None:
            self.headers = headers

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    def ollama(*_a: object, **_k: object) -> Response:
        return Response({"Ollama-Content-Digest": "sha256:" + "a" * 64})

    def docker(*_a: object, **_k: object) -> Response:
        return Response({"Docker-Content-Digest": "sha256:" + "b" * 64})

    monkeypatch.setattr(updates.urllib.request, "urlopen", ollama)
    assert updates.registry_digest("qwen2.5:7b") == "a" * 64
    monkeypatch.setattr(updates.urllib.request, "urlopen", docker)
    assert updates.registry_digest("qwen2.5:7b") == "b" * 64
