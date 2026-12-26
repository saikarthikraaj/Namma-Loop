import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models import ProcessingStatus, VoiceMessage
from app.services.message_pipeline import process_message

logger = logging.getLogger("nammaloop.worker")

_job_queue: asyncio.Queue[tuple[int, float | None, str | None, str | None]] = asyncio.Queue()
_worker_task: asyncio.Task | None = None


async def enqueue_job(
    message_id: int,
    duration_seconds: float | None = None,
    target_language: str | None = None,
    source_language: str | None = None,
) -> None:
    await _job_queue.put((message_id, duration_seconds, target_language, source_language))


async def _worker_loop() -> None:
    while True:
        message_id, duration_seconds, target_language, source_language = await _job_queue.get()
        try:
            await process_message(
                message_id=message_id,
                target_language=target_language,
                source_language=source_language,
                duration_seconds=duration_seconds,
            )
        except Exception as exc:
            logger.error("worker_error message_id=%s type=%s", message_id, type(exc).__name__)
        finally:
            _job_queue.task_done()


def start_worker() -> None:
    global _worker_task
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(_worker_loop())


async def stop_worker() -> None:
    global _worker_task
    if _worker_task is not None and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
    _worker_task = None


async def recover_stuck_jobs(session_factory=None, stale_minutes: int = 5) -> int:
    """Detect interrupted jobs after a backend restart and re-enqueue or mark partially_failed."""
    factory = session_factory or AsyncSessionLocal
    recovered = 0
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)
    active_statuses = [
        ProcessingStatus.uploaded,
        ProcessingStatus.transcribing,
        ProcessingStatus.translating,
        ProcessingStatus.synthesizing,
    ]

    async with factory() as db:
        result = await db.execute(
            select(VoiceMessage).where(VoiceMessage.processing_status.in_(active_statuses))
        )
        for msg in result.scalars().all():
            last_attempt = msg.last_attempt_at
            if last_attempt is not None and last_attempt.tzinfo is None:
                last_attempt = last_attempt.replace(tzinfo=timezone.utc)

            is_stale_lock = msg.processing_lock and (last_attempt is None or last_attempt < cutoff)
            is_unclaimed_uploaded = (not msg.processing_lock) and msg.processing_status == ProcessingStatus.uploaded
            if not (is_stale_lock or is_unclaimed_uploaded):
                continue

            if (msg.failure_count or 0) >= 3:
                msg.processing_lock = False
                msg.processing_status = (
                    ProcessingStatus.partially_failed
                    if msg.original_transcript
                    else ProcessingStatus.failed
                )
                msg.error_details = "Processing interrupted multiple times."
                await db.commit()
            else:
                if is_stale_lock:
                    msg.failure_count = (msg.failure_count or 0) + 1
                msg.processing_lock = False
                await db.commit()
                await enqueue_job(msg.id)
                recovered += 1

    return recovered
