"""Isolated, opt-in sequential-transfer benchmarks; never writes download jobs."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter, process_time
from uuid import uuid4

CHUNK = bytes(256 * 1024)
DEFAULT_RESULTS = Path("data/benchmarks/results.jsonl")
SAFE_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def append_result(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def summarize(records: list[dict[str, object]]) -> dict[str, object]:
    good = [float(row["throughput_mib_s"]) for row in records if row["integrity"] is True]
    return {
        "runs": len(records), "verified": len(good),
        "median_mib_s": median(good) if good else None,
        "range_mib_s": [min(good), max(good)] if good else None,
    }


async def run_once(*, fetch: object, download: object, expected_bytes: int,
                   expected_sha256: str, directory: Path, fixture_id: str,
                   transport: str, test_id: str, run_number: int,
                   environment: dict[str, object]) -> dict[str, object]:
    output = directory / f"run-{run_number}.part"
    record: dict[str, object] = {
        "schema_version": 1, "test_id": test_id, "run": run_number,
        "timestamp_utc": datetime.now(UTC).isoformat(), "transport": transport,
        "configuration": {"sequential": True, "workers": 1, "automatic_retries": 0},
        "fixture_id": fixture_id, "expected_bytes": expected_bytes,
        "environment": environment, "elapsed_transfer_seconds": None,
        "throughput_mib_s": None, "process_cpu_seconds": None,
        "python_peak_bytes": None, "disk_free_before_bytes": None,
        "disk_free_after_bytes": None, "bytes_received": 0,
        "retry_count": 0, "flood_wait_seconds": None, "error_code": None,
        "integrity": False,
    }
    started = None
    tracemalloc.start()
    cpu_start = process_time()
    try:
        record["disk_free_before_bytes"] = shutil.disk_usage(directory).free
        message = await fetch()
        with output.open("xb") as stream:
            started = perf_counter()
            await download(message, stream, lambda _current, _total: None)
            stream.flush()
            os.fsync(stream.fileno())
        elapsed = perf_counter() - started
        record["elapsed_transfer_seconds"] = elapsed
        record["bytes_received"] = output.stat().st_size
        record["throughput_mib_s"] = output.stat().st_size / 1024**2 / elapsed
        record["integrity"] = (output.stat().st_size == expected_bytes
                               and hash_file(output) == expected_sha256)
        if not record["integrity"]:
            record["error_code"] = "integrity_mismatch"
    except Exception as error:
        # Exception text may contain private references or paths.
        if started is not None:
            record["elapsed_transfer_seconds"] = perf_counter() - started
        record["error_code"] = type(error).__name__
        seconds = getattr(error, "seconds", None)
        if type(seconds) is int and seconds >= 0:
            record["flood_wait_seconds"] = seconds
        if output.exists():
            record["bytes_received"] = output.stat().st_size
    finally:
        record["process_cpu_seconds"] = process_time() - cpu_start
        record["python_peak_bytes"] = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        record["disk_free_after_bytes"] = shutil.disk_usage(directory).free
    return record


async def synthetic_case(size_mib: int) -> tuple[object, object, int, str]:
    count = size_mib * 4
    digest = hashlib.sha256()
    for _ in range(count):
        digest.update(CHUNK)

    async def fetch() -> object:
        return object()

    async def download(_message: object, stream: object, callback: object) -> None:
        for index in range(count):
            stream.write(CHUNK)
            callback((index + 1) * len(CHUNK), count * len(CHUNK))
            await asyncio.sleep(0)

    return fetch, download, count * len(CHUNK), digest.hexdigest()


async def benchmark(args: argparse.Namespace) -> int:
    if not SAFE_LABEL.fullmatch(args.fixture_id):
        raise ValueError("Fixture ID must be a short, non-sensitive label")
    if args.runs < 1 or args.runs > 20:
        raise ValueError("Runs must be between 1 and 20")
    if args.mode == "synthetic":
        if args.size_mib < 1 or args.size_mib > 1024:
            raise ValueError("Synthetic size must be between 1 and 1024 MiB")
        fetch, download, size, digest = await synthetic_case(args.size_mib)
        transport = "synthetic-sequential-staging"
        root = Path("data/benchmarks/tmp")
        environment = {"python": platform.python_version(), "os": platform.platform(),
                       "cryptg_active": False, "network": "none", "destination": "local"}
        client = None
    else:
        if args.fixture is None or (args.message_id is None and args.job_id is None):
            raise ValueError("Telegram mode needs --fixture and --job-id or --message-id")
        from telethon import TelegramClient
        from telethon import __version__ as telethon_version
        from telethon.crypto.aes import cryptg

        from app.config import Settings
        from app.domain.intake import Intake
        from app.infrastructure.database.downloads import DownloadStore
        from app.infrastructure.database.session import initialize_database

        settings = Settings()
        if not all((settings.telegram_api_id, settings.telegram_api_hash,
                    settings.telegram_bot_token, settings.telegram_owner_id)):
            raise ValueError("Telegram credentials and owner ID must be configured locally")
        message_id = args.message_id
        if args.job_id is not None:
            database = initialize_database(settings.database_url)
            try:
                job = DownloadStore(database.session_factory).get(args.job_id)
                if job is None or job.owner_id != settings.telegram_owner_id:
                    raise ValueError("Unknown owner job ID")
                message_id = job.message_id
            finally:
                database.dispose()
        fixture = args.fixture.resolve(strict=True)
        if not fixture.is_file():
            raise ValueError("Fixture must be a regular file")
        size, digest = fixture.stat().st_size, hash_file(fixture)
        client = TelegramClient(str(Path("data") / "telegram_bot"),
                                settings.telegram_api_id, settings.telegram_api_hash)
        await client.start(bot_token=settings.telegram_bot_token)

        async def fetch() -> object:
            message = await client.get_messages(settings.telegram_owner_id, ids=message_id)
            intake = Intake.from_message(owner_id=settings.telegram_owner_id,
                                         chat_id=settings.telegram_owner_id, message=message)
            if intake.expected_bytes != size:
                raise ValueError("fixture_size_mismatch")
            return message

        async def download(message: object, stream: object, callback: object) -> None:
            await client.download_media(message, file=stream, progress_callback=callback)

        transport = "telethon-cryptg" if cryptg is not None else "telethon-python-crypto"
        root = settings.staging_root / "benchmark"
        environment = {"python": platform.python_version(), "os": platform.platform(),
                       "telethon": telethon_version, "cryptg_active": cryptg is not None,
                       "network": "owner-run-live", "destination": "staging-root"}
    root.mkdir(parents=True, exist_ok=True)
    test_id = uuid4().hex
    records = []
    try:
        with tempfile.TemporaryDirectory(prefix="run-", dir=root) as temporary:
            for index in range(1, args.runs + 1):
                record = await run_once(
                    fetch=fetch, download=download, expected_bytes=size,
                    expected_sha256=digest, directory=Path(temporary),
                    fixture_id=args.fixture_id, transport=transport,
                    test_id=test_id, run_number=index, environment=environment,
                )
                append_result(args.results, record)
                records.append(record)
                print(json.dumps({"run": index, "integrity": record["integrity"],
                                  "elapsed_transfer_seconds": record["elapsed_transfer_seconds"],
                                  "throughput_mib_s": record["throughput_mib_s"],
                                  "error_code": record["error_code"]}))
                if record["flood_wait_seconds"] is not None:
                    break
    finally:
        if client is not None:
            await client.disconnect()
    print(json.dumps({"test_id": test_id, "transport": transport,
                      "summary": summarize(records)}))
    return 0 if len(records) == args.runs and all(r["integrity"] for r in records) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("synthetic", "telegram"), default="synthetic")
    parser.add_argument("--fixture-id", default="synthetic-16mib")
    parser.add_argument("--fixture", type=Path, help="Owner's authorized local original")
    parser.add_argument("--message-id", type=int, help="Private bot chat message ID")
    parser.add_argument("--job-id", help="Existing owner job ID; resolves source message locally")
    parser.add_argument("--size-mib", type=int, default=16)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    try:
        return asyncio.run(benchmark(parser.parse_args()))
    except Exception as error:
        # Setup failures must not print private paths, messages or access references.
        print(f"Benchmark setup failed: {type(error).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
