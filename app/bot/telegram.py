"""Private owner-only Telegram bot for transient intake and staging."""

from __future__ import annotations

import asyncio
from pathlib import Path

from telethon import TelegramClient, events
from telethon.errors import FileReferenceExpiredError, FloodWaitError

from app.config import Settings
from app.domain.intake import Intake
from app.services.intake_transfer import (
    IntakeTransferService,
    RateLimited,
    SourceUnavailable,
    Transfer,
    describe,
)

HELP = ("Send a supported video file (mkv, mp4, mov, avi, webm, m4v). "
        "Commands: /start, /help, /status [job id], /queue. "
        "Queue and staged files are temporary; jobs do not survive a restart.")


def authorized(event: object, owner_id: int) -> bool:
    return (getattr(event, "is_private", False) is True
            and getattr(event, "sender_id", None) == owner_id
            and getattr(event, "chat_id", None) == owner_id)


class TelethonMediaSource:
    def __init__(self, client: TelegramClient) -> None:
        self.client = client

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


class Bot:
    def __init__(self, client: TelegramClient, owner_id: int,
                 service: IntakeTransferService) -> None:
        self.client = client
        self.owner_id = owner_id
        self.service = service
        self._observers: set[asyncio.Task[None]] = set()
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
            active = list(self.service.jobs.values())[-10:]
            await event.respond("\n".join(describe(job) for job in active) or "Queue is empty")
            return
        if name == "/status":
            job = self.service.jobs.get(command[1].strip()) if len(command) > 1 else None
            await event.respond(describe(job) if job else "Unknown job ID; queue is transient")
            return
        if name.startswith("/"):
            await event.respond(HELP)
            return
        try:
            intake = Intake.from_message(
                owner_id=self.owner_id, chat_id=event.chat_id, message=message
            )
            transfer = self.service.submit(intake, message)
        except ValueError as error:
            await event.respond(str(error))
            return
        receipt = await event.respond(f"Accepted {transfer.job_id}; staging transfer queued")
        observer = asyncio.create_task(self._observe(transfer, receipt))
        self._observers.add(observer)
        observer.add_done_callback(self._observers.discard)

    async def _observe(self, transfer: Transfer, receipt: object) -> None:
        last_text = ""
        while transfer.state in {"queued", "downloading"}:
            await asyncio.sleep(3)
            rendered = describe(transfer)
            if rendered != last_text:
                try:
                    await receipt.edit(rendered)
                except Exception:
                    pass  # Notification failure cannot change transfer state.
                last_text = rendered
        try:
            await receipt.edit(describe(transfer))
        except Exception:
            pass

    async def stop(self) -> None:
        await self.service.stop()
        for observer in self._observers:
            observer.cancel()
        await asyncio.gather(*self._observers, return_exceptions=True)
        self.client.remove_event_handler(self.handle)


async def run_bot(settings: Settings) -> None:
    session = Path("data") / "telegram_bot"
    session.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(str(session), settings.telegram_api_id, settings.telegram_api_hash)
    service = IntakeTransferService(
        TelethonMediaSource(client), settings.staging_root, settings.max_active_downloads
    )
    bot = Bot(client, settings.telegram_owner_id, service)
    try:
        await client.start(bot_token=settings.telegram_bot_token)
        await client.run_until_disconnected()
    finally:
        await bot.stop()
        await client.disconnect()
