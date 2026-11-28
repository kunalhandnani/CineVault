"""Minimal process lifecycle for the CineVault foundation."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from app.config import Settings, get_settings
from app.infrastructure.database.session import Database, initialize_database
from app.logging import configure_logging

logger = logging.getLogger(__name__)


@contextmanager
def application_lifespan(settings: Settings) -> Iterator[Database]:
    """Initialize local prerequisites and dispose database connections on exit."""
    settings.media_root.mkdir(parents=True, exist_ok=True)
    settings.staging_root.mkdir(parents=True, exist_ok=True)
    database = initialize_database(settings.database_url)
    logger.info(
        "application_started",
        extra={"context": {"event": "startup", "stage": "foundation"}},
    )
    try:
        yield database
    finally:
        database.dispose()
        logger.info(
            "application_stopped",
            extra={"context": {"event": "shutdown", "stage": "foundation"}},
        )


def main() -> None:
    """Run a smoke-check lifecycle; later milestones add server and worker ownership."""
    settings = get_settings()
    configure_logging()
    with application_lifespan(settings):
        logger.info(
            "configuration_validated",
            extra={"context": {"event": "configuration_validated"}},
        )


if __name__ == "__main__":
    main()
