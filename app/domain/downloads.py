"""Durable download states and permitted transitions."""

from enum import StrEnum


class State(StrEnum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    RETRY_WAIT = "retry_wait"
    VERIFYING = "verifying"
    PUBLISHING = "publishing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ALLOWED = {
    State.QUEUED: {State.DOWNLOADING, State.PAUSED, State.CANCELLED},
    State.DOWNLOADING: {State.PAUSED, State.RETRY_WAIT, State.VERIFYING,
                        State.FAILED, State.CANCELLED},
    State.PAUSED: {State.QUEUED, State.CANCELLED},
    State.RETRY_WAIT: {State.DOWNLOADING, State.PAUSED, State.CANCELLED, State.FAILED},
    State.VERIFYING: {State.PUBLISHING, State.RETRY_WAIT, State.FAILED,
                      State.PAUSED, State.CANCELLED},
    State.PUBLISHING: {State.COMPLETED, State.FAILED},
    State.COMPLETED: set(),
    State.FAILED: set(),
    State.CANCELLED: set(),
}


def validate_transition(old: State, new: State) -> None:
    if new not in ALLOWED[old]:
        raise ValueError(f"Invalid download transition: {old} -> {new}")
