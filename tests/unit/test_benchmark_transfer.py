"""Benchmark record and integrity checks with no Telegram or private media."""

import json

import pytest
from scripts.benchmark_transfer import append_result, run_once, summarize, synthetic_case


@pytest.mark.asyncio
async def test_synthetic_run_verifies_fixture(tmp_path):
    fetch, download, size, digest = await synthetic_case(1)
    record = await run_once(
        fetch=fetch, download=download, expected_bytes=size, expected_sha256=digest,
        directory=tmp_path, fixture_id="synthetic", transport="synthetic",
        test_id="test", run_number=1, environment={"network": "none"},
    )
    assert record["integrity"] is True
    assert record["bytes_received"] == size
    assert record["throughput_mib_s"] > 0
    assert record["python_peak_bytes"] > 0
    result = tmp_path / "results.jsonl"
    append_result(result, record)
    assert json.loads(result.read_text(encoding="utf-8"))["test_id"] == "test"


@pytest.mark.asyncio
async def test_hash_mismatch_is_recorded(tmp_path):
    fetch, download, size, _digest = await synthetic_case(1)
    record = await run_once(
        fetch=fetch, download=download, expected_bytes=size,
        expected_sha256="0" * 64, directory=tmp_path, fixture_id="synthetic",
        transport="synthetic", test_id="test", run_number=1, environment={},
    )
    assert record["integrity"] is False
    assert record["error_code"] == "integrity_mismatch"


@pytest.mark.asyncio
async def test_source_error_redacts_exception_text_and_stops_transfer(tmp_path):
    async def fetch():
        return object()

    async def download(_message, _stream, _callback):
        raise RuntimeError("secret private message text")

    record = await run_once(
        fetch=fetch, download=download, expected_bytes=1, expected_sha256="0" * 64,
        directory=tmp_path, fixture_id="synthetic", transport="synthetic",
        test_id="test", run_number=1, environment={},
    )
    assert record["error_code"] == "RuntimeError"
    assert "secret" not in json.dumps(record)


def test_summary_uses_verified_median_and_range():
    rows = [
        {"integrity": True, "throughput_mib_s": 4},
        {"integrity": True, "throughput_mib_s": 6},
        {"integrity": True, "throughput_mib_s": 8},
        {"integrity": False, "throughput_mib_s": 100},
    ]
    assert summarize(rows) == {
        "runs": 4, "verified": 3, "median_mib_s": 6, "range_mib_s": [4, 8],
    }
