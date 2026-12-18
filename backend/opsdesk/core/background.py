"""Loops that look for work in Postgres while the app runs."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress

import structlog

log = structlog.get_logger(__name__)


class Poller:
    """Calls work() again and again: at once while it reports work, otherwise after idle_s or a wake().

    wake() only saves waiting time. Work saved by another process is found by polling."""

    def __init__(self, name: str, work: Callable[[], Awaitable[bool]], idle_s: float = 1.0) -> None:
        self._name, self._work, self._idle_s = name, work, idle_s
        self._woken: asyncio.Event | None = None

    def wake(self) -> None:
        if self._woken is not None:
            self._woken.set()

    async def run(self) -> None:
        self._woken = woken = asyncio.Event()
        try:
            while True:
                woken.clear()
                try:
                    worked = await self._work()
                except Exception:  # for example, the database is restarting
                    log.exception("background_loop_failed", loop=self._name)
                    worked = False
                if not worked:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(woken.wait(), self._idle_s)
        finally:
            self._woken = None
