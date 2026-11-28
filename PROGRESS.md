# CineVault Progress

- Approved week: 1
- Current task: W1.1 — repository foundation
- Last verified commit: not yet created

## Completed

- [x] W1.1 repository/config/ignore rules/pytest/Ruff foundation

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

- This checkpoint intentionally does not include a Telegram bot, downloader, durable jobs, scanner, API, or UI.
- Confirm `alembic current` followed by `alembic upgrade head` from the same user PowerShell session. If the table-exists error repeats, inspect the `alembic_version` row before choosing a repair; do not delete the database blindly.

## Next session

- Exact task ID and acceptance criteria: re-run `ruff check .`, `pytest`, `alembic current`, `alembic upgrade head`, and `python -m app.main` from the user's PowerShell session after this checkpoint. Resolve any migration-history mismatch safely, then review W1.1 before moving to W1.2.
- Relevant files: `README.md`, `pyproject.toml`, `app/config.py`, `app/infrastructure/database/session.py`, `migrations/`, `tests/`.
