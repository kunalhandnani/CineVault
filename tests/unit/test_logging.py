from __future__ import annotations

import json
import logging

from app.logging import SafeJsonFormatter


def test_safe_formatter_omits_unknown_and_credential_context() -> None:
    record = logging.LogRecord(
        name="cinevault.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="event_recorded",
        args=(),
        exc_info=None,
    )
    record.context = {"event": "startup", "token": "must-not-appear", "path": "C:/private"}

    rendered = json.loads(SafeJsonFormatter().format(record))

    assert rendered["context"] == {"event": "startup"}
    assert "must-not-appear" not in json.dumps(rendered)
