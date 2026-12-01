"""Short SQLite transactions for the durable queue."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.domain.downloads import State, validate_transition
from app.domain.intake import Intake
from app.infrastructure.database.models import (
    ApplicationMetadata,
    DownloadEvent,
    DownloadJob,
    PublicationJournal,
)
from app.infrastructure.storage.staging import display_filename


def utcnow() -> datetime:
    # SQLite stores naive UTC values; keep comparisons consistent on reload.
    return datetime.now(UTC).replace(tzinfo=None)


class DownloadStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def require_schema(self) -> None:
        engine = self.sessions.kw["bind"]
        tables = set(inspect(engine).get_table_names())
        required = {"download_jobs", "download_events", "publication_journal"}
        if not required <= tables:
            raise RuntimeError(
                "Download database migration is missing. Check 'alembic current' "
                "and 'alembic upgrade head' before starting the bot."
            )

    def _event(self, session: Session, job: DownloadJob, old: str | None,
               code: str | None = None) -> None:
        session.add(DownloadEvent(job_id=job.id, at=utcnow(), old_state=old,
                                  new_state=job.state, code=code))

    def intake(self, source: Intake, *, redownload: bool = False) -> tuple[DownloadJob, bool]:
        with self.sessions.begin() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            prior = session.scalars(select(DownloadJob).where(
                DownloadJob.chat_id == source.chat_id,
                DownloadJob.message_id == source.message_id,
            ).order_by(DownloadJob.source_generation.desc())).first()
            if prior is not None and not redownload:
                return prior, False
            generation = prior.source_generation + 1 if prior and redownload else 0
            job = DownloadJob(
                id=uuid4().hex, owner_id=source.owner_id, chat_id=source.chat_id,
                message_id=source.message_id, media_id=source.media_id,
                source_generation=generation, filename=display_filename(source.original_filename),
                expected_bytes=source.expected_bytes, mime_hint=source.mime_hint,
                received_at=source.received_at.replace(tzinfo=None), state=State.QUEUED,
                bytes_done=0, attempt=0, updated_at=utcnow(),
            )
            session.add(job)
            session.flush()  # The event's foreign key requires the job row first.
            self._event(session, job, None)
            return job, True

    def get(self, job_id: str) -> DownloadJob | None:
        with self.sessions() as session:
            return session.get(DownloadJob, job_id)

    def recent(self, limit: int = 10) -> list[DownloadJob]:
        with self.sessions() as session:
            return list(session.scalars(select(DownloadJob).order_by(
                DownloadJob.updated_at.desc()).limit(limit)))

    def transition(self, job_id: str, new: State, *, code: str | None = None,
                   expected_worker: str | None = None, **values: object) -> DownloadJob:
        with self.sessions.begin() as session:
            job = session.get(DownloadJob, job_id)
            if job is None:
                raise KeyError(job_id)
            if expected_worker is not None and job.worker_id != expected_worker:
                raise ValueError("Worker does not own this job")
            old = job.state
            validate_transition(State(old), new)
            job.state = new
            job.updated_at = utcnow()
            job.error_code = code
            for key, value in values.items():
                if key not in {"bytes_done", "speed_bps", "eta_seconds", "attempt",
                               "next_eligible_at", "sha256", "control", "worker_id"}:
                    raise ValueError("Unsupported download update")
                setattr(job, key, value)
            self._event(session, job, old, code)
            return job

    def progress(self, job_id: str, worker_id: str, done: int,
                 speed: float | None, eta: float | None) -> None:
        with self.sessions.begin() as session:
            session.execute(update(DownloadJob).where(
                DownloadJob.id == job_id, DownloadJob.worker_id == worker_id,
                DownloadJob.state == State.DOWNLOADING,
            ).values(bytes_done=done, speed_bps=speed, eta_seconds=eta, updated_at=utcnow()))

    def request(self, job_id: str, action: str) -> DownloadJob:
        if action not in {"pause", "cancel", "resume"}:
            raise ValueError("Unknown control action")
        with self.sessions.begin() as session:
            job = session.get(DownloadJob, job_id)
            if job is None:
                raise KeyError(job_id)
            state = State(job.state)
            if action == "resume":
                validate_transition(state, State.QUEUED)
                job.state, job.control = State.QUEUED, None
                self._event(session, job, state)
            elif state in {State.QUEUED, State.RETRY_WAIT, State.PAUSED}:
                target = State.PAUSED if action == "pause" else State.CANCELLED
                validate_transition(state, target)
                job.state, job.control = target, None
                self._event(session, job, state)
            elif state in {State.DOWNLOADING, State.VERIFYING}:
                job.control = action
            else:
                raise ValueError("Job cannot be controlled in this state")
            job.updated_at = utcnow()
            return job

    def control(self, job_id: str) -> str | None:
        job = self.get(job_id)
        return job.control if job else None

    def claim(self, worker_id: str) -> DownloadJob | None:
        now = utcnow()
        with self.sessions.begin() as session:
            candidates = session.scalars(select(DownloadJob).where(
                (DownloadJob.state == State.QUEUED) |
                ((DownloadJob.state == State.RETRY_WAIT) &
                 (DownloadJob.next_eligible_at <= now))
            ).order_by(DownloadJob.updated_at).limit(10)).all()
            for candidate in candidates:
                result = session.execute(update(DownloadJob).where(
                    DownloadJob.id == candidate.id,
                    DownloadJob.state == candidate.state,
                    DownloadJob.worker_id.is_(None),
                ).values(state=State.DOWNLOADING, worker_id=worker_id,
                         attempt=candidate.attempt + 1, next_eligible_at=None,
                         updated_at=now, error_code=None))
                if result.rowcount == 1:
                    session.add(DownloadEvent(job_id=candidate.id, at=now,
                                              old_state=candidate.state,
                                              new_state=State.DOWNLOADING))
                    session.flush()
                    return candidate
        return None

    def begin_publication(self, job_id: str, target_name: str, digest: str,
                          expected_bytes: int, worker_id: str) -> None:
        with self.sessions.begin() as session:
            job = session.get(DownloadJob, job_id)
            if job is None or job.worker_id != worker_id:
                raise ValueError("Worker does not own this job")
            validate_transition(State(job.state), State.PUBLISHING)
            if session.get(PublicationJournal, job_id) is not None:
                raise ValueError("Publication already journaled")
            session.add(PublicationJournal(job_id=job_id, target_name=target_name,
                                           sha256=digest, expected_bytes=expected_bytes,
                                           created_at=utcnow()))
            old = job.state
            job.state, job.sha256, job.updated_at = State.PUBLISHING, digest, utcnow()
            self._event(session, job, old)

    def pending_publications(self) -> list[PublicationJournal]:
        with self.sessions() as session:
            return list(session.scalars(select(PublicationJournal).where(
                PublicationJournal.completed_at.is_(None))))

    def complete_publication(self, job_id: str) -> None:
        with self.sessions.begin() as session:
            journal = session.get(PublicationJournal, job_id)
            job = session.get(DownloadJob, job_id)
            if journal is None or job is None:
                raise KeyError(job_id)
            validate_transition(State(job.state), State.COMPLETED)
            journal.completed_at = utcnow()
            job.state, job.worker_id, job.control = State.COMPLETED, None, None
            job.updated_at = utcnow()
            self._event(session, job, State.PUBLISHING)

    def acquire_owner(self, owner: str, *, stale_after: int = 30) -> None:
        with self.sessions.begin() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = session.get(ApplicationMetadata, "download_worker_owner")
            if row is not None:
                name, _, timestamp = row.value.partition("|")
                if name != owner and timestamp and datetime.fromisoformat(timestamp) > (
                    utcnow() - timedelta(seconds=stale_after)
                ):
                    raise RuntimeError("Another download worker is active")
                row.value = f"{owner}|{utcnow().isoformat()}"
            else:
                session.add(ApplicationMetadata(
                    key="download_worker_owner", value=f"{owner}|{utcnow().isoformat()}"))

    def heartbeat(self, owner: str) -> None:
        with self.sessions.begin() as session:
            row = session.get(ApplicationMetadata, "download_worker_owner")
            if row is None or not row.value.startswith(f"{owner}|"):
                raise RuntimeError("Download worker ownership lost")
            row.value = f"{owner}|{utcnow().isoformat()}"

    def release_owner(self, owner: str) -> None:
        with self.sessions.begin() as session:
            row = session.get(ApplicationMetadata, "download_worker_owner")
            if row and row.value.startswith(f"{owner}|"):
                session.delete(row)

    def recover_interrupted(self) -> None:
        with self.sessions.begin() as session:
            for job in session.scalars(select(DownloadJob).where(
                DownloadJob.state.in_([State.DOWNLOADING, State.VERIFYING]))):
                old = job.state
                job.state = State.CANCELLED if job.control == "cancel" else (
                    State.PAUSED if job.control == "pause" else State.QUEUED)
                job.worker_id = None
                job.control = None
                job.speed_bps = job.eta_seconds = None
                job.updated_at = utcnow()
                self._event(session, job, old, "interrupted")

    def reconcile_bytes(self, job_id: str, length: int) -> None:
        with self.sessions.begin() as session:
            job = session.get(DownloadJob, job_id)
            if job is not None and State(job.state) in {
                State.QUEUED, State.PAUSED, State.RETRY_WAIT,
            }:
                job.bytes_done = length
                job.speed_bps = job.eta_seconds = None
