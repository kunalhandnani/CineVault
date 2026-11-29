# CineVault

CineVault is a Windows-first, local, single-user media downloader and movie inventory. This checkpoint adds a private Telegram bot and a baseline transfer to staging. Durable jobs, verified publication, scanning, API routes, and UI are deferred.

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

## Telegram proof of concept

Create a private bot using Telegram's BotFather. Obtain your own numeric Telegram user ID from a trusted account-information tool. In `.env`, set `TELEGRAM_ENABLED=true`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_OWNER_ID`. The API ID/hash and bot token are different credentials. The bot creates an ignored session file under `data/`; keep that file private.

Run `python -m app.main` from the repository root. The process stays running until Ctrl+C. In a private chat with your bot, send a small video or document named with one of `.mkv`, `.mp4`, `.mov`, `.avi`, `.webm`, `.m4v`. `/start` and `/help` explain the workflow; `/queue` and `/status <job-id>` show transient transfer state. The bot ignores other senders and group chats. Use a file you are authorized to access and retain; inaccessible messages are not bypassed.

Each accepted message receives a random job ID and downloads to `STAGING_ROOT/<job-id>/<safe-name>.part`. Once the file is closed and its byte count matches Telegram's declared size, it is renamed within that same staging directory. This is **staged only**: no hash, content verification, media probing, publication, or library registration occurs. Interrupted or failed transfers may leave `.part` files for manual inspection; no restart recovery exists yet. The queue is memory-only and disappears when the process exits. Transfers are bounded by `MAX_ACTIVE_DOWNLOADS` and progress edits are sent at most once every three seconds. Telegram may impose limits or flood waits; the proof of concept does not retry automatically.

For an opt-in live check, start with a small self-created file. Confirm the bot reports `staged`, the staged file has the expected length, and its bytes match your original using `Get-FileHash` on each file. Stop the bot with Ctrl+C. Do not place private media or sessions in Git. A larger-file transport benchmark belongs to the next Week 1 task.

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
- Alembic versions schema changes; the baseline metadata table verifies the migration path.
- Telethon 1.45.0 provides documented bot event handling and streamed media download.
- pytest, pytest-asyncio, and Ruff are development-only verification tools.
