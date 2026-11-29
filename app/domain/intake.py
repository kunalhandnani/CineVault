"""Validated, transient metadata for one authorized Telegram media message."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import PureWindowsPath

SUPPORTED_EXTENSIONS = {".mkv", ".mp4", ".mov", ".avi", ".webm", ".m4v"}
MAX_MEDIA_BYTES = 20 * 1024**3


@dataclass(frozen=True)
class Intake:
    owner_id: int
    chat_id: int
    message_id: int
    media_id: int
    original_filename: str
    expected_bytes: int
    mime_hint: str | None
    received_at: datetime

    @classmethod
    def from_message(cls, *, owner_id: int, chat_id: int, message: object) -> Intake:
        document = getattr(message, "document", None)
        if document is None:
            raise ValueError("Send a video or supported document file")
        size = getattr(document, "size", None)
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_MEDIA_BYTES:
            raise ValueError("Media size is missing or outside the supported limit")
        filename = getattr(getattr(message, "file", None), "name", None)
        if not isinstance(filename, str) or not filename.strip() or len(filename) > 1024:
            raise ValueError("Media must have a valid filename")
        if PureWindowsPath(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError("Unsupported media filename extension")
        message_id = getattr(message, "id", None)
        media_id = getattr(document, "id", None)
        received_at = getattr(message, "date", None)
        if not all(isinstance(value, int) and value > 0 for value in (message_id, media_id)):
            raise ValueError("Media identity is missing")
        if not isinstance(received_at, datetime):
            raise ValueError("Media timestamp is missing")
        mime = getattr(document, "mime_type", None)
        return cls(
            owner_id=owner_id,
            chat_id=chat_id,
            message_id=message_id,
            media_id=media_id,
            original_filename=filename,
            expected_bytes=size,
            mime_hint=mime if isinstance(mime, str) and len(mime) <= 255 else None,
            received_at=received_at,
        )
