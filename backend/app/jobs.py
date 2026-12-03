"""Thread-safe job store and ordered SSE event bus with automatic TTL cleanup."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, AsyncIterator, Optional

from app.models import AnalysisResult


@dataclass
class JobRecord:
    job_id: str
    session_id: str
    job_dir: Path
    created_at: float = field(default_factory=time.time)
    status: str = "queued"
    stage: str = "uploading"
    progress_pct: float = 0.0
    error: Optional[str] = None
    video_path: Optional[Path] = None
    result: Optional[AnalysisResult] = None
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[Optional[dict[str, Any]]]]] = field(default_factory=list)
    done: bool = False


class JobManager:
    """In-memory job registry + disk artifact manager for temporary video jobs."""

    def __init__(self, jobs_dir: Path, ttl_sec: int = 3600) -> None:
        self.jobs_dir = jobs_dir
        self.ttl_sec = ttl_sec
        self._jobs: dict[str, JobRecord] = {}
        self._lock = Lock()

    def create_job(self, session_id: str) -> JobRecord:
        self.cleanup_expired()
        job_id = uuid.uuid4().hex
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        record = JobRecord(job_id=job_id, session_id=session_id, job_dir=job_dir)
        with self._lock:
            self._jobs[job_id] = record
        return record

    def get_job(self, job_id: str, session_id: str) -> Optional[JobRecord]:
        with self._lock:
            record = self._jobs.get(job_id)
        if not record or record.session_id != session_id:
            return None
        return record

    def emit(
        self,
        job: JobRecord,
        event_type: str,
        stage: str,
        message: str,
        progress_pct: Optional[float] = None,
        data: Optional[dict[str, Any]] = None,
    ) -> None:
        """Append an event to history and push it to all live SSE subscribers."""
        payload: dict[str, Any] = {
            "id": len(job.events) + 1,
            "type": event_type,
            "stage": stage,
            "message": message,
            "ts": round(time.time(), 3),
        }
        if progress_pct is not None:
            job.progress_pct = round(progress_pct, 1)
            payload["progress_pct"] = job.progress_pct
        if data:
            payload["data"] = data

        with self._lock:
            job.stage = stage
            job.events.append(payload)
            subs = list(job.subscribers)

        for loop, queue in subs:
            loop.call_soon_threadsafe(queue.put_nowait, payload)

    def complete(self, job: JobRecord, result: AnalysisResult) -> None:
        with self._lock:
            job.status = "completed"
            job.result = result
            job.done = True
            subs = list(job.subscribers)
        self.emit(
            job,
            event_type="complete",
            stage="complete",
            message=f"Analysis complete: {len(result.reps)} repetition(s) evaluated.",
            progress_pct=100.0,
        )
        for loop, queue in subs:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    def fail(self, job: JobRecord, stage: str, error_message: str) -> None:
        with self._lock:
            job.status = "failed"
            job.error = error_message
            job.done = True
            subs = list(job.subscribers)
        self.emit(job, event_type="error", stage=stage, message=error_message)
        for loop, queue in subs:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    async def subscribe(self, job: JobRecord) -> AsyncIterator[str]:
        """Yield historical + live SSE-formatted frames for a job."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()

        with self._lock:
            history = list(job.events)
            already_done = job.done
            if not already_done:
                job.subscribers.append((loop, queue))

        try:
            for item in history:
                yield f"id: {item['id']}\nevent: {item['type']}\ndata: {json.dumps(item)}\n\n"
            if already_done:
                return
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield f"id: {item['id']}\nevent: {item['type']}\ndata: {json.dumps(item)}\n\n"
        finally:
            with self._lock:
                job.subscribers = [(lp, q) for lp, q in job.subscribers if q is not queue]

    def cleanup_expired(self) -> None:
        cutoff = time.time() - self.ttl_sec
        expired_ids: list[str] = []
        with self._lock:
            for jid, rec in self._jobs.items():
                if rec.created_at < cutoff:
                    expired_ids.append(jid)
            for jid in expired_ids:
                rec = self._jobs.pop(jid)
                shutil.rmtree(rec.job_dir, ignore_errors=True)
