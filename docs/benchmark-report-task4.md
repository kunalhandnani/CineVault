# Task 4 benchmark report — updated 2026-12-02

## Method

The default durable downloader remains sequential Telethon `download_media`. The
standalone benchmark uses the same API for live runs without creating download
jobs. A run fetches the same authorized owner message, streams it to a unique
temporary file on the staging drive, flushes it, and checks length and SHA-256
against the selected local fixture. For an independent source check this should
be the owner's original upload, not an earlier CineVault download. Transfer
time includes write and final
flush, but excludes source lookup and post-transfer hashing. Failed integrity
runs never contribute to throughput statistics. The JSONL record is stored in
ignored `data/benchmarks/results.jsonl`, separate from SQLite job state.

Use the same fixture, PC, destination, and network for each configuration.
Stop the bot and unrelated downloads, note time of day, connection and cache
conditions, run at least three repeats, and compare medians and full ranges.
Repeated downloads may benefit from Telegram or OS caching. A flood wait stops
the benchmark; honor the requested delay before any further attempt. Do not
benchmark content that you are not authorized to retain. Do not publish private
fixture hashes, message IDs, paths or JSONL records.

Memory is Python's `tracemalloc` peak, not total process RSS. CPU is process
time for the entire run, including fixture verification. Disk observations are
free bytes before and after each run, not disk bandwidth. This harness has no
automatic retry (`retry_count=0`); it records the safe error class and any
flood-wait seconds. No measurement here includes Telegram Desktop.

## Recorded measurements

| Configuration | Fixture | Verified | Transfer throughput (MiB/s) | Interpretation |
|---|---|---:|---:|---|
| Synthetic sequential staging, no network | Deterministic 16 MiB zeros, 256 KiB writes | 3/3 | Median 77.68; range 68.96–102.19 | Local staging check only; not Telethon throughput |
| Telethon with Cryptg | Authorized video; selected fixture was a previously published local copy | 3/3 against that copy | Median 2.159; range 1.838–2.172 | Owner also confirmed original and selected copy have identical byte counts and SHA-256 |
| Telethon without Cryptg | Same video | Pending | — | Separate comparable environment required |
| Telegram Desktop | Same video | Pending | — | Owner must time and verify independently |
| Range-parallel transfer | Same video | Not implemented | — | Unsupported by current evidence gate |

The synthetic run's 16,777,216-byte output matched its generated SHA-256 on
all three runs. Raw records include timestamps, environment, elapsed seconds,
Python peak memory, process CPU seconds, and disk free observations. Run ID:
`e9b53abfc1b04dcd95a155f3fb30cb4b`. This is a newly measured local result,
not a claim that the live downloader reaches these rates.

The owner-run Telethon/Cryptg series `ff059061854c42e793d6ea36f3783a2a`
reported verified transfer times of 225.670, 227.084 and 266.667 seconds,
with throughputs of 2.172, 2.159 and 1.838 MiB/s respectively. All three
reported `integrity=true` and no error code. The Cryptg transport label was
reported by the script, which detects the active backend. These are three
real live measurements, but the fixture selected in the owner's screenshot
was a previously published CineVault file. The owner subsequently confirmed
that this file and the original upload have identical byte counts and SHA-256,
so the three benchmark outputs also match that original by hash comparison.
This is an owner-reported check; the agent did not access either file. Time of
day, network conditions and cache effects for
this series were not recorded by the owner; the raw local JSONL has timestamps.

## Decision and gate

The prior owner-run Task 3 transfer verified 143,131,673 bytes and matching
SHA-256, showing one correct completed live transfer, but it did not capture
repeatable full transfer timing. A progress snapshot of 2.11 MiB/s is not a
benchmark result. We now have a repeat-run Telethon/Cryptg measurement and an
owner-confirmed original-file hash match, but no no-Cryptg A/B. Therefore no
parallel range prototype or new feature flag is warranted yet.
The sequential durable engine stays the default and unchanged. Reconsider
parallel only after repeated verified baseline runs reveal a bottleneck and a
supported public offset contract can be integrated with durable checkpoints,
bounded in-flight bytes, exact range coverage, and interruption tests.

## Review outcome

Task 4 stops with the sequential engine retained. For a future true A/B,
repeat the same authorized fixture in a separate no-Cryptg environment on the
same PC, destination and comparable network conditions. Do not infer a Cryptg
speedup from the current single-configuration series. Telegram Desktop and
parallel-transfer comparisons were not performed; no speed claim is made for
those configurations.
