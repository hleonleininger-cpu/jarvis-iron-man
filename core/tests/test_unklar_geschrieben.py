"""J-016: kommt nach einem Schreibauftrag keine Antwort, ist offen, ob er angekommen ist. Das wird
gesagt, sonst wiederholt ihn jemand und er steht doppelt da."""

import http.client
import urllib.error
from collections.abc import Callable
from typing import Any, NoReturn

import pytest

from mcp_servers.calendar.caldav import CalDavClient, CalDavError, Credentials
from mcp_servers.calendar.caldav import Response as CalDavResponse
from mcp_servers.disziplin import server as disziplin
from mcp_servers.notion.client import NotionClient, NotionError, Response
from mcp_servers.pcnode import server as pcnode

NEVER_SENT = urllib.error.URLError("nicht verbunden")
NO_ANSWER = [TimeoutError(), ConnectionResetError(), http.client.IncompleteRead(b"")]


def _raising(error: Exception) -> Callable[..., NoReturn]:
    def call(*_args: object) -> NoReturn:
        raise error

    return call


def _unclear(result: dict[str, Any]) -> bool:
    return "erst nachsehen" in result["fehler"] and result["grund"] in ("unklar", "timeout")


@pytest.fixture(autouse=True)
def _access(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(disziplin, "load_access", lambda: ("https://x.test/jarvis-heute", "g"))
    monkeypatch.setattr(pcnode, "load_access", lambda: ("http://100.64.1.2:8765", "g"))


@pytest.mark.parametrize("error", NO_ANSWER)
def test_the_app_and_the_pc_say_it_is_open(error: Exception) -> None:
    assert _unclear(disziplin.water_data(250, _raising(error)))
    assert _unclear(disziplin.entry_data("schritte", 5000, send=_raising(error)))
    assert _unclear(pcnode.order_data("Öffne Disziplin", _raising(error)))


def test_what_was_never_sent_or_only_read_stays_unreachable() -> None:
    assert disziplin.water_data(250, _raising(NEVER_SENT))["grund"] == "unreachable"
    assert disziplin.entry_data("schritte", 1, send=_raising(NEVER_SENT))["grund"] == "unreachable"
    assert pcnode.order_data("Hallo", _raising(NEVER_SENT))["grund"] == "unreachable"
    assert not _unclear(pcnode.status_data(_raising(TimeoutError())))
    dry_run = disziplin.preview_entry_data("schritte", 1, send=_raising(TimeoutError()))
    assert dry_run["grund"] == "unreachable"


@pytest.mark.parametrize("error", [*NO_ANSWER, NEVER_SENT])
def test_calendar_and_notion_say_it_is_open(error: Exception) -> None:
    reason = "unavailable" if error is NEVER_SENT else "write_unclear"
    calendar = CalDavClient(Credentials("u", "p"), transport=_raising(error))
    with pytest.raises(CalDavError) as put:
        calendar._request("CREATE", "PUT", "https://caldav.icloud.com/x.ics")  # pyright: ignore[reportPrivateUsage]
    notion = NotionClient("t", transport=_raising(error))
    with pytest.raises(NotionError) as page:
        notion._request("add", "POST", "/pages", {})  # pyright: ignore[reportPrivateUsage]
    assert (put.value.reason, page.value.reason) == (reason, reason)
    if error is not NEVER_SENT:
        assert "erst nachsehen" in put.value.text and "erst nachsehen" in page.value.text


def test_reading_calendar_and_notion_stays_unreachable() -> None:
    calendar = CalDavClient(Credentials("u", "p"), transport=_raising(TimeoutError()))
    with pytest.raises(CalDavError) as read:
        calendar._request("READ", "GET", "https://caldav.icloud.com/x.ics")  # pyright: ignore[reportPrivateUsage]
    notion = NotionClient("t", transport=_raising(TimeoutError()))
    with pytest.raises(NotionError) as search:
        notion._request("search", "POST", "/search", {})  # pyright: ignore[reportPrivateUsage]
    assert (read.value.reason, search.value.reason) == ("unavailable", "unavailable")


def _returning[T](answer: T) -> Callable[..., T]:
    def call(*_args: object) -> T:
        return answer

    return call


def _status(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x.test", code, "x", {}, None)  # type: ignore[arg-type]


@pytest.mark.parametrize("code", [500, 502, 504])
def test_a_server_error_leaves_it_open(code: int) -> None:
    """Ein 504 kommt vom Vermittler: dahinter kann der Eintrag längst stehen."""
    assert _unclear(disziplin.water_data(250, _raising(_status(code))))
    assert _unclear(disziplin.entry_data("schritte", 5000, send=_raising(_status(code))))
    assert _unclear(pcnode.order_data("Öffne Disziplin", _raising(_status(code))))
    calendar = CalDavClient(
        Credentials("u", "p"), transport=_returning(CalDavResponse(code, "", "https://x.test"))
    )
    with pytest.raises(CalDavError) as put:
        calendar._request("CREATE", "PUT", "https://caldav.icloud.com/x.ics")  # pyright: ignore[reportPrivateUsage]
    notion = NotionClient("t", transport=_returning(Response(code, "")))
    with pytest.raises(NotionError) as page:
        notion._request("add", "POST", "/pages", {})  # pyright: ignore[reportPrivateUsage]
    assert (put.value.reason, page.value.reason) == ("write_unclear", "write_unclear")


def test_a_refusal_or_a_dry_run_is_clear() -> None:
    assert not _unclear(disziplin.water_data(250, _raising(_status(403))))
    assert not _unclear(disziplin.water_data(250, _raising(_status(503))))
    assert not _unclear(disziplin.preview_entry_data("schritte", 1, send=_raising(_status(504))))
    assert not _unclear(pcnode.status_data(_raising(_status(500))))


def test_a_created_page_with_an_unreadable_answer_is_open() -> None:
    notion = NotionClient("t", transport=_returning(Response(200, "<html>")))
    with pytest.raises(NotionError) as page:
        notion._request("add", "POST", "/pages", {})  # pyright: ignore[reportPrivateUsage]
    assert page.value.reason == "write_unclear"
