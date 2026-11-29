# CineVault Progress

- Approved week: 1
- Current task: W1.5 — diagnose baseline Telegram transfer speed and live failure (user requested 2026-11-29)
- Last verified commit: not yet created

## Completed

- [x] W1.1 repository/config/ignore rules/pytest/Ruff foundation
- [x] Task 2 code checkpoint: Week 1 private bot intake and baseline staging transfer

## W1.5 diagnostic checkpoint (2026-11-29)

- User's live status reported `failed (source_error)` at 9,437,184 / 198,190,375 bytes (4.8%) with a last displayed rate of 0.18 MiB/s. An earlier rate was 0.22 MiB/s, which is about 1.85 Mbps, not 0.22 Mbps. The stop cause is not identifiable from the old generic error code.
- Confirmed Telethon 1.45.0 uses sequential `download_media` chunks of 256 KiB at the reported file size. Its documented `iter_download` supports offset and request size for a future controlled parallel experiment, but no parallel implementation was added. It should be considered only after the sequential bottleneck and failure are resolved, with bounded workers, exact range coverage and final integrity comparison.
- Confirmed the original environment lacked `cryptg` and usable SSL AES, so Telethon used Python AES. A synthetic 256 KiB decrypt averaged 729.7 ms per chunk (0.343 MiB/s), versus 1.136 seconds per chunk implied by 0.22 MiB/s transfer progress. This strongly suggests encryption was a major throughput cost; actual network request latency was not measured and is still unknown.
- Installed `cryptg` 0.6.1 in the project virtual environment only for an A/B test. A fresh process confirmed it active and measured 0.52 ms per synthetic 256 KiB decrypt (479.17 MiB/s). `pyproject.toml` was not changed for this optional package pending a live comparison. An already running bot must restart to load it.
- Added `scripts/benchmark_transfer.py`, which runs the existing sequential staging service with 16 MiB of synthetic chunks, checks SHA-256 and removes its temporary output. Result: 76.53 MiB/s locally, 16,777,216 bytes verified. This excludes Telegram network and encryption, but makes local staging overhead an unlikely explanation for 0.22 MiB/s.
- Added exception-class-only warning logging for generic source failures (no exception text, credential, message, or path), and removed stale speed/ETA from terminal status. The next live retry can identify the failure class without changing the transfer architecture.
- Isolated config tests from the user's local `.env` using `_env_file=None`; no credential value was read or printed by the diagnostic workflow. The first full run after `.env` was enabled failed three config assumptions; after isolation, Ruff passed and 24 tests passed. No real media, session file or private message was opened by the agent.

### Exact next diagnostic step

- Restart the bot to activate `cryptg`, then resend the same authorized test file once. Record the live rate, terminal state, and any `transfer_source_failed` exception class. If it stages, compare exact size and SHA-256 with the original. Diagnose the source failure and network latency before deciding whether to pin `cryptg` or prototype parallel chunking. Respect any FloodWait; do not retry rapidly.

## Task 2 checkpoint (2026-11-29)

- User confirmed W1.1 verification and approved Task 2. The supplied project plan was read from `C:\Users\sureshc\Downloads\CineVault-project-plan.md`; no repository-root `PROJECT_PLAN.md` exists.
- Added `app/domain/intake.py` for transient source metadata, size and extension validation; `app/infrastructure/storage/staging.py` for generated job directories, Windows-safe display names and link/junction checks; `app/services/intake_transfer.py` for bounded asynchronous transfers, measured progress and size checking; and `app/bot/telegram.py` for owner-only private events and transient commands.
- Updated `app/main.py` to run the bot only when enabled, `pyproject.toml` to pin Telethon 1.45.0, and `README.md` for local setup and opt-in live testing. Added `tests/unit/test_telegram_slice.py` with fake messages and a chunk-streaming source.
- Documented Telethon 1.45.0 `start(bot_token=...)` and `download_media(message, file=stream, progress_callback=...)` against official documentation and checked installed method signatures. No private Telethon internals or live credentials were used.
- Successful transfers remain in staging only. Failed or cancelled `.part` files may remain; no automatic retry, durable queue, restart recovery, hash verification, publication, or library registration is claimed. A flood wait fails this transient attempt without retrying.
- The previously observed untracked `CineVault/` directory was not accessed or modified.

### Task 2 verification

