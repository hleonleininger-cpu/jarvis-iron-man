"""PC-Wächter (M13.9): meldet Auffälliges, sonst Stille.

Ergänzt die Systemwarnungen des Servers `system` (volle Platte, RAM, Akku, Hitze; M4.10) um drei
Dinge: dauerhaft hohe CPU-Last (mit dem Namen des größten Verursachers), ein einzelner Prozess mit
sehr viel Arbeitsspeicher und eine ungültige Hash-Kette im Audit-Log (Hinweis auf Manipulation).
Gemeldet werden nur Prozessnamen und Zahlen, nie Befehlszeilen. Je Anlass einmal am Tag, nicht in
der Ruhezeit und nicht im Modus "stumm". Läuft ohne Modell.
"""

import asyncio
import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import psutil
import structlog

from jarvis_core.agent.heartbeat import TZ, Finding, HeartbeatState, in_quiet_hours
from jarvis_core.config.selfcare import WatchdogConfig

log = structlog.get_logger("jarvis.waechter")
GB = 1024**3
MAX_NAME = 40
MAX_PER_TICK = 3


@dataclass(frozen=True)
class Sample:
    cpu_percent: float
    top_name: str  # Prozess mit der meisten CPU-Last ("" = unbekannt)
    top_percent: float
    big: list[tuple[str, float]] = field(default_factory=lambda: [])  # (Name, RAM in GB)


def _name(raw: object) -> str:
    return re.sub(r"[^\w .+-]+", "", str(raw or "")).strip()[:MAX_NAME] or "unbekannt"


def take_sample(min_ram_gb: float) -> Sample:
    """Misst eine Sekunde lang. Nur Prozessname, CPU-Anteil und RAM."""
    procs = list(psutil.process_iter(["name"]))
    for proc in procs:
        try:
            proc.cpu_percent(None)
        except psutil.Error:
            continue
    total = psutil.cpu_percent(interval=1.0)
    cores = psutil.cpu_count(logical=True) or 1
    top_name, top_percent = "", 0.0
    big: list[tuple[str, float]] = []
    for proc in procs:
        try:
            share = proc.cpu_percent(None) / cores  # Anteil an der Gesamtleistung
            used = proc.memory_info().rss / GB
            name = _name(proc.info.get("name"))
        except psutil.Error:
            continue
        if share > top_percent:
            top_name, top_percent = name, share
        if used >= min_ram_gb:
            big.append((name, round(used, 1)))
    return Sample(total, top_name, round(top_percent), sorted(big, key=lambda b: -b[1])[:3])


class PcWatchdog:
    def __init__(
        self,
        config: WatchdogConfig,
        state: HeartbeatState,
        sample: Callable[[], Sample],
        audit_ok: Callable[[], bool],
        deliver: Callable[[str], None],
        listening: Callable[[], bool],
        quiet: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = lambda: datetime.now(TZ),
        network: Callable[[datetime], list[Finding]] | None = None,
    ) -> None:
        self._config = config
        self._network = network  # Heimnetz (M12.4); None = aus
        self._state = state
        self._sample = sample
        self._audit_ok = audit_ok
        self._deliver = deliver
        self._listening = listening
        self._quiet = quiet
        self._now = now
        self._cpu: deque[float] = deque(maxlen=config.cpu_messungen)
        self._chain_day: str | None = None

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("waechter_failed", error=type(exc).__name__)
            await asyncio.sleep(self._config.minuten * 60)

    async def tick(self) -> int:
        """Eine Prüfung; Anzahl der Meldungen."""
        cfg = self._config
        now = self._now()
        if self._quiet() or not self._listening():
            return 0
        if in_quiet_hours(now, cfg.ruhe_von, cfg.ruhe_bis):
            return 0
        sample = await asyncio.to_thread(self._sample)
        findings: list[Finding] = []
        if self._network is not None:  # zuerst: ein neues Gerät wird nur dieses eine Mal genannt
            findings += await asyncio.to_thread(self._network, now)
        findings += self._cpu_findings(sample, now) + self._ram_findings(sample, now)
        today = f"{now:%Y-%m-%d}"
        if self._chain_day != today:  # die Kette zu prüfen kostet Zeit: einmal am Tag
            self._chain_day = today
            if not await asyncio.to_thread(self._audit_ok):
                findings.append(
                    Finding(
                        f"audit:{today}",
                        "Warnung: Die Prüfkette des Audit-Logs ist ungültig, es wurde verändert. "
                        "`jarvis audit verify` nennt die erste fehlerhafte Zeile.",
                    )
                )
        sent = 0
        for finding in findings:
            # Die Prüfkette wird nur einmal am Tag geprüft, ihre Warnung zählt deshalb nicht mit.
            full = sent >= MAX_PER_TICK and not finding.key.startswith("audit:")
            if self._state.seen(finding.key) or full:
                continue
            self._deliver(finding.text)
            self._state.add(finding.key, now)
            sent += 1
            log.info("waechter_warned", art=finding.key.split(":", 1)[0])
        return sent

    def _cpu_findings(self, sample: Sample, now: datetime) -> list[Finding]:
        cfg = self._config
        self._cpu.append(sample.cpu_percent)
        if len(self._cpu) < cfg.cpu_messungen or min(self._cpu) < cfg.cpu_prozent:
            return []
        who = (
            f" Größter Verursacher: {sample.top_name} ({sample.top_percent:.0f} %)."
            if (sample.top_name)
            else ""
        )
        minutes = cfg.cpu_messungen * cfg.minuten
        return [
            Finding(
                f"cpu:{sample.top_name or '-'}:{now:%Y-%m-%d}",
                f"Warnung: Die CPU-Last liegt seit rund {minutes} Minuten über "
                f"{cfg.cpu_prozent} %.{who}",
            )
        ]

    @staticmethod
    def _ram_findings(sample: Sample, now: datetime) -> list[Finding]:
        return [
            Finding(
                f"ram:{name}:{now:%Y-%m-%d}",
                f"Warnung: Der Prozess {name} belegt {used} GB Arbeitsspeicher.",
            )
            for name, used in sample.big
        ]
