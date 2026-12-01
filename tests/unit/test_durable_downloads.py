from __future__ import annotations

import asyncio
import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.domain.downloads import State, validate_transition
from app.domain.intake import Intake
from app.infrastructure.database.downloads import DownloadStore, utcnow
from app.infrastructure.database.models import Base, DownloadEvent, PublicationJournal
from app.infrastructure.database.session import initialize_database
from app.services.durable_downloads import DurableDownloadService
from app.services.intake_transfer import RateLimited


def message(size: int = 8, message_id: int = 42) -> object:
    return SimpleNamespace(
        id=message_id, date=datetime.now(UTC),
        document=SimpleNamespace(id=99, size=size, mime_type="video/x-matroska"),
        file=SimpleNamespace(name="clip.mkv"), raw_text="",
    )


class Source:
    def __init__(self, payload: bytes = b"abcdefgh") -> None:
        self.payload = payload
        self.calls = 0
        self.failure: Exception | None = None
        self.gate: asyncio.Event | None = None

    async def fetch(self, chat_id: int, message_id: int) -> object:
        assert chat_id == 7
        return message(len(self.payload), message_id)

    async def download_media(self, source: object, *, file: object,
                             progress_callback: object) -> None:
        self.calls += 1
        if self.failure:
            raise self.failure
        half = len(self.payload) // 2
        file.write(self.payload[:half])
        progress_callback(half, len(self.payload))
        if self.gate:
            await self.gate.wait()
        file.write(self.payload[half:])
        progress_callback(len(self.payload), len(self.payload))


