# CineVault

CineVault is a Windows-first, local, single-user media downloader. This code checkpoint adds durable download jobs, verification and safe publication. Movie inventory, API routes and UI are future tasks.

## Requirements

- Python 3.12 or later
- A local disk for SQLite. WAL mode is enabled for better local read/write concurrency; network shares are unsupported.

## Setup (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
alembic upgrade head
python -m app.main
```

Telegram and TMDB are disabled by default. Keep credentials in the ignored local `.env` or process environment. Never paste them into source files, commits, or chats.

## Telegram downloads

Create a private bot using Telegram's BotFather. Obtain your own numeric Telegram user ID from a trusted account-information tool. In `.env`, set `TELEGRAM_ENABLED=true`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_OWNER_ID`. The API ID/hash and bot token are different credentials. The bot creates an ignored session file under `data/`; keep that file private.

Run `python -m app.main` from the repository root after applying migrations. The process stays running until Ctrl+C. In a private chat with your bot, send a supported video or document. `/start` and `/help` explain the commands; `/queue` and `/status <job-id>` show durable state. The bot ignores other senders and group chats. Use a file you are authorized to access and retain.

Each accepted message receives a random job ID and downloads to `STAGING_ROOT/<job-id>/<safe-name>.part`. Jobs survive restarts. Transfers are bounded by `MAX_ACTIVE_DOWNLOADS`; transient failures use bounded retry and Telegram flood waits are respected. `/pause`, `/resume` and `/cancel` accept a job ID. A repeated ordinary message returns its existing job; reply `/redownload` to the original message to create a new generation.

For an opt-in live check, start with a small self-created file. Confirm the bot reports `completed` and compare the published file with your original using `Get-FileHash`. Stop the bot with Ctrl+C. Do not place private media or sessions in Git.

### Live verification (owner-run)

1. From the project directory with your private `.env` configured, run
   `alembic current`, then `alembic upgrade head`. If migration reports an
   existing-table or revision error, stop and report it; do not delete or stamp
   the database.
2. Run `python -m app.main`. Send one small authorized `.mkv` or `.mp4` from
   your private Telegram account to the bot. Record the accepted job ID and
   poll `/status <job-id>` until `completed` or a terminal failure.
3. Compare `Get-FileHash -Algorithm SHA256` for your original file and the
   published `MEDIA_ROOT/<job-id>_<safe-name>` file. Record both file lengths
   and whether the hashes match. Do not paste the file, credentials, private
   message text or local paths into the test report.
4. For a file large enough to control during transfer, send it, use
   `/pause <job-id>` and wait for `paused`, stop and restart the bot, then
   `/resume <job-id>`. Confirm `completed` and compare hashes. A partial
   transfer starts over from byte zero after resume. If Telegram issues a
   flood wait, stop and honor its delay.

Report the migration result, states, byte counts, hash match and any safe error
code. A `.txt` file is not accepted by this Task 3 intake contract.

If an older local database has only `application_metadata` and an empty
`alembic_version`, stop the bot and run
`.\.venv\Scripts\python.exe scripts\repair_baseline_revision.py` from this
project directory. The guarded command verifies that exact layout, saves a
unique SQLite backup under ignored `data/`, and records the baseline revision.
Then run `alembic upgrade head`. Do not run the repair on a different schema.

## Verification

```powershell
ruff check .
pytest
alembic upgrade head
python -m app.main
```

With Telegram disabled, the entry point validates configuration, checks local prerequisites, and exits. With Telegram enabled, it starts the bot and holds the process open until shutdown.

## Dependencies

- Pydantic Settings validates environment-driven configuration.
- SQLAlchemy 2.x provides explicit SQLite connection/session lifecycle management.
- Alembic versions schema changes, including durable jobs, events and the publication journal.
- Telethon 1.45.0 provides documented bot event handling and streamed media download.
- pytest, pytest-asyncio, and Ruff are development-only verification tools.
# Durable download manager (Task 3 code checkpoint)

Apply the new migration with `alembic upgrade head` before enabling the bot. The
worker stores intake before transfer, polls SQLite for eligible jobs and recovers
interrupted work on startup. Only one worker owner may run against the database.
The bot supports `/queue`, `/status <id>`, `/pause <id>`, `/resume <id>` and
`/cancel <id>`. Reply `/redownload` to the original source message for an explicit
new generation; repeated ordinary intake returns the existing job.

The sequential Telethon transfer restarts from byte zero after interruption.
Its current `download_media` adapter does not provide a verified offset resume
contract. Owned partial files are retained until that job is retried; unknown
orphan files are never removed automatically. The completed file is checked
against its expected size and hashed with SHA-256 before publication. This local
hash confirms the bytes stored locally; it does not establish authenticity of
Telegram's upstream content without a trusted upstream hash. Staging and media
roots must be on the same volume. Publication creates the destination without
overwriting an existing file, and startup reconciles the journal against size
and hash evidence. Disk exhaustion leaves a failed job for manual review.

## Task 4 performance benchmark (owner-run live test)

The benchmark is separate from the durable queue and writes its JSONL records
only under ignored `data/benchmarks/` by default. First run its network-free
smoke test from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_transfer.py --mode synthetic --runs 3
```

For a live run, use a self-created or otherwise authorized `.mkv`/`.mp4` that
you still have locally. Send that exact file to the private bot. The message ID
is the Telegram **source message ID**, not CineVault's 32-character job ID.
You can use the 32-character job ID from the bot instead; the script resolves
its source message locally from the existing database. Stop the CineVault bot with Ctrl+C
before benchmarking so only one process uses its session. Keep your `.env`
local. Then run, substituting your own message ID and original file path:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_transfer.py --mode telegram --job-id YOUR_32_CHARACTER_JOB_ID --fixture 'C:\path\to\your\original.mp4' --fixture-id authorized-video-v1 --runs 3
```

The script reads the original once for SHA-256, validates Telegram's file size,
downloads it three times to temporary files on `STAGING_ROOT`, verifies each
hash, records safe metrics, and deletes only its own temporary run directory.
It never publishes media or changes job state. Keep sufficient staging space
for three copies during the run. The script reports which crypto backend was
actually active (`telethon-cryptg` or `telethon-python-crypto`); do not relabel
one as the other. Cryptg is currently optional and installed locally, so the
first live run will normally be `telethon-cryptg`. A clean no-Cryptg Python
environment is needed for a fair A/B; do not uninstall packages from the
running bot environment solely to force a result. Stop on a flood wait and
honor its delay. Share only the final summary and safe error codes.

For comparison, use the same fixture, PC, network, destination drive and no
unrelated concurrent downloads. Note time of day and cache effects; repeat
three times when practical. Compare median and range, not the fastest run.
See [Task 4 benchmark report](docs/benchmark-report-task4.md) for actual results
and limitations. No speed improvement or parallel downloader is claimed.
