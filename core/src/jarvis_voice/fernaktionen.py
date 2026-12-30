"""Der Mac führt Aktionen des PCs aus (ADR-047 Abschnitt 3, ADR-053).

Er entscheidet selbst: nur was in seiner `jarvis.toml` steht (Vorgabe nichts), jede Nummer einmal,
mit dem vorhandenen Mac-Code ohne Shell. Sein Audit nennt nur Aktion und Ergebnis."""

import asyncio
import sys
from collections import deque
from collections.abc import Iterable
from typing import Any, Literal, Protocol

from jarvis_core.audit import AuditLog
from jarvis_core.policy import Decision, RiskClass, decide
from jarvis_core.policy.fernaktionen import check
from jarvis_voice.foto import Photographer
from mcp_servers.pc.adapter import PcError, StartEntry

Outcome = Literal["ok", "abgelehnt", "fehler"]


class MacActions(Protocol):
    def start_menu(self) -> list[StartEntry]: ...
    def launch(self, target: str) -> None: ...
    def volume(self, action: Any, steps: int) -> None: ...
    def set_volume_percent(self, percent: int) -> None: ...
    def media(self, action: Any) -> None: ...
    def notify(self, text: str) -> None: ...


class ActionClient(Protocol):
    def actions(self) -> Any: ...
    async def action_result(self, number: str, outcome: str) -> None: ...
    async def photo_refused(self, number: str) -> None: ...


class Executor:
    def __init__(
        self,
        *,
        actions: Iterable[str],
        apps: Iterable[str],
        audit: AuditLog,
        adapter: MacActions | None = None,
    ) -> None:
        self._actions = frozenset(actions)
        self._apps = frozenset(name.casefold() for name in apps)
        self._audit = audit
        self._adapter = adapter
        self._seen: deque[str] = deque(maxlen=500)

    async def run(self, number: str, action: str, args: dict[str, Any]) -> Outcome:
        risk = RiskClass.WRITE_LOCAL
        outcome: Outcome = "abgelehnt"
        allowed = False
        if number not in self._seen and action in self._actions and decide(risk) is Decision.ALLOW:
            self._seen.append(number)
            try:
                args = check(action, args)
                allowed = action != "app" or args["name"].casefold() in self._apps
                if allowed:
                    await asyncio.to_thread(self._do, action, args)
                    outcome = "ok"
            except ValueError:
                allowed = False
            except (PcError, OSError):
                outcome = "fehler"
        known = action if action in ("app", "lautstaerke", "medien", "mitteilung") else "unbekannt"
        self._audit.record_tool_call(
            channel="pc", model="-", tool=f"mac_{known}", risk=risk.value,
            decision="ALLOW" if allowed else "DENY",
            status="ok" if outcome == "ok" else "error",
        )  # fmt: skip
        return outcome

    def _do(self, action: str, args: dict[str, Any]) -> None:
        mac = self._adapter or _mac()
        match action:
            case "app":
                name = args["name"].casefold()
                entry = next((e for e in mac.start_menu() if e.name.casefold() == name), None)
                if entry is None:
                    raise PcError("Diese App gibt es hier nicht.")
                mac.launch(entry.target)
            case "lautstaerke" if "richtung" in args:
                mac.volume(args["richtung"], 1)
            case "lautstaerke":
                mac.set_volume_percent(args["prozent"])
            case "medien":
                mac.media(args["befehl"])
            case _:
                mac.notify(args["text"])


def _mac() -> MacActions:
    if sys.platform != "darwin":
        raise PcError("Aktionen gibt es nur am Mac.")
    from mcp_servers.pc.mac import MacAdapter

    return MacAdapter()


async def serve_actions(
    client: ActionClient, executor: Executor, photographer: Photographer | None = None
) -> None:
    """Läuft, bis es abgebrochen wird; die Verbindung baut immer dieser Rechner auf. Fotos laufen
    nebenher, damit die Rückfrage dort keine Aktion aufhält."""
    photos: set[asyncio.Task[None]] = set()
    try:
        async for name, data in client.actions():
            number, args = str(data.get("id")), data.get("argumente")
            if name == "aktion" and isinstance(args, dict):
                outcome = await executor.run(number, str(data.get("aktion")), args)  # pyright: ignore[reportUnknownArgumentType]
                await client.action_result(number, outcome)
            elif name == "foto" and photographer is None:  # hier nicht eingeschaltet
                await client.photo_refused(number)
            elif name == "foto" and photographer is not None:
                task = asyncio.create_task(photographer.handle(number, str(data.get("anfrage"))))
                photos.add(task)
                task.add_done_callback(photos.discard)
    finally:
        for task in photos:
            task.cancel()
