"""Single-owner, database-backed download worker and safe publication."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import random
import shutil
from pathlib import Path
from time import monotonic
from typing import Protocol
from uuid import uuid4

from app.domain.downloads import State
from app.domain.intake import Intake
from app.infrastructure.database.downloads import DownloadStore, utcnow
from app.infrastructure.database.models import DownloadJob
from app.infrastructure.storage.staging import _reject_links
from app.services.intake_transfer import RateLimited, SourceUnavailable, Transfer

logger = logging.getLogger(__name__)


class DurableSource(Protocol):
    async def fetch(self, chat_id: int, message_id: int) -> object: ...

    async def download_media(self, message: object, *, file: object,
                             progress_callback: object) -> object: ...


class InterruptedTransfer(Exception):
    def __init__(self, action: str) -> None:
        self.action = action


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class SpaceCheckedWriter:
    """Check storage headroom at every source write without buffering the media."""

    def __init__(self, stream: object, root: Path, remaining_reservation: int,
                 safety_margin: int, check_control: object) -> None:
        self.stream = stream
        self.root = root
        self.remaining_reservation = remaining_reservation
        self.safety_margin = safety_margin
        self.check_control = check_control

    def write(self, data: bytes) -> int:
        self.check_control()
        if shutil.disk_usage(self.root).free < len(data) + self.safety_margin:
            raise OSError(28, "Insufficient free disk space")
        written = self.stream.write(data)
        self.remaining_reservation = max(0, self.remaining_reservation - written)
        return written

    def __getattr__(self, name: str) -> object:
        return getattr(self.stream, name)


class DurableDownloadService:
    def __init__(self, source: DurableSource, store: DownloadStore, staging_root: Path,
                 media_root: Path, *, max_active: int = 1, min_free_bytes: int = 0,
                 max_attempts: int = 3) -> None:
        self.source, self.store = source, store
        self.staging_root, self.media_root = staging_root, media_root
        self.max_active, self.min_free_bytes = max_active, min_free_bytes
        self.max_attempts = max_attempts
        self.owner = uuid4().hex
        self._wake = asyncio.Event()
        self._runner: asyncio.Task[None] | None = None
        self._active: set[asyncio.Task[None]] = set()
        self._reserved: dict[str, int] = {}
        self._last_heartbeat = 0.0

    def submit(self, intake: Intake, *, redownload: bool = False) -> tuple[DownloadJob, bool]:
        job, created = self.store.intake(intake, redownload=redownload)
        self._wake.set()
        return job, created

    def get(self, job_id: str) -> DownloadJob | None:
        return self.store.get(job_id)

    def recent(self) -> list[DownloadJob]:
        return self.store.recent()

    def control(self, job_id: str, action: str) -> DownloadJob:
        job = self.store.request(job_id, action)
        self._wake.set()
        return job

    async def start(self) -> None:
        # A crashed process may leave a fresh lease. Wait for its expiry while
        # a live process keeps renewing its own lease.
        while True:
            try:
                self.store.acquire_owner(self.owner)
                break
            except RuntimeError as error:
                if str(error) != "Another download worker is active":
                    raise
                await asyncio.sleep(2)
        try:
            self._roots()
            await self._reconcile_publications()
            self.store.recover_interrupted()
            for job in self.store.recent(limit=1000000):
                if State(job.state) in {State.QUEUED, State.PAUSED, State.RETRY_WAIT}:
                    part, staged = self._paths(job)
                    actual = staged.stat().st_size if staged.exists() else (
                        part.stat().st_size if part.exists() else 0)
                    self.store.reconcile_bytes(job.id, actual)
        except BaseException:
            self.store.release_owner(self.owner)
            raise
        self._runner = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._runner is not None:
            self._runner.cancel()
            await asyncio.gather(self._runner, return_exceptions=True)
        for task in self._active:
            task.cancel()
        await asyncio.gather(*self._active, return_exceptions=True)
        self.store.release_owner(self.owner)

    def _roots(self) -> None:
        for root in (self.staging_root, self.media_root):
            _reject_links(root)
            root.mkdir(parents=True, exist_ok=True)
            _reject_links(root)
        if self.staging_root.stat().st_dev != self.media_root.stat().st_dev:
            raise ValueError("Staging and media roots must share one volume")

    def _paths(self, job: DownloadJob) -> tuple[Path, Path]:
        if len(job.id) != 32 or not all(c in "0123456789abcdef" for c in job.id):
            raise ValueError("Invalid stored job ID")
        if Path(job.filename).name != job.filename or "\\" in job.filename:
            raise ValueError("Invalid stored filename")
        directory = self.staging_root.resolve(strict=True) / job.id
        _reject_links(directory)
        directory.mkdir(exist_ok=True)
        _reject_links(directory)
        part, staged = directory / f"{job.filename}.part", directory / job.filename
        _reject_links(part)
        _reject_links(staged)
        return part, staged

    async def _loop(self) -> None:
        while True:
            try:
                if monotonic() - self._last_heartbeat >= 10:
                    self.store.heartbeat(self.owner)
                    self._last_heartbeat = monotonic()
                while len(self._active) < self.max_active:
                    job = self.store.claim(self.owner)
                    if job is None:
                        break
                    task = asyncio.create_task(self._run(job.id))
                    self._active.add(task)
                    task.add_done_callback(self._active.discard)
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=2)
                except TimeoutError:
                    pass
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.error("download_worker_stopped", extra={"context": {
                    "stage": "worker", "error_code": type(error).__name__}})
                raise

    def _check_control(self, job_id: str) -> None:
        action = self.store.control(job_id)
        if action:
            raise InterruptedTransfer(action)

    def _reserve(self, job: DownloadJob) -> None:
        # Staging needs the expected bytes; a second file-sized allowance covers
        # possible assembly/copy overhead. Publication itself uses a hard link.
        needed = job.expected_bytes * 2
        free = shutil.disk_usage(self.staging_root).free
        if free < needed + sum(self._reserved.values()) + self.min_free_bytes:
            raise OSError(28, "Insufficient reserved disk space")
        self._reserved[job.id] = needed

    async def _run(self, job_id: str) -> None:
        job = self.store.get(job_id)
        if job is None:
            return
        try:
            part, staged = self._paths(job)
            if not staged.exists():
                self._reserve(job)
            self._check_control(job_id)
            message = await self.source.fetch(job.chat_id, job.message_id)
            document = getattr(message, "document", None)
            if (getattr(document, "id", None) != job.media_id or
                    getattr(document, "size", None) != job.expected_bytes or
                    getattr(message, "id", None) != job.message_id):
                raise SourceUnavailable
            # The baseline Telethon adapter has no validated resume contract.
            # An owned partial is therefore safely truncated and downloaded anew.
            progress = Transfer(Intake(job.owner_id, job.chat_id, job.message_id,
                                       job.media_id, job.filename, job.expected_bytes,
                                       job.mime_hint, job.received_at), job.id, part, staged)
            if not staged.exists():
                self.store.progress(job_id, self.owner, 0, None, None)
                with part.open("wb") as raw:
                    writer = SpaceCheckedWriter(raw, self.staging_root, job.expected_bytes,
                                                self.min_free_bytes,
                                                lambda: self._check_control(job_id))

                    def report(current: int, total: int) -> None:
                        self._check_control(job_id)
                        if progress.progress(current, total):
                            self.store.progress(job_id, self.owner, progress.bytes_done,
                                                progress.speed_bytes_per_second,
                                                progress.eta_seconds)

                    await self.source.download_media(message, file=writer, progress_callback=report)
                    raw.flush()
                    os.fsync(raw.fileno())
            self._check_control(job_id)
            candidate = staged if staged.exists() else part
            if candidate.stat().st_size != job.expected_bytes:
                raise ValueError("size_mismatch")
            self.store.transition(job_id, State.VERIFYING, expected_worker=self.owner,
                                  bytes_done=job.expected_bytes, speed_bps=None,
                                  eta_seconds=None)
            digest = await asyncio.to_thread(sha256_file, candidate)
            self._check_control(job_id)
            if candidate.stat().st_size != job.expected_bytes:
                raise ValueError("size_mismatch")
            if candidate == part:
                os.link(part, staged)
                part.unlink()
            target_name = f"{job.id}_{job.filename}"
            self.store.begin_publication(job_id, target_name, digest,
                                         job.expected_bytes, self.owner)
            # Once publishing begins, cancellation waits for reconciliation.
            publication = asyncio.create_task(self._publish(
                job_id, staged, target_name, digest, job.expected_bytes))
            try:
                await asyncio.shield(publication)
            except asyncio.CancelledError:
                await publication
                raise
        except InterruptedTransfer as error:
            target = State.PAUSED if error.action == "pause" else State.CANCELLED
            self.store.transition(job_id, target, expected_worker=self.owner, control=None,
                                  worker_id=None, speed_bps=None, eta_seconds=None)
        except asyncio.CancelledError:
            # Shutdown leaves the durable state for startup reconciliation.
            raise
        except RateLimited as error:
            self._retry(job_id, "flood_wait", max(error.seconds, 0))
        except (SourceUnavailable, ValueError, PermissionError) as error:
            code = ("source_unavailable" if isinstance(error, SourceUnavailable)
                    else "permission_denied" if isinstance(error, PermissionError)
                    else "size_mismatch" if str(error) == "size_mismatch" else "invalid_input")
            self._fail(job_id, code)
        except (ConnectionError, TimeoutError):
            self._retry(job_id, "network_transient")
        except OSError as error:
            if error.errno == 28:
                self._fail(job_id, "disk_full")
            elif isinstance(error, PermissionError):
                self._fail(job_id, "permission_denied")
            else:
                self._retry(job_id, "storage_transient")
        except Exception as error:
            logger.warning("download_source_failed", extra={"context": {
                "job_id": job_id, "stage": "transfer", "error_code": type(error).__name__}})
            self._retry(job_id, "network_transient")
        finally:
            self._reserved.pop(job_id, None)
            self._wake.set()

    def _retry(self, job_id: str, code: str, delay: float | None = None) -> None:
        from datetime import timedelta

        job = self.store.get(job_id)
        if job is None or State(job.state) not in {State.DOWNLOADING, State.VERIFYING}:
            return
        if job.attempt >= self.max_attempts:
            self._fail(job_id, code)
            return
        backoff = min(300.0, 2 ** min(job.attempt, 8) + random.uniform(0, 1))
        wait = max(backoff, delay or 0)
        self.store.transition(job_id, State.RETRY_WAIT, code=code, expected_worker=self.owner,
                              next_eligible_at=utcnow() + timedelta(seconds=wait),
                              worker_id=None, speed_bps=None, eta_seconds=None)

    def _fail(self, job_id: str, code: str) -> None:
        job = self.store.get(job_id)
        if job and State(job.state) not in {State.COMPLETED, State.FAILED, State.CANCELLED}:
            self.store.transition(job_id, State.FAILED, code=code,
                                  worker_id=None, speed_bps=None, eta_seconds=None)

    async def _publish(self, job_id: str, staged: Path, name: str, digest: str,
                       expected: int) -> None:
        target = self.media_root.resolve(strict=True) / name
        _reject_links(target)
        if not target.exists():
            # link creates a destination atomically and fails on collision on
            # Windows and POSIX. Both roots are required to share a volume.
            try:
                os.link(staged, target)
            except FileExistsError:
                pass  # A competing creator is assessed against the journal below.
        if (target.stat().st_size != expected or
                await asyncio.to_thread(sha256_file, target) != digest):
            self._fail(job_id, "publication_collision")
            return
        self.store.complete_publication(job_id)
        if staged.exists() and staged.samefile(target):
            staged.unlink()

    async def _reconcile_publications(self) -> None:
        for journal in self.store.pending_publications():
            job = self.store.get(journal.job_id)
            if job is None or State(job.state) != State.PUBLISHING:
                continue
            _, staged = self._paths(job)
            target = self.media_root.resolve(strict=True) / journal.target_name
            _reject_links(target)
            if target.exists():
                if (target.stat().st_size == journal.expected_bytes and
                        await asyncio.to_thread(sha256_file, target) == journal.sha256):
                    self.store.complete_publication(job.id)
                else:
                    self._fail(job.id, "publication_collision")
            elif staged.exists() and staged.stat().st_size == journal.expected_bytes:
                if await asyncio.to_thread(sha256_file, staged) == journal.sha256:
                    await self._publish(job.id, staged, journal.target_name,
                                        journal.sha256, journal.expected_bytes)
                else:
                    self._fail(job.id, "publication_mismatch")
            else:
                self._fail(job.id, "publication_missing")


def describe_job(job: DownloadJob) -> str:
    speed = f"{job.speed_bps / 1024**2:.2f} MiB/s" if job.speed_bps else "unknown speed"
    eta = f"{job.eta_seconds:.0f}s ETA" if job.eta_seconds is not None else "ETA unknown"
    if job.state != State.DOWNLOADING:
        speed, eta = "unknown speed", "ETA unknown"
    request = f"; {job.control} requested" if job.control else ""
    code = f" ({job.error_code})" if job.error_code else ""
    return (f"{job.id}: {job.state}{code}{request}; "
            f"{job.bytes_done}/{job.expected_bytes} bytes; {speed}; {eta}")