@pytest.fixture
def setup(tmp_path: Path) -> tuple[DownloadStore, Path, Path, object]:
    database = initialize_database(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(database.engine)
    yield DownloadStore(database.session_factory), tmp_path / "stage", tmp_path / "media", database
    database.dispose()


def intake(size: int = 8, message_id: int = 42) -> Intake:
    return Intake.from_message(owner_id=7, chat_id=7, message=message(size, message_id))


async def until(store: DownloadStore, job_id: str, state: State) -> object:
    for _ in range(300):
        job = store.get(job_id)
        if job and job.state == state:
            return job
        await asyncio.sleep(0.01)
    raise AssertionError(f"Job did not reach {state}")


def test_transitions_duplicate_intake_and_claim(setup: tuple) -> None:
    store = setup[0]
    store.require_schema()
    first, created = store.intake(intake())
    assert created
    same, created = store.intake(intake())
    assert not created and same.id == first.id
    fresh, created = store.intake(intake(), redownload=True)
    assert created and fresh.id != first.id and fresh.source_generation == 1
    with pytest.raises(ValueError, match="Invalid"):
        validate_transition(State.QUEUED, State.COMPLETED)
    with pytest.raises(ValueError, match="Invalid"):
        store.transition(first.id, State.COMPLETED)
    claimed = store.claim("worker-1")
    assert claimed is not None and claimed.id == first.id
    second = store.claim("worker-2")
    assert second is not None and second.id == fresh.id
    assert store.claim("worker-3") is None
    assert claimed.attempt == 1


def test_missing_migration_is_actionable(tmp_path: Path) -> None:
    database = initialize_database(f"sqlite:///{tmp_path / 'unmigrated.db'}")
    try:
        store = DownloadStore(database.session_factory)
        with pytest.raises(RuntimeError, match="Download database migration is missing"):
            store.require_schema()
    finally:
        database.dispose()


@pytest.mark.asyncio
async def test_transfer_verifies_and_publishes(setup: tuple) -> None:
    store, stage, media, database = setup
    source = Source()
    service = DurableDownloadService(source, store, stage, media)
    job, _ = service.submit(intake())
    await service.start()
    try:
        completed = await until(store, job.id, State.COMPLETED)
        target = media / f"{job.id}_clip.mkv"
        assert target.read_bytes() == source.payload
        assert completed.sha256 == hashlib.sha256(source.payload).hexdigest()
        assert completed.bytes_done == len(source.payload)
        with database.session_factory() as session:
            journal = session.get(PublicationJournal, job.id)
            assert journal.completed_at is not None
            events = session.query(DownloadEvent).filter_by(job_id=job.id).all()
            assert [event.new_state for event in events] == [
                State.QUEUED, State.DOWNLOADING, State.VERIFYING,
                State.PUBLISHING, State.COMPLETED,
            ]
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_pause_resume_and_cancel_are_cooperative(setup: tuple) -> None:
    store, stage, media, _ = setup
    source = Source()
    source.gate = asyncio.Event()
    service = DurableDownloadService(source, store, stage, media)
    job, _ = service.submit(intake())
    await service.start()
    try:
        await until(store, job.id, State.DOWNLOADING)
        while store.get(job.id).bytes_done == 0:
            await asyncio.sleep(0.01)
        requested = service.control(job.id, "pause")
        assert requested.state == State.DOWNLOADING and requested.control == "pause"
        source.gate.set()
        await until(store, job.id, State.PAUSED)
        assert not list(media.iterdir())
        service.control(job.id, "resume")
        await until(store, job.id, State.COMPLETED)
        assert source.calls == 2
        other, _ = service.submit(intake(message_id=43))
        service.control(other.id, "cancel")
        assert store.get(other.id).state == State.CANCELLED
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_flood_wait_retry_and_disk_full(setup: tuple,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    store, stage, media, _ = setup
    source = Source()
    source.failure = RateLimited(60)
    service = DurableDownloadService(source, store, stage, media)
    job, _ = service.submit(intake())
    await service.start()
    try:
        retry = await until(store, job.id, State.RETRY_WAIT)
        assert retry.next_eligible_at > utcnow()
        assert retry.error_code == "flood_wait" and retry.attempt == 1
    finally:
        await service.stop()
    other, _ = store.intake(intake(message_id=44))
    service = DurableDownloadService(Source(), store, stage, media)
    monkeypatch.setattr("app.services.durable_downloads.shutil.disk_usage",
                        lambda _: SimpleNamespace(free=0))
    await service.start()
    try:
        failed = await until(store, other.id, State.FAILED)
        assert failed.error_code == "disk_full" and failed.attempt == 1
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_retry_limit_and_size_mismatch_are_terminal(setup: tuple) -> None:
    store, stage, media, _ = setup
    source = Source()
    source.failure = ConnectionError("transient network failure")
    service = DurableDownloadService(source, store, stage, media, max_attempts=1)
    first, _ = service.submit(intake())
    await service.start()
    try:
        failed = await until(store, first.id, State.FAILED)
        assert failed.error_code == "network_transient" and failed.attempt == 1
        assert failed.next_eligible_at is None
    finally:
        await service.stop()

    class ShortSource(Source):
        async def download_media(self, source: object, *, file: object,
                                 progress_callback: object) -> None:
            file.write(b"short")
            progress_callback(5, 8)

    second, _ = store.intake(intake(message_id=43))
    service = DurableDownloadService(ShortSource(), store, stage, media)
    await service.start()
    try:
        failed = await until(store, second.id, State.FAILED)
        assert failed.error_code == "size_mismatch" and failed.attempt == 1
        assert not (media / f"{second.id}_clip.mkv").exists()
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_restart_reconciles_partial_then_restarts(setup: tuple) -> None:
    store, stage, media, _ = setup
    job, _ = store.intake(intake())
    claimed = store.claim("old-worker")
    assert claimed.id == job.id
    directory = stage / job.id
    directory.mkdir(parents=True)
    (directory / "clip.mkv.part").write_bytes(b"abc")
    store.request(job.id, "pause")
    service = DurableDownloadService(Source(), store, stage, media)
    await service.start()
    try:
        paused = await until(store, job.id, State.PAUSED)
        assert paused.bytes_done == 3 and paused.worker_id is None
        service.control(job.id, "resume")
        await until(store, job.id, State.COMPLETED)
        assert (media / f"{job.id}_clip.mkv").read_bytes() == b"abcdefgh"
    finally:
        await service.stop()


@pytest.mark.asyncio
async def test_recover_staged_file_before_journal(setup: tuple) -> None:
    store, stage, media, _ = setup
    job, _ = store.intake(intake())
    store.claim("old-worker")
    store.transition(job.id, State.VERIFYING, expected_worker="old-worker")
    directory = stage / job.id
    directory.mkdir(parents=True)
    (directory / "clip.mkv").write_bytes(b"abcdefgh")
    source = Source()
    service = DurableDownloadService(source, store, stage, media)
    await service.start()
    try:
        await until(store, job.id, State.COMPLETED)
        assert source.calls == 0
        assert (media / f"{job.id}_clip.mkv").read_bytes() == b"abcdefgh"
    finally:
        await service.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["before_link", "after_link", "collision"])
async def test_publication_recovery(setup: tuple, boundary: str) -> None:
    store, stage, media, _ = setup
    stage.mkdir()
    media.mkdir()
    job, _ = store.intake(intake())
    store.claim("old-worker")
    store.transition(job.id, State.VERIFYING, expected_worker="old-worker")
    directory = stage / job.id
    directory.mkdir()
    staged = directory / "clip.mkv"
    staged.write_bytes(b"abcdefgh")
    digest = hashlib.sha256(b"abcdefgh").hexdigest()
    name = f"{job.id}_clip.mkv"
    store.begin_publication(job.id, name, digest, 8, "old-worker")
    if boundary == "after_link":
        os.link(staged, media / name)
    elif boundary == "collision":
        (media / name).write_bytes(b"badbytes")
    service = DurableDownloadService(Source(), store, stage, media)
    await service.start()
    try:
        result = store.get(job.id)
        if boundary == "collision":
            assert result.state == State.FAILED
            assert result.error_code == "publication_collision"
            assert (media / name).read_bytes() == b"badbytes"
        else:
            assert result.state == State.COMPLETED
            assert (media / name).read_bytes() == b"abcdefgh"
    finally:
        await service.stop()
