"""Masters Wunsch (23.12.): Beim Start am Mac keine Frage, ob JARVIS auch am PC aufgehen soll,
weder als Fenster noch beim ersten "Hey Jarvis"."""

from pathlib import Path

START = Path(__file__).parents[2] / "scripts" / "jarvis-start.command"


def commands() -> str:
    lines = START.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def test_the_start_script_asks_nothing_about_the_pc() -> None:
    assert "jarvis voice run" in commands()
    assert "JARVIS_FRAGE_PC" not in commands()
    assert "mcp_servers.pcnode.hud" not in commands()