- Commands: `.\.venv\Scripts\python.exe -m pip install -e '.[dev]'`; `.\.venv\Scripts\ruff.exe check .`; `.\.venv\Scripts\pytest.exe -q -p no:cacheprovider --basetemp D:\CineVault\data\pytest-task2b`; `.\.venv\Scripts\python.exe -m app.main`; `git -c safe.directory=D:/CineVault check-ignore -v .env data/telegram_bot.session data/staging/test/clip.mkv`.
- Results: Telethon 1.45.0 installed in the project virtual environment; Ruff passed; 22 tests passed; disabled-bot startup/shutdown passed; `.env`, session file and staging media are ignored by Git. The first test run had one progress-window assertion failure, fixed before the passing run.
- Live Telegram test: not run. No replacement token, API hash, session, or private media was accessed. User can perform the opt-in test with local `.env` after review.
- Old Alembic history mismatch noted below was not changed or re-tested during this task; the user reported W1.1 verification complete.

### Task 2 handoff (superseded by W1.5 above)

- The user proceeded with a live test and requested W1.5 diagnosis; see the current diagnostic checkpoint above. Do not start Week 2 durable jobs yet.

## Changes and decisions

- Created the Git repository and added: `.gitignore`, `.env.example`, `pyproject.toml`, `README.md`, `AGENTS.md`, `app/`, `migrations/`, `tests/`, `scripts/.gitkeep`, and `data/.gitkeep`.
- Added a Python 3.12+ package layout with validated configuration, safe structured logging, and a minimal lifecycle entry point.
- Telegram and TMDB are disabled by default and require credentials only when explicitly enabled.
- Empty optional placeholders from `.env.example` normalize to `None`, so copying it to `.env` remains a valid disabled-integration configuration.
- Added SQLAlchemy 2.x SQLite infrastructure with per-connection foreign keys, a 5-second busy timeout, and WAL for local disks. Network-mounted SQLite databases are unsupported.
- Added Alembic and one baseline `application_metadata` table solely to verify the migration workflow. Product/domain tables remain deferred to their owning features.
- Added pytest/pytest-asyncio/Ruff configuration and configuration, safe-logging, database, and migration tests.
- Fixed Ruff's two Python 3.12 modernization findings and added Alembic's `path_separator = os` setting to remove its configuration deprecation warning.

## Verification

- Commands run: `python --version`; `python -m pip --version`; `where.exe python`; `py -0p`; `python -m compileall -q app migrations`; `rg -n "^.{101}" app tests migrations pyproject.toml`; `git init`; `git -c safe.directory=D:/CineVault check-ignore -v .env data/cinevault.db media/Movies/example.mkv`.
- Results: the available interpreter is Python 3.11.7 (`C:\\msys64\\ucrt64\\bin\\python.exe`), which has no pip. No Python 3.12+ launcher/interpreter is installed or on PATH.
- Static style check: no lines longer than Ruff's configured 100-character limit were found after formatting fixes.
- Bytecode compilation could not run because the installed Python 3.11 distribution fails to import its standard-library `enum` module; this is an environment issue, not a successful syntax verification.
- Git repository initialization succeeded. Subsequent Git inspection requires a per-command safe-directory override because Codex's sandbox account differs from the folder owner; no global Git configuration was changed.
- Ignore verification confirmed that `.env`, SQLite database files, and default media paths are excluded.
- User-run verification (2026-11-28): Python 3.12.10 and pytest 8.4.2 collected 8 tests; result was `8 passed, 1 warning`. The warning was Alembic's `path_separator` deprecation and is addressed by this checkpoint.
- User-run verification (2026-11-28): `alembic upgrade head` reported the baseline migration as applied; `python -m app.main` emitted startup output.
- Agent-run verification after the Ruff/Alembic configuration fix: `ruff check .` returned `All checks passed!`; `python -m app.main` completed startup, configuration validation, and shutdown cleanly.
- Agent-run pytest is not representative: the Codex sandbox account is denied access to the user's `C:\\Users\\sureshc\\AppData\\Local\\Temp\\pytest-of-sureshc` directory, causing two `tmp_path` fixture setup errors. The same suite passed from the user's PowerShell session.
- `alembic current` reports `20261128_0001 (head)`. A subsequent agent-run `alembic upgrade head` attempted to recreate `application_metadata`, so do not stamp, delete, or recreate the local database until this environment-specific history mismatch is checked from the user's PowerShell session.

## Blockers / known limitations

- Task 2 includes a Telegram bot and a baseline downloader. Durable jobs, scanner, API, and UI remain out of scope.
- Confirm `alembic current` followed by `alembic upgrade head` from the same user PowerShell session. If the table-exists error repeats, inspect the `alembic_version` row before choosing a repair; do not delete the database blindly.

## Next session

- Exact task ID and acceptance criteria: continue W1.5 by measuring the restarted live sequential run with `cryptg`; capture the safe exception class if it fails, then verify staged length/hash if it succeeds. Do not implement parallel transfer until the bottleneck and failure are understood.
- Relevant files: `app/services/intake_transfer.py`, `app/bot/telegram.py`, `scripts/benchmark_transfer.py`, `tests/unit/test_telegram_slice.py`.
