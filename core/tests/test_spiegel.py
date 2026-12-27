"""ADR-034: Spiegel mit Attrappen (kein Netz, kein Schlüsselbund)."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from jarvis_core.agent import spiegel
from jarvis_core.agent.spiegel import MIRRORED, PeerMirror, parse_block
from jarvis_core.config.settings import MirrorConfig, Settings, is_private_host
from jarvis_core.status import StatusBus

pytestmark = pytest.mark.anyio


def block(name: str, data: str) -> list[str]:
    return [f"event: {name}", f"data: {data}", ""]


def mirror(lines: list[str] | None = None) -> tuple[PeerMirror, StatusBus, list[tuple[str, str]]]:
    bus = StatusBus()
    calls: list[tuple[str, str]] = []

    async def fake(url: str, token: str) -> AsyncIterator[str]:
        calls.append((url, token))
        for line in lines or []:
            yield line

    return (
        PeerMirror(MirrorConfig(aktiv=True), bus, fake, lambda: ("http://100.64.1.2:8765", "t")),
        bus,
        calls,
    )


def test_is_off_by_default() -> None:
    assert Settings().spiegel.aktiv is False
    assert PeerMirror(MirrorConfig(), StatusBus()).enabled is False


def test_only_status_kinds_are_mirrored() -> None:
    peer, bus, _ = mirror()
    peer.handle("state", {"state": "DENKT"})
    peer.handle("mic", {"on": True})
    peer.handle("confirm", {"id": "x", "preview": "geheim"})
    peer.handle("reminder", {"text": "Zahnarzt"})
    peer.handle("tool_start", {"call": "1", "tool": "mail_send", "risk": "EXTERNAL"})
    assert bus.snapshot() == {"state": {"state": "DENKT"}, "mic": {"on": True}}
    assert "confirm" not in MIRRORED
    assert "reminder" not in MIRRORED


def test_unknown_fields_and_long_text_are_not_mirrored() -> None:
    peer, bus, _ = mirror()
    peer.handle("state", {"state": "HÖRT ZU", "text": "Das darf nicht mit"})
    peer.handle("view", {"name": "x" * 500})
    assert bus.snapshot() == {"state": {"state": "HÖRT ZU"}}


def test_snapshot_publishes_each_kind() -> None:
    peer, bus, _ = mirror()
    peer.handle("snapshot", {"state": {"state": "WARTET"}, "profile": {"name": "L"}, "mode": "x"})
    assert bus.snapshot() == {"state": {"state": "WARTET"}}


async def test_follow_parses_sse_blocks() -> None:
    lines = block("ready", "{}") + block("state", '{"state": "SPRICHT"}') + [": ping", ""]
    peer, bus, calls = mirror(lines + block("thinking", '{"active": true, "run": "r1"}'))
    assert await peer.follow("http://100.64.1.2:8765", "t") == 3
    assert bus.snapshot()["state"] == {"state": "SPRICHT"}
    assert bus.snapshot()["thinking"] == {"active": True, "run": "r1"}
    assert calls == [("http://100.64.1.2:8765", "t")]


def test_reset_clears_state_only_after_something_was_mirrored() -> None:
    peer, bus, _ = mirror()
    peer.reset()
    assert bus.snapshot() == {}
    peer.handle("thinking", {"active": True, "run": "r1"})
    peer.reset()
    assert bus.snapshot()["thinking"] == {"active": False}
    assert bus.snapshot()["mic"] == {"on": False}
    assert bus.snapshot()["state"] == {"state": "WARTET"}


async def test_run_does_not_connect_without_valid_access() -> None:
    bus = StatusBus()
    calls: list[str] = []

    async def fake(url: str, token: str) -> AsyncIterator[str]:
        calls.append(url)
        yield ""

    for access in (None, ("http://8.8.8.8:8765", "t"), ("http://example.com", "t")):
        peer = PeerMirror(MirrorConfig(aktiv=True), bus, fake, lambda a=access: a)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(peer.run(), 0.2)
    assert calls == []


async def test_run_reconnects_and_resets_after_a_drop() -> None:
    bus = StatusBus()
    attempts = 0

    async def fake(url: str, token: str) -> AsyncIterator[str]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            for line in block("thinking", '{"active": true}'):
                yield line
            raise ConnectionError("weg")
        for line in block("state", '{"state": "HÖRT ZU"}'):
            yield line
        await asyncio.sleep(10)

    peer = PeerMirror(MirrorConfig(aktiv=True), bus, fake, lambda: ("http://100.64.1.2:8765", "t"))
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(peer.run(), 3.5)
    assert attempts == 2
    assert bus.snapshot()["thinking"] == {"active": False}
    assert bus.snapshot()["state"] == {"state": "HÖRT ZU"}


async def test_a_mac_that_falls_silent_is_noticed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Schläft der Mac ein oder startet er neu, schließt niemand die Verbindung. Ohne Grenze wartete
    der PC für immer und zeigte weiter "DENKT"."""
    monkeypatch.setattr(spiegel, "SILENT_SECONDS", 0.3)
    monkeypatch.setattr(spiegel, "RETRY_MIN_SECONDS", 0.1)
    connections = 0

    async def mac(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\n\r\n")
        if connections == 1:
            writer.write("\n".join(block("thinking", '{"active": true}')).encode() + b"\n")
        await writer.drain()
        await asyncio.sleep(10)

    server = await asyncio.start_server(mac, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    bus = StatusBus()
    peer = PeerMirror(
        MirrorConfig(aktiv=True), bus, access=lambda: (f"http://127.0.0.1:{port}", "")
    )
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(peer.run(), 2)
    server.close()
    assert connections >= 2
    assert bus.snapshot()["thinking"] == {"active": False}


def test_parse_block_ignores_keepalive_and_garbage() -> None:
    assert parse_block([": ping"]) is None
    assert parse_block(["event: state", "data: kein json"]) is None
    assert parse_block(["event: state", "data: [1]"]) is None
    assert parse_block(["event: state", 'data: {"state": "x"}']) == ("state", {"state": "x"})


def test_private_hosts_only() -> None:
    for host in ("100.72.218.104", "192.168.0.5", "127.0.0.1", "localhost", "mac.ts.net", "mac"):
        assert is_private_host(host)
    for host in ("8.8.8.8", "example.com", ""):
        assert not is_private_host(host)


def test_access_needs_only_the_address(monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis_core.agent import spiegel

    values = {"url": "http://100.116.251.1:8765/"}

    def fake(_name: str, field: str) -> str | None:
        return values.get(field)

    monkeypatch.setattr(spiegel, "read_secret_field", fake)
    assert spiegel.load_access() == ("http://100.116.251.1:8765", "")
    values["token"] = "geheim"
    assert spiegel.load_access() == ("http://100.116.251.1:8765", "geheim")
    values.clear()
    assert spiegel.load_access() is None


async def test_retry_delay_starts_over_after_a_working_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein schlafender oder neu gestarteter Mac beendet den Strom immer mit einem Fehler. Zählte
    das als Fehlversuch, wartete der PC nach ein paar Neustarts jedes Mal 30 s."""
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 4:
            raise asyncio.CancelledError

    async def fake(url: str, token: str) -> AsyncIterator[str]:
        for line in block("state", '{"state": "WARTET"}'):
            yield line
        raise ConnectionError("weg")

    monkeypatch.setattr(spiegel.asyncio, "sleep", fake_sleep)
    peer = PeerMirror(
        MirrorConfig(aktiv=True), StatusBus(), fake, lambda: ("http://100.64.1.2:8765", "t")
    )
    with pytest.raises(asyncio.CancelledError):
        await peer.run()
    assert waits == [spiegel.RETRY_MIN_SECONDS] * 4


def test_reset_also_forgets_who_was_speaking() -> None:
    """Reißt die Verbindung im Teammeeting ab, bliebe das HUD sonst in der Farbe des Agenten."""
    peer, bus, _ = mirror()
    peer.handle("agent", {"name": "Astra", "farbe": "blau"})
    with bus.listen() as queue:
        peer.reset()
        sent = [queue.get_nowait() for _ in range(queue.qsize())]
    assert {"name": ""} in [e.data for e in sent if e.kind == "agent"]
