"""PC-Knoten (M2.14): Aufträge an den Core des PCs, nur privat, Fehler ohne Token."""

import json
import socket
import urllib.error

import pytest

from mcp_servers.pcnode import server


def _fixed(data: bytes) -> server.Send:
    def send(method: str, url: str, token: str, body: dict[str, object] | None, t: float) -> bytes:
        return data

    return send


def _access(monkeypatch: pytest.MonkeyPatch, url: str = "http://100.64.1.2:8765") -> None:
    monkeypatch.setattr(server, "load_access", lambda: (url, "geheim"))


def test_order_goes_to_ask_with_token_and_own_session(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    seen: list[tuple[str, str, str, dict[str, object] | None]] = []

    def send(method: str, url: str, token: str, body: dict[str, object] | None, t: float) -> bytes:
        seen.append((method, url, token, body))
        return json.dumps(
            {"antwort": "Disziplin wird geöffnet.", "bestaetigung_noetig": False}
        ).encode()

    result = server.order_data("  Öffne Disziplin ", send)
    assert result == {
        "ok": True,
        "quelle": "PC (live)",
        "antwort": "Disziplin wird geöffnet.",
        "bestaetigung_noetig": False,
    }
    assert seen == [
        ("POST", "http://100.64.1.2:8765/v1/ask", "geheim",
         {"text": "Öffne Disziplin", "session_id": "mac-zentrale"})
    ]  # fmt: skip


def test_confirmation_needed_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    reply = json.dumps({"antwort": "Bitte am PC.", "bestaetigung_noetig": True}).encode()
    result = server.order_data("Fahr den PC herunter", _fixed(reply))
    assert result["bestaetigung_noetig"] is True


def test_not_configured_and_public_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "load_access", lambda: None)
    assert server.order_data("x")["grund"] == "not_configured"
    _access(monkeypatch, "https://pc.example.com")
    assert server.status_data()["grund"] == "invalid_input"
    _access(monkeypatch, "ftp://100.64.1.2")
    assert server.status_data()["grund"] == "invalid_input"


@pytest.mark.parametrize(
    ("host", "private"),
    [("100.101.102.103", True), ("192.168.1.5", True), ("pc.tail1234.ts.net", True),
     ("localhost", True), ("8.8.8.8", False), ("example.com", False), ("", False)],
)  # fmt: skip
def test_private_hosts(host: str, private: bool) -> None:
    assert server.is_private_host(host) is private


def test_input_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    assert server.order_data("   ")["grund"] == "invalid_input"
    assert server.order_data("x" * 2001)["grund"] == "invalid_input"


def test_a_silent_pc_is_noticed_within_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ist JARVIS am PC aus oder schläft der PC, lehnt niemand ab, es kommt nur keine Antwort (am
    24.12. am echten PC gemessen). Für einen Auftrag wartete der Mac darauf 80 s."""
    _access(monkeypatch)
    waited: list[float] = []

    def silent(address: object, timeout: float, *rest: object) -> socket.socket:
        waited.append(timeout)
        raise TimeoutError

    monkeypatch.setattr(socket, "create_connection", silent)
    result = server.order_data("Öffne Spotify")
    assert result["grund"] == "unreachable" and "nicht erreichbar" in result["fehler"]
    assert sum(waited) <= 5


def test_errors_never_contain_token_or_address(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)

    def forbidden(*a: object) -> bytes:
        raise urllib.error.HTTPError("http://100.64.1.2", 401, "no", {}, None)  # type: ignore[arg-type]

    def down(*a: object) -> bytes:
        raise OSError("geheim 100.64.1.2")

    def slow(*a: object) -> bytes:
        raise TimeoutError

    outcomes: list[tuple[server.Send, str]] = [
        (forbidden, "forbidden"), (down, "unreachable"), (slow, "timeout"),
        (_fixed(b"[]"), "bad_response"), (_fixed(b"kein json"), "unklar"),
    ]  # fmt: skip
    for send, reason in outcomes:
        result = server.order_data("test", send)
        assert result["grund"] == reason
        assert "geheim" not in json.dumps(result) and "100.64" not in json.dumps(result)


def test_status_and_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    _access(monkeypatch)
    seen: list[str] = []

    def send(method: str, url: str, token: str, body: object, t: float) -> bytes:
        seen.append(f"{method} {url}")
        return json.dumps({"status": "ok", "model": "qwen", "abgebrochen": 2}).encode()

    assert server.status_data(send)["modell"] == "qwen"
    assert server.stop_data(send)["abgebrochen"] == 2
    assert seen == ["GET http://100.64.1.2:8765/health", "POST http://100.64.1.2:8765/v1/stop"]


@pytest.mark.parametrize("answer", [b'{"antwort": "Lautst', b"<html>"])
def test_a_cut_off_answer_to_an_order_leaves_it_open(
    monkeypatch: pytest.MonkeyPatch, answer: bytes
) -> None:
    """Reißt das Netz mitten in der Antwort ab, hat der PC den Auftrag schon bekommen. "Nicht
    erreichbar" lüde zum Wiederholen ein."""
    _access(monkeypatch)
    result = server.order_data("Öffne Disziplin", _fixed(answer))
    assert result["grund"] == "unklar" and "erst nachsehen" in result["fehler"]
    assert server.status_data(_fixed(answer))["grund"] == "unreachable"


@pytest.mark.parametrize("text", ["/neu", " /NEW "])
def test_the_model_cannot_start_a_new_session_on_the_pc(
    monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """ "/neu" löst am PC die Mail-Sperre der Sitzung. `pc_auftrag` ruft das Modell auf, und es
    darf sich diese Sperre nicht selbst lösen."""
    _access(monkeypatch)

    def send(method: str, url: str, token: str, body: dict[str, object] | None, t: float) -> bytes:
        raise AssertionError("darf nicht gesendet werden")

    assert server.order_data(text, send)["grund"] == "invalid_input"
