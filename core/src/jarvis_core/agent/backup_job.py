"""Automatische Backups (M13.3): alle paar Minuten prüfen, ob das letzte zu alt ist.

Läuft das Backup nicht zur Zeit (PC war aus), wird es beim nächsten Takt nachgeholt. Nach jedem
Backup folgt der Wiederherstellungstest. Gemeldet wird nur ein Fehler, nie ein Erfolg.
"""

import asyncio
import contextlib
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import structlog

from jarvis_core.config.selfcare import BackupConfig
from jarvis_core.selfcare import backup

log = structlog.get_logger("jarvis.backup")
CHECK_SECONDS = 30 * 60


class BackupJob:
    def __init__(
        self,
        config: BackupConfig,
        dest: Path,
        roots: dict[str, Path],
        record: Callable[[str], object],
        announce: Callable[[str], None],
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._config = config
        self._dest = dest
        self._roots = roots
        self._record = record  # Audit: nur "ok" oder "failed"
        self._announce = announce
        self._now = now
        self._loop: asyncio.AbstractEventLoop | None = None
        self._failed_day: str | None = None  # Fehler höchstens einmal am Tag melden

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("backup_failed", error=type(exc).__name__)
            await asyncio.sleep(CHECK_SECONDS)

    def tick(self) -> Path | None:
        """Ein Takt: legt ein Backup an, wenn das letzte zu alt ist. Gibt dessen Pfad zurück."""
        now = self._now()
        last = backup.latest_time(self._dest)
        if last is not None and now - last < timedelta(hours=self._config.intervall_stunden):
            return None
        try:
            result = backup.create_backup(self._dest, self._roots, now)
            check = backup.verify_backup(result.path)
        except backup.BackupError as exc:
            self._fail(str(exc))
            return None
        if not check.ok:
            result.path.unlink(missing_ok=True)  # ein kaputtes Backup gilt nie als "neuestes"
            self._fail("Das neue Backup besteht den Wiederherstellungstest nicht.")
            return None
        backup.rotate(self._dest, self._config.behalten)
        with contextlib.suppress(Exception):
            self._record("ok")
        log.info("backup_ok", files=result.files)
        return result.path

    def _fail(self, reason: str) -> None:
        log.warning("backup_failed", reason=reason[:120])
        with contextlib.suppress(Exception):
            self._record("failed")
        today = f"{self._now():%Y-%m-%d}"
        if self._failed_day != today:
            self._failed_day = today
            text = f"Warnung: Das automatische Backup ist fehlgeschlagen. {reason}"
            if self._loop is None:
                self._announce(text)
            else:  # tick läuft in einem Nebenthread, die Zuhörer hängen an der Schleife
                self._loop.call_soon_threadsafe(self._announce, text)
