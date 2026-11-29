from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.bot.telegram import Bot, authorized
from app.domain.intake import Intake
from app.infrastructure.storage.staging import display_filename, make_stage
from app.services.intake_transfer import IntakeTransferService, Transfer, describe


def media_message(filename: str = "sample.mkv", size: int = 8) -> object:
    return SimpleNamespace(
        id=42,
        date=datetime.now(UTC),
        document=SimpleNamespace(id=99, size=size, mime_type="video/x-matroska"),
        file=SimpleNamespace(name=filename),
    )


@pytest.mark.parametrize("sender,chat,private,allowed", [
    (7, 7, True, True),
    (8, 8, True, False),
    (7, -100, False, False),
    (7, 8, True, False),
])
def test_owner_and_private_chat(sender: int, chat: int, private: bool,
                                allowed: bool) -> None:
    event = SimpleNamespace(sender_id=sender, chat_id=chat, is_private=private)
    assert authorized(event, 7) is allowed


def test_intake_validates_size_type_and_extension() -> None:
    intake = Intake.from_message(owner_id=7, chat_id=7, message=media_message())
    assert (intake.message_id, intake.media_id, intake.expected_bytes) == (42, 99, 8)
    for name, size in [("unsafe.exe", 8), ("video.mkv", 0), ("video.mkv", -1),
                       ("video.mkv", 21 * 1024**3)]:
        with pytest.raises(ValueError):
            Intake.from_message(owner_id=7, chat_id=7, message=media_message(name, size))


@pytest.mark.parametrize("raw,expected", [
    (r"..\..\CON.mkv", "_CON.mkv"),
    ("NUL.mp4", "_NUL.mp4"),
    ("trailing. ", "trailing"),
    ("a/b:c?.mkv", "b_c_.mkv"),
])
def test_windows_display_filename(raw: str, expected: str) -> None:
    assert display_filename(raw) == expected


def test_stage_uses_generated_directory_and_rejects_junction_escape(tmp_path: Path) -> None:
    root = tmp_path / "staging"
    job_id, part, staged = make_stage(root, r"..\..\CON.mkv")
    assert part.parent == root / job_id
    assert staged.name == "_CON.mkv"
    assert len(job_id) == 32
    link = tmp_path / "link"
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        return  # Windows may not allow symlink creation without developer mode.
    with pytest.raises(ValueError, match="link or junction"):
        make_stage(link, "movie.mkv")


class FakeSource:
    async def download_media(self, message: object, *, file: object,
                             progress_callback: object) -> None:
        for count, chunk in enumerate((b"abcd", b"efgh"), 1):
            file.write(chunk)
            progress_callback(count * 4, 8)
            await asyncio.sleep(0)


class FakeClient:
    def add_event_handler(self, handler: object, event: object) -> None:
        self.handler = handler

    def remove_event_handler(self, handler: object) -> None:
        assert handler == self.handler


@pytest.mark.asyncio
async def test_unauthorized_event_has_no_response_or_staging(tmp_path: Path) -> None:
    client = FakeClient()
    service = IntakeTransferService(FakeSource(), tmp_path, max_active=1)
    bot = Bot(client, 7, service)
    responses: list[str] = []

    async def respond(text: str) -> None:
        responses.append(text)

    event = SimpleNamespace(sender_id=8, chat_id=8, is_private=True,
                            message=media_message(), respond=respond)
    await bot.handle(event)
    assert not responses
    assert not service.jobs
    assert list(tmp_path.iterdir()) == []
    await bot.stop()


@pytest.mark.asyncio
async def test_transfer_streams_to_staging_and_checks_length(tmp_path: Path) -> None:
    message = media_message()
    intake = Intake.from_message(owner_id=7, chat_id=7, message=message)
    service = IntakeTransferService(FakeSource(), tmp_path, max_active=1)
    transfer = service.submit(intake, message)
    await service._tasks[transfer.job_id]
    assert transfer.state == "staged"
    assert transfer.staged.read_bytes() == b"abcdefgh"
    assert not transfer.part.exists()
    with pytest.raises(ValueError, match="already"):
        service.submit(intake, message)
    await service.stop()


@pytest.mark.asyncio
async def test_incomplete_transfer_keeps_part_and_reports_failure(tmp_path: Path) -> None:
    message = media_message(size=9)
    intake = Intake.from_message(owner_id=7, chat_id=7, message=message)
    service = IntakeTransferService(FakeSource(), tmp_path, max_active=1)
    transfer = service.submit(intake, message)
    await service._tasks[transfer.job_id]
    assert transfer.state == "failed"
    assert transfer.error_code == "size_mismatch"
    assert transfer.part.stat().st_size == 8
    assert not transfer.staged.exists()


@pytest.mark.asyncio
async def test_source_failure_logs_only_exception_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class BrokenSource:
        async def download_media(self, message: object, *, file: object,
                                 progress_callback: object) -> None:
            raise RuntimeError("private message and credential must not be logged")

    message = media_message()
    intake = Intake.from_message(owner_id=7, chat_id=7, message=message)
    service = IntakeTransferService(BrokenSource(), tmp_path, max_active=1)
    logged: list[tuple[str, dict[str, object]]] = []

    def capture(message: str, *, extra: dict[str, object]) -> None:
        logged.append((message, extra))

    monkeypatch.setattr("app.services.intake_transfer.logger.warning", capture)
    transfer = service.submit(intake, message)
    await service._tasks[transfer.job_id]
    assert transfer.error_code == "source_error"
    assert logged[0][1]["context"]["error_code"] == "RuntimeError"
    assert "private message" not in str(logged)


def test_progress_uses_bounded_window_and_throttles(tmp_path: Path) -> None:
    intake = Intake.from_message(owner_id=7, chat_id=7, message=media_message(size=100))
    transfer = Transfer(intake, "job", tmp_path / "x.part", tmp_path / "x")
    assert transfer.progress(10, 100, now=10) is True
    assert transfer.progress(30, 100, now=11) is False
    assert transfer.speed_bytes_per_second == 20
    assert transfer.eta_seconds == 3.5
    assert transfer.progress(50, 100, now=14) is True
    transfer.progress(90, 100, now=30)
    assert transfer.speed_bytes_per_second is None


def test_failed_status_does_not_show_stale_speed_or_eta(tmp_path: Path) -> None:
    intake = Intake.from_message(owner_id=7, chat_id=7, message=media_message(size=100))
    transfer = Transfer(intake, "job", tmp_path / "x.part", tmp_path / "x")
    transfer.progress(10, 100, now=10)
    transfer.progress(30, 100, now=11)
    transfer.state = "failed"
    transfer.error_code = "source_error"
    rendered = describe(transfer)
    assert "failed (source_error)" in rendered
    assert "0.00 MiB/s" not in rendered
    assert "4s ETA" not in rendered
