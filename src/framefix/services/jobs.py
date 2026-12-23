"""One active job, one replaceable pending request, generation-scoped delivery."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from framefix.domain import CancellationToken, Cancelled
from framefix.imaging.pipeline import Progress

Work = Callable[[CancellationToken, Progress], Any]


@dataclass(frozen=True)
class JobEvent:
    kind: str
    name: str
    generation: int
    value: Any = None
    error: Exception | None = None


@dataclass
class _Job:
    name: str
    generation: int
    work: Work
    token: CancellationToken


class JobManager:
    """Submit/poll on the owning UI thread; workers only publish bounded progress."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="framefix")
        self._generation = 0
        self._active: tuple[_Job, Future[Any]] | None = None
        self._pending: _Job | None = None
        self._progress: JobEvent | None = None
        self._lock = threading.Lock()
        self._closed = False

    @property
    def busy(self) -> bool:
        return self._active is not None or self._pending is not None

    @property
    def current(self) -> str | None:
        """Name of the job the user is waiting for."""
        job = self._pending or (self._active[0] if self._active else None)
        return job.name if job else None

    @property
    def pending_count(self) -> int:
        return int(self._pending is not None)

    def submit(self, name: str, work: Work) -> int:
        if self._closed:
            raise RuntimeError("Job manager is closed")
        self._generation += 1
        job = _Job(name, self._generation, work, CancellationToken())
        if self._active:
            self._active[0].token.cancel()
            self._pending = job
        else:
            self._start(job)
        return job.generation

    def _start(self, job: _Job) -> None:
        def progress(percent: int, label: str) -> None:
            with self._lock:
                self._progress = JobEvent("progress", job.name, job.generation, (percent, label))

        self._active = (job, self._executor.submit(job.work, job.token, progress))

    def cancel(self, *, invalidate: bool = True) -> None:
        if invalidate:
            self._generation += 1
        self._pending = None
        if self._active:
            self._active[0].token.cancel()

    def poll(self) -> list[JobEvent]:
        events: list[JobEvent] = []
        with self._lock:
            progress, self._progress = self._progress, None
        if progress and progress.generation == self._generation:
            events.append(progress)
        if self._active and self._active[1].done():
            job, future = self._active
            self._active = None
            try:
                value = future.result()
                event = JobEvent("result", job.name, job.generation, value)
            except Cancelled as error:
                event = JobEvent("cancelled", job.name, job.generation, error=error)
            except Exception as error:
                event = JobEvent("error", job.name, job.generation, error=error)
            if job.generation == self._generation:
                events.append(event)
            if self._pending and not self._closed:
                pending, self._pending = self._pending, None
                self._start(pending)
        return events

    def close(self) -> None:
        self._closed = True
        self.cancel()
        self._executor.shutdown(wait=False, cancel_futures=True)
