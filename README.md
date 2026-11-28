# CineVault

CineVault is a Windows-first, local, single-user media downloader and movie inventory. This checkpoint contains only its project foundation: validated configuration, safe logging, SQLite infrastructure, migrations, and test/lint setup. Telegram transfers, jobs, scanning, API routes, and UI are deliberately deferred.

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

Telegram and TMDB are disabled by default. When enabled, startup requires their credentials; values are never printed. Use `.env` locally only, or environment variables for the process.

## Verification

```powershell
ruff check .
pytest
alembic upgrade head
python -m app.main
```

The entry point validates configuration, creates configured local runtime directories, checks the database connection, and shuts down cleanly. It does not start a server or worker yet.

## Dependencies

- Pydantic Settings validates environment-driven configuration.
- SQLAlchemy 2.x provides explicit SQLite connection/session lifecycle management.
- Alembic versions schema changes; the baseline metadata table verifies the migration path.
- pytest, pytest-asyncio, and Ruff are development-only verification tools.
