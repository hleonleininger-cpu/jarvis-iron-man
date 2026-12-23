"""M17.14 (Teil Mac): Apple-Notizen nur lesen und suchen. Kein echtes osascript in den Tests."""

import asyncio
import sys

import pytest

from mcp_servers.apple import notes, server

FIELD = "\x1f"
RECORD = "\x1e"

needs_sh = pytest.mark.skipif(sys.platform == "win32", reason="Mac-Test: braucht /bin/sh")


def record(note_id: str, name: str, changed: str, text: str) -> str:
    return FIELD.join([note_id, name, changed, text]) + RECORD


class Runner:
    """Merkt sich die Befehle und antwortet mit vorbereiteter Ausgabe."""

    def __init__(self, *outputs: str) -> None:
        self.outputs = list(outputs)
        self.commands: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.commands.append(args)
        return self.outputs.pop(0)


@pytest.fixture(autouse=True)
def mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_is_mac", lambda: True)


def use(monkeypatch: pytest.MonkeyPatch, *outputs: str) -> Runner:
    runner = Runner(*outputs)
    monkeypatch.setattr(notes, "run_command", runner)
    return runner


def test_search_returns_titles_and_short_excerpts(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, record("x-1", "Urlaub", "2026-12-01", "Koffer\npacken " + "a" * 500))

    result = server.search_data("koffer")

    assert result["ok"] is True
    [hit] = result["treffer"]
    assert hit["titel"] == "Urlaub"
    assert hit["id"] == "x-1"
    assert hit["geaendert"] == "2026-12-01"
    assert hit["auszug"].startswith("Koffer packen")
    assert len(hit["auszug"]) <= server.MAX_EXCERPT


def test_search_passes_words_as_argument_never_in_the_script(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = use(monkeypatch, "")
    evil = '" & (do shell script "id") & "'

    server.search_data(evil)

    [command] = runner.commands
    assert command[0] == "/usr/bin/osascript"
    assert command[command.index("--") + 1 :] == [evil, str(server.MAX_RESULTS)]
    script = command[: command.index("--")]
    assert not any("do shell script" in part for part in script)


def test_scripts_only_read_and_skip_locked_and_deleted_notes() -> None:
    for body in (notes.SEARCH_SCRIPT, notes.READ_SCRIPT):
        assert "password protected" in body
        assert "Zuletzt gelöscht" in body
        for verb in ("delete ", "make new", "move ", "set body", "set name", "show "):
            assert verb not in body


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.search_data("x"),
        lambda: server.read_data(titel="Urlaub"),
        lambda: server.search_data(""),
    ],
)
def test_every_answer_with_note_content_is_marked_private(
    monkeypatch: pytest.MonkeyPatch, call: object
) -> None:
    use(monkeypatch, record("x-1", "Urlaub", "2026-12-01", "geheim"))

    result = call()  # type: ignore[operator]

    if result["ok"]:
        assert result["privat"] is True


def test_empty_search_is_refused_without_running_anything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = use(monkeypatch)

    result = server.search_data("   ")

    assert result["ok"] is False
    assert result["grund"] == "invalid_input"
    assert runner.commands == []


def test_read_returns_one_note_and_cuts_long_text(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, record("x-1", "Urlaub", "2026-12-01", "z" * (server.MAX_TEXT + 50)))

    result = server.read_data(titel="Urlaub")

    assert result["ok"] is True
    assert result["titel"] == "Urlaub"
    assert len(result["text"]) == server.MAX_TEXT
    assert result["gekuerzt"] is True
    assert result["privat"] is True


def test_read_with_several_matches_lists_them_instead_of_guessing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use(
        monkeypatch,
        record("x-1", "Liste Haus", "2026-12-01", "eins")
        + record("x-2", "Liste Auto", "2026-12-02", "zwei"),
    )

    result = server.read_data(titel="Liste")

    assert result["ok"] is True
    assert "text" not in result
    assert [hit["id"] for hit in result["treffer"]] == ["x-1", "x-2"]
    assert result["privat"] is True


def test_read_prefers_the_exact_title(monkeypatch: pytest.MonkeyPatch) -> None:
    use(
        monkeypatch,
        record("x-1", "Liste Auto", "2026-12-01", "eins")
        + record("x-2", "liste", "2026-12-02", "zwei"),
    )

    result = server.read_data(titel="Liste")

    assert result["text"] == "zwei"


def test_read_by_id_and_missing_note(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(monkeypatch, "")

    result = server.read_data(id="x-9")

    assert result["ok"] is False
    assert result["grund"] == "not_found"
    assert runner.commands[0][-2:] == ["x-9", ""]


def test_read_needs_title_or_id(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(monkeypatch)

    assert server.read_data()["grund"] == "invalid_input"
    assert runner.commands == []


def test_refused_automation_is_explained_without_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(args: list[str]) -> str:
        raise notes.NotesError(notes.DENIED, "os_error")

    monkeypatch.setattr(notes, "run_command", denied)

    result = server.search_data("x")

    assert result == {"ok": False, "fehler": notes.DENIED, "grund": "os_error"}


@needs_sh
def test_run_command_hides_output_of_failures() -> None:
    with pytest.raises(notes.NotesError) as error:
        notes.run_command(["/bin/sh", "-c", "echo Geheimnis >&2; exit 1"])
    assert "Geheimnis" not in str(error.value)

    with pytest.raises(notes.NotesError) as denied:
        notes.run_command(["/bin/sh", "-c", "echo 'error (-1743)' >&2; exit 1"])
    assert str(denied.value) == notes.DENIED


def test_other_systems_get_a_clear_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_is_mac", lambda: False)
    runner = use(monkeypatch)

    for result in (server.search_data("x"), server.read_data(titel="x")):
        assert result["ok"] is False
        assert result["grund"] == "unsupported"
    assert runner.commands == []


def test_server_offers_only_reading_tools() -> None:
    tools = asyncio.run(server.mcp.list_tools())

    assert sorted(tool.name for tool in tools) == [
        "list_apple_reminders",
        "read_apple_note",
        "search_apple_contacts",
        "search_apple_notes",
    ]
