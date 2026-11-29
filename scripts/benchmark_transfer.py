"""Benchmark the existing sequential staging path with synthetic bytes only."""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from app.domain.intake import Intake
from app.services.intake_transfer import IntakeTransferService

CHUNK = bytes(256 * 1024)
CHUNKS = 64


class SyntheticSource:
    async def download_media(self, message: object, *, file: object,
                             progress_callback: object) -> None:
        for index in range(CHUNKS):
            file.write(CHUNK)
            progress_callback((index + 1) * len(CHUNK), CHUNKS * len(CHUNK))
            await asyncio.sleep(0)


async def benchmark() -> None:
    Path("data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="data") as directory:
        intake = Intake(
            owner_id=1, chat_id=1, message_id=1, media_id=1,
            original_filename="synthetic.mkv", expected_bytes=CHUNKS * len(CHUNK),
            mime_hint=None, received_at=datetime.now(UTC),
        )
        service = IntakeTransferService(SyntheticSource(), Path(directory), max_active=1)
        start = perf_counter()
        transfer = service.submit(intake, object())
        await service._tasks[transfer.job_id]
        elapsed = perf_counter() - start
        digest = hashlib.sha256()
        with transfer.staged.open("rb") as output:
            for block in iter(lambda: output.read(len(CHUNK)), b""):
                digest.update(block)
        expected = hashlib.sha256()
        for _ in range(CHUNKS):
            expected.update(CHUNK)
        assert transfer.state == "staged"
        assert digest.digest() == expected.digest()
        print(f"synthetic_staging_mib_s={CHUNKS * len(CHUNK) / 1024**2 / elapsed:.2f}")
        print(f"bytes_verified={transfer.staged.stat().st_size}")
        await service.stop()


if __name__ == "__main__":
    asyncio.run(benchmark())
