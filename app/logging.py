"""Structured logging that admits only a small, safe context vocabulary."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

_ALLOWED_CONTEXT_KEYS = {"attempt", "duration_ms", "error_code", "event", "job_id", "stage"}
_SENSITIVE_KEY_PARTS = {"token", "secret", "password", "hash", "authorization", "credential"}


class SafeJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        context = getattr(record, "context", {})
        safe_context = {
            key: value
            for key, value in context.items()
            if key in _ALLOWED_CONTEXT_KEYS
            and not any(part in key.lower() for part in _SENSITIVE_KEY_PARTS)
        }
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if safe_context:
            payload["context"] = safe_context
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(SafeJsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
