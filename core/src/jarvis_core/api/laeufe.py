"""Angenommene Aufgaben, die ohne Client weiterlaufen (ADR-047 Abschnitt 5, ADR-051).

Nur im Arbeitsspeicher: Ein Lauf sammelt die Ereignisse seiner Antwort, jeder Zuhörer desselben
Geräts liest sie von vorn. Ohne Zuhörer endet er nach `ORPHAN_SECONDS`, und mehr als `MAX_ORPHANS`
laufen nie unbeobachtet. Nach einem Neustart ist nichts mehr da; wiederholt wird nichts."""

import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Callable

MAX_ORPHANS = 3
ORPHAN_SECONDS = 600.0
KEEP_SECONDS = 600.0  # so lange bleibt ein fertiges Ergebnis abrufbar
MAX_KEPT = 50

type Key = tuple[str, str]  # (Gerät, Anfrage-Nummer)


class Run:
    def __init__(self) -> None:
        self.chunks: list[str] = []
        self.done = False
        self.listeners = 0
        self.task: asyncio.Task[None] | None = None
        self.changed = asyncio.Event()
        self.timer: asyncio.TimerHandle | None = None

    def add(self, chunk: str) -> None:
        self.chunks.append(chunk)
        self.wake()

    def wake(self) -> None:
        self.changed.set()
        self.changed = asyncio.Event()

    def cancel(self) -> bool:
        if self.done or self.task is None:
            return False
        self.task.cancel()
        return True


class Runs:
    def __init__(self, ending: str, keepalive: str) -> None:
        """`ending`: was ein abgebrochener Lauf seinen Zuhörern zuletzt sagt."""
        self._ending = ending
        self._keepalive = keepalive
        self._runs: dict[Key, Run] = {}
        self._cancelled_early: deque[Key] = deque(maxlen=MAX_KEPT)  # "Stopp" kam zuerst an

    def get(self, key: Key) -> Run | None:
        return self._runs.get(key)

    def orphans(self) -> int:
        return sum(1 for run in self._runs.values() if not run.done and not run.listeners)

    def start(self, key: Key, source: AsyncGenerator[str]) -> Run:
        run = self._runs[key] = Run()
        # Die Zeitgrenze läuft ab dem Start: trennt der Client vor dem ersten Lesen, meldet sich
        # nie ein Zuhörer an. Der erste Zuhörer hebt sie auf.
        run.timer = asyncio.get_running_loop().call_later(ORPHAN_SECONDS, run.cancel)

        async def pump() -> None:
            complete = False
            try:
                if key not in self._cancelled_early:
                    async for chunk in source:
                        if chunk != self._keepalive:
                            run.add(chunk)
                    complete = True
            finally:
                await source.aclose()
                self._finish(key, run, complete)

        run.task = asyncio.create_task(pump())
        return run

    def _finish(self, key: Key, run: Run, complete: bool) -> None:
        if run.done:
            return
        if not complete:
            run.chunks.append(self._ending)
        run.done = True
        self._disarm(run)
        run.wake()
        asyncio.get_running_loop().call_later(KEEP_SECONDS, self._forget, key, run)
        finished = [k for k, r in self._runs.items() if r.done]
        for old in finished[:-MAX_KEPT]:
            del self._runs[old]

    def _forget(self, key: Key, run: Run) -> None:
        if self._runs.get(key) is run:
            del self._runs[key]

    async def follow(
        self, run: Run, interval: float, still_wanted: Callable[[str], bool]
    ) -> AsyncGenerator[str]:
        """Die Antwort von vorn, dann laufend. `still_wanted` übergeht Erledigtes (Rückfragen)."""
        run.listeners += 1
        self._disarm(run)
        try:
            sent = 0
            while True:
                changed = run.changed
                while sent < len(run.chunks):
                    chunk, sent = run.chunks[sent], sent + 1
                    if still_wanted(chunk):
                        yield chunk
                if run.done:
                    return
                try:
                    await asyncio.wait_for(changed.wait(), interval)
                except TimeoutError:
                    yield self._keepalive
        finally:
            run.listeners -= 1
            if not run.listeners and not run.done:
                self._left_alone(run)

    def _left_alone(self, run: Run) -> None:
        if self.orphans() > MAX_ORPHANS:
            run.cancel()
            return
        run.timer = asyncio.get_running_loop().call_later(ORPHAN_SECONDS, run.cancel)

    def _disarm(self, run: Run) -> None:
        if run.timer is not None:
            run.timer.cancel()
            run.timer = None

    def cancel(self, key: Key) -> bool:
        run = self._runs.get(key)
        if run is None:
            self._cancelled_early.append(key)
            return False
        return run.cancel()

    async def close(self) -> None:
        tasks = [run.task for run in self._runs.values() if run.task and run.cancel()]
        if tasks:
            await asyncio.wait(tasks, timeout=10)
