"""M17.14 (Teil Mac): Apple-Erinnerungen und -Kontakte nur lesen. Kein echtes osascript."""

import pytest

from jarvis_core.agent.cloud import stays_local
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub import hub
from jarvis_core.policy import RiskClass
from mcp_servers.apple import notes, organizer, server

FIELD = "\x1f"
RECORD = "\x1e"


def rows(*values: list[str]) -> str:
    return "".join(FIELD.join(value) + RECORD for value in values)


class Runner:
    def __init__(self, output: str = "") -> None:
        self.output = output
        self.commands: list[list[str]] = []
        self.apps: list[str] = []

    def __call__(self, args: list[str], app: str = "Notizen") -> str:
        self.commands.append(args)
        self.apps.append(app)
        return self.output


@pytest.fixture(autouse=True)
def mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_is_mac", lambda: True)


def use(monkeypatch: pytest.MonkeyPatch, output: str = "") -> Runner:
    runner = Runner(output)
    monkeypatch.setattr(notes, "run_command", runner)
    return runner


def test_open_reminders_come_with_list_and_due_date(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(
        monkeypatch,
        rows(["Milch", "", "Einkauf"], ["Mathe", "2026-12-24 08:00", "Schule"]),
    )

    result = server.reminders_data()

    assert result == {
        "ok": True,
        "privat": True,
        "erinnerungen": [
            {"titel": "Milch", "faellig": "", "liste": "Einkauf"},
            {"titel": "Mathe", "faellig": "2026-12-24 08:00", "liste": "Schule"},
        ],
    }
    assert runner.apps == ["Erinnerungen"]


def test_reminder_list_name_is_an_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(monkeypatch)
    evil = '" & (do shell script "id") & "'

    server.reminders_data(evil)

    [command] = runner.commands
    assert command[command.index("--") + 1 :] == [evil, str(server.MAX_REMINDERS)]
    assert not any("do shell script" in part for part in command[: command.index("--")])


def test_contacts_come_with_phones_and_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(monkeypatch, rows(["Max Muster", "0151 1, 0231 2", "max@example.org"]))

    result = server.contacts_data("max")

    assert result == {
        "ok": True,
        "privat": True,
        "treffer": [{"name": "Max Muster", "telefon": "0151 1, 0231 2", "mail": "max@example.org"}],
    }
    assert runner.apps == ["Kontakte"]
    [command] = runner.commands
    assert command[command.index("--") + 1 :] == ["max", str(server.MAX_RESULTS)]


def test_a_contact_search_needs_a_name(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = use(monkeypatch)

    assert server.contacts_data("  ")["grund"] == "invalid_input"
    assert runner.commands == []


def test_scripts_only_read() -> None:
    for body in (organizer.REMINDERS_SCRIPT, organizer.CONTACTS_SCRIPT):
        for verb in ("delete ", "make new", "move ", "set completed", "set name", "save", "show "):
            assert verb not in body


def test_refused_automation_names_the_app() -> None:
    with pytest.raises(notes.NotesError) as error:
        notes.run_command(["/usr/bin/false"], app="Kontakte")
    assert "Kontakte" in str(error.value)


def test_other_systems_get_a_clear_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_is_mac", lambda: False)
    runner = use(monkeypatch)

    for result in (server.reminders_data(), server.contacts_data("x")):
        assert result["grund"] == "unsupported"
    assert runner.commands == []


@pytest.mark.parametrize("tool", ["list_apple_reminders", "search_apple_contacts"])
def test_both_tools_count_as_private(tool: str) -> None:
    cfg = McpServerConfig(command="python", tools={tool: RiskClass.READ})
    assert hub._mail_tool(cfg, tool)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    "said",
    [
        "Zeig mir meine Apple-Erinnerungen",
        "Was steht in der Erinnerungen-App?",
        "Such in meinen Kontakten nach Max",
        "Wie ist die Telefonnummer von Max?",
        "Gib mir die Handynummer von Anna",
        "Schau im Adressbuch nach Peter",
    ],
)
def test_questions_about_reminders_and_contacts_stay_on_this_machine(said: str) -> None:
    assert stays_local(said)


def test_an_ordinary_question_still_goes_on() -> None:
    assert not stays_local("Erkläre mir, wie ein Regenbogen entsteht")
