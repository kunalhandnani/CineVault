# CineVault Agent Rules

- Read `PROJECT_PLAN.md` when present, `PROGRESS.md`, and relevant code before changing work.
- Work only on the approved task/week in `PROGRESS.md`; stop at its checkpoint.
- Do not access credentials, session files, private Telegram messages, or media unless explicitly supplied and authorized.
- Keep secrets, SQLite files, logs, staging data, cache, and media out of Git. Never log credentials, access references, private message text, or arbitrary paths.
- Treat external filenames, metadata, and API input as untrusted. Prefer explicit path validation and argument lists; never use `shell=True` for media operations.
- Preserve modular-monolith boundaries: presentation calls services; services own use cases; domain rules stay independent of infrastructure adapters.
- Keep database transactions short. Enable SQLite foreign keys; use WAL only for local disks.
- Do not create empty abstractions or implement future-week features early. Add dependencies only for a stated need.
- Run focused verification, report actual results, and update `PROGRESS.md` with files, commands, results, decisions, blockers, and the exact next task.
