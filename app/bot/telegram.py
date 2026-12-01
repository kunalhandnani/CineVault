"""Private owner-only Telegram intake for durable downloads."""

from __future__ import annotations

from pathlib import Path

from telethon import TelegramClient, events
from telethon.errors import FileReferenceExpiredError, FloodWaitError, RPCError

from app.config import Settings
from app.domain.intake import Intake
from app.infrastructure.database.downloads import DownloadStore
from app.infrastructure.database.session import initialize_database
from app.services.durable_downloads import DurableDownloadService, describe_job
from app.services.intake_transfer import RateLimited, SourceUnavailable

HELP = ("Send a supported video file (mkv, mp4, mov, avi, webm, m4v). "
        "Commands: /start, /help, /status <job id>, /queue, "
        "/pause <job id>, /resume <job id>, /cancel <job id>. "
        "Reply /redownload to a source message for a new job.")


def authorized(event: object, owner_id: int) -> bool:
    return (getattr(event, "is_private", False) is True
            and getattr(event, "sender_id", None) == owner_id
            and getattr(event, "chat_id", None) == owner_id)


class TelethonMediaSource:
    def __init__(self, client: TelegramClient) -> None:
        self.client = client

    async def fetch(self, chat_id: int, message_id: int) -> object:
        try:
            message = await self.client.get_messages(chat_id, ids=message_id)
        except RPCError as error:
            if error.code in {400, 403, 404}:
                raise SourceUnavailable from None
            raise
        if message is None:
            raise SourceUnavailable
        return message

    async def download_media(self, message: object, *, file: object,
                             progress_callback: object) -> object:
        try:
            return await self.client.download_media(
                message, file=file, progress_callback=progress_callback
            )
        except FloodWaitError as error:
            raise RateLimited(error.seconds) from None
        except FileReferenceExpiredError:
            raise SourceUnavailable from None
        except RPCError as error:
            if error.code in {400, 403, 404}:
                raise SourceUnavailable from None
            raise


class Bot:
    def __init__(self, client: TelegramClient, owner_id: int,
                 service: DurableDownloadService) -> None:
        self.client = client
        self.owner_id = owner_id
        self.service = service
        client.add_event_handler(self.handle, events.NewMessage(incoming=True))

    async def handle(self, event: object) -> None:
        if not authorized(event, self.owner_id):
            return
        message = event.message
        command = (getattr(message, "raw_text", "") or "").split(maxsplit=1)
        name = command[0].split("@", 1)[0].lower() if command else ""
        if name in {"/start", "/help"}:
            await event.respond(HELP)
            return
        if name == "/queue":
            await event.respond("\n".join(describe_job(job) for job in self.service.recent())
                                or "Queue is empty")
            return
        if name == "/status":
            job = self.service.get(command[1].strip()) if len(command) > 1 else None
            await event.respond(describe_job(job) if job else "Unknown job ID")
            return
        if name in {"/pause", "/resume", "/cancel"}:
            try:
                if len(command) != 2:
                    raise ValueError("Provide a job ID")
                job = self.service.control(command[1].strip(), name[1:])
                await event.respond(describe_job(job))
            except KeyError:
                await event.respond("Unknown job ID")
            except ValueError as error:
                await event.respond(str(error))
            return
        redownload = name == "/redownload"
        if redownload:
            message = await event.get_reply_message()
            if message is None:
                await event.respond("Reply to the original source message")
                return
        if name.startswith("/"):
            if not redownload:
                await event.respond(HELP)
                return
        try:
            intake = Intake.from_message(
                owner_id=self.owner_id, chat_id=event.chat_id, message=message
            )
            job, created = self.service.submit(intake, redownload=redownload)
        except ValueError as error:
            await event.respond(str(error))
            return
        status = "Accepted" if created else "Already accepted"
        try:
            await event.respond(f"{status} {job.id}; use /status {job.id}")
        except Exception:
            pass  # Notification is best effort.

    async def stop(self) -> None:
        await self.service.stop()
        self.client.remove_event_handler(self.handle)


async def run_bot(settings: Settings) -> None:
    database = initialize_database(settings.database_url)
    store = DownloadStore(database.session_factory)
    try:
        store.require_schema()
    except BaseException:
        database.dispose()
        raise
    session = Path("data") / "telegram_bot"
    session.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(str(session), settings.telegram_api_id, settings.telegram_api_hash)
    service = DurableDownloadService(
        TelethonMediaSource(client), store,
        settings.staging_root, settings.media_root,
        max_active=settings.max_active_downloads, min_free_bytes=settings.min_free_bytes,
        max_attempts=settings.max_retry_attempts)
    bot = Bot(client, settings.telegram_owner_id, service)
    try:
        await client.start(bot_token=settings.telegram_bot_token)
        await service.start()
        await client.run_until_disconnected()
    finally:
        await bot.stop()
        await client.disconnect()
        database.dispose()
