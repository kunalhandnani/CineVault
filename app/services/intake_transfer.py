"""Transient, bounded-concurrency transfer service for the Week 1 proof of concept."""

from __future__ import annotations

import asyncio
import logging
import os
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Protocol

from app.domain.intake import Intake
from app.infrastructure.storage.staging import make_stage

logger = logging.getLogger(__name__)


class MediaSource(Protocol):
    async def download_media(self, message: object, *, file: object,
                             progress_callback: object) -> object: ...


class SourceUnavailable(Exception):
    """The bot cannot access the source message or file."""


class RateLimited(Exception):
    """Telegram requested a delay; this transient task does not retry."""

    def __init__(self, seconds: int) -> None:
        self.seconds = seconds


@dataclass
class Transfer:
    intake: Intake
    job_id: str
    part: Path
    staged: Path
    state: str = "queued"
    bytes_done: int = 0
    speed_bytes_per_second: float | None = None
    eta_seconds: float | None = None
    error_code: str | None = None
    _samples: deque[tuple[float, int]] = field(default_factory=deque, repr=False)
    _last_report: float = field(default=0.0, repr=False)

    def progress(self, current: int, total: int, *, now: float | None = None) -> bool:
        """Update measured progress; return whether a throttled report is due."""
        if not isinstance(current, int) or current < 0:
            return False
        now = monotonic() if now is None else now
        self.bytes_done = current
        self._samples.append((now, current))
        while len(self._samples) > 1 and now - self._samples[0][0] > 10:
            self._samples.popleft()
        start_time, start_bytes = self._samples[0]
        elapsed = now - start_time
        delta = current - start_bytes
        self.speed_bytes_per_second = delta / elapsed if elapsed > 0 and delta > 0 else None
        remaining = max(self.intake.expected_bytes - current, 0)
        self.eta_seconds = (
            remaining / self.speed_bytes_per_second if self.speed_bytes_per_second else None
        )
        if now - self._last_report < 3 and current < self.intake.expected_bytes:
            return False
        self._last_report = now
        return True


class IntakeTransferService:
    def __init__(self, source: MediaSource, staging_root: Path, max_active: int) -> None:
        self.source = source
        self.staging_root = staging_root
        self._limit = asyncio.Semaphore(max_active)
        self.jobs: dict[str, Transfer] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._sources: set[tuple[int, int]] = set()

    def submit(self, intake: Intake, message: object) -> Transfer:
        identity = (intake.chat_id, intake.message_id)
        if identity in self._sources:
            raise ValueError("This message is already in the transient queue")
        job_id, part, staged = make_stage(self.staging_root, intake.original_filename)
        transfer = Transfer(intake=intake, job_id=job_id, part=part, staged=staged)
        self.jobs[job_id] = transfer
        self._sources.add(identity)
        self._tasks[job_id] = asyncio.create_task(self._run(transfer, message))
        return transfer

    async def _run(self, transfer: Transfer, message: object) -> None:
        try:
            async with self._limit:
                transfer.state = "downloading"
                with transfer.part.open("xb") as output:
                    await self.source.download_media(
                        message, file=output, progress_callback=transfer.progress
                    )
                    output.flush()
                    os.fsync(output.fileno())
                actual = transfer.part.stat().st_size
                if actual != transfer.intake.expected_bytes:
                    transfer.state = "failed"
                    transfer.error_code = "size_mismatch"
                    return
                transfer.bytes_done = actual
                transfer.part.rename(transfer.staged)
                transfer.state = "staged"
        except asyncio.CancelledError:
            transfer.state = "cancelled"
            raise
        except RateLimited as error:
            transfer.state = "failed"
            transfer.error_code = "flood_wait"
            transfer.eta_seconds = float(error.seconds)
        except SourceUnavailable:
            transfer.state = "failed"
            transfer.error_code = "source_unavailable"
        except OSError:
            transfer.state = "failed"
            transfer.error_code = "storage_error"
        except Exception as error:
            transfer.state = "failed"
            transfer.error_code = "source_error"
            logger.warning(
                "transfer_source_failed",
                extra={"context": {"job_id": transfer.job_id, "stage": "transfer",
                                   "error_code": type(error).__name__}},
            )

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def describe(transfer: Transfer) -> str:
    total = transfer.intake.expected_bytes
    fraction = 100 * min(transfer.bytes_done, total) / total
    speed = (
        f"{transfer.speed_bytes_per_second / 1024**2:.2f} MiB/s"
        if transfer.state == "downloading" and transfer.speed_bytes_per_second
        else "unknown speed"
    )
    eta = (f"{transfer.eta_seconds:.0f}s ETA"
           if transfer.state == "downloading" and transfer.eta_seconds is not None
           else "ETA unknown")
    suffix = f" ({transfer.error_code})" if transfer.error_code else ""
    return (f"{transfer.job_id}: {transfer.state}{suffix}; "
            f"{transfer.bytes_done}/{total} bytes ({fraction:.1f}%); {speed}; {eta}")
