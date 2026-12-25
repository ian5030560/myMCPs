"""Long model calls run as jobs: a tool starts one and answers at once with its id; a second tool
reports on it (issue #6, ADR 0006).

A job is recorded in a small file next to the results, written before the model is called. Memory
alone would lose a job when the server restarts, and an agent that cannot find its job sends the
request again and pays twice. The file lets a restarted server say what became of it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"
INTERRUPTED = "interrupted"     # recorded as running, but nothing in this server is running it

DEFAULT_WINDOW = 10 * 60        # seconds in which the same request is the same job
RETENTION = 24 * 3600           # seconds a finished job is remembered (counted from its end)
JOBS_FOLDER = ".jobs"


@dataclass(frozen=True)
class Plan:
    """A call that has been checked and is ready to run: everything that can fail before the paid
    call (bad arguments, a missing model setting, an unreadable input) has already failed."""

    fingerprint: str                      # what makes two requests "the same request"
    run: Callable[[], Awaitable[list[Path]]]
    # Releases what checking the call left behind (a download) when the plan is not run because
    # an identical request already has a job. A plan that is run cleans up after itself.
    discard: Callable[[], None] | None = None


def fingerprint(*parts: object) -> str:
    """Stable digest of the things that define a request (text and bytes)."""
    digest = hashlib.sha256()
    for part in parts:
        raw = part if isinstance(part, bytes) else repr(part).encode("utf-8")
        digest.update(len(raw).to_bytes(8, "big"))
        digest.update(raw)
    return digest.hexdigest()


def _discard(plan: Plan) -> None:
    if plan.discard is not None:
        plan.discard()


@dataclass
class Job:
    id: str
    tool: str
    fingerprint: str
    started: float
    status: str = RUNNING
    finished: float | None = None
    paths: list[str] = field(default_factory=list)
    error: str = ""


@dataclass(frozen=True)
class StatusWording:
    """A server's status tool: its name, what it calls its results and how often to ask it."""
    status_tool: str    # "check_generation_status"
    noun: str           # "image": what one job makes
    plural: str         # "images": what to look for in the output folder
    interval: int       # seconds the agent should wait between two status calls

    def document(self, tool: Callable) -> Callable:
        """Decorator: write the interval where the tool's docstring says ``{interval}``. It goes
        under ``mcp.tool()``, which reads the docstring as the tool's description."""
        if tool.__doc__:        # None under ``python -OO``
            tool.__doc__ = tool.__doc__.replace("{interval}", str(self.interval))
        return tool


def started_message(jobs: JobManager, tool: str, plan: Plan, wording: StatusWording, *,
                    subject: str, work: str, duration_note: str | None = None) -> str:
    """A tool's immediate answer: start the job, or point at the one that already serves the
    same request. ``subject`` is what is worked on ("recording"), ``work`` what is done to it
    ("transcribed"). ``duration_note`` says how long the work lasts, when the default wording does
    not fit."""
    job, existing = jobs.begin(tool, plan)
    head = (f"The same request is already job {job.id} ({job.status}); nothing new was sent."
            if existing else
            f"Started job {job.id}. The {subject} is being {work} in the background; "
            f"{duration_note or f'a long {subject} can take several minutes'}.")
    return (f'{head}\nNext: call {wording.status_tool}(job_id="{job.id}"), waiting about '
            f"{wording.interval} seconds between calls. Do NOT call {tool} again with the same "
            "arguments: that is billed twice.")


def saved_text(job: Job, noun: str = "result") -> list:
    """A finished text job's reply: the file it was saved to, then its text read back from it."""
    path = Path(job.paths[0])
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"The {noun} was saved to {path}, but it cannot be read now: {exc}"]
    return [f"Saved to {path}\n\n{text}"]


class JobManager:
    def __init__(self, directory: Callable[[], Path],
                 clock: Callable[[], float] = time.time, window: float = DEFAULT_WINDOW):
        self._directory = directory     # the folder the results go to; records live inside it
        self.clock = clock
        self.window = window
        self._jobs: dict[str, Job] = {}
        self._loaded = False
        # Strong references: the event loop only keeps weak ones to a task nobody awaits.
        self._tasks: dict[str, asyncio.Task] = {}

    # ── starting and finding ────────────────────────────────────────────
    def start(self, tool: str, plan: Plan) -> Job:
        self._refresh()
        job = Job(secrets.token_hex(6), tool, plan.fingerprint, self.clock())
        self._jobs[job.id] = job
        self._save(job)                     # before the paid call
        task = asyncio.create_task(self._run(job, plan.run))
        self._tasks[job.id] = task
        task.add_done_callback(lambda _: self._tasks.pop(job.id, None))
        return job

    def begin(self, tool: str, plan: Plan) -> tuple[Job, bool]:
        """The job that serves this request and whether it already existed: an identical request
        gets the job already running or finished, otherwise a new job is started."""
        existing = self.duplicate_of(plan)
        if existing is None:
            try:
                return self.start(tool, plan), False
            except BaseException:
                _discard(plan)      # the plan never ran, so nothing else cleans up after it
                raise
        _discard(plan)
        return existing, True

    def get(self, job_id: str) -> Job | None:
        self._refresh()
        job = self._jobs.get(job_id)
        if job is None or (job.id not in self._tasks and job.status in (RUNNING, INTERRUPTED)):
            # Not run by this server: another server sharing the folder may have started or
            # finished it since the records were read.
            job = self._read(job_id) or job
            if job is not None:
                self._jobs[job_id] = job
        return job

    def duplicate_of(self, plan: Plan) -> Job | None:
        """The job that already serves this request: running here, or finished successfully less
        than ``window`` seconds ago. Failed and interrupted jobs are no reason to refuse a
        second try."""
        self._refresh()
        now = self.clock()
        for job in self._jobs.values():
            if job.fingerprint != plan.fingerprint:
                continue
            if job.status == RUNNING or (
                    job.status == COMPLETED and now - (job.finished or now) <= self.window):
                return job
        return None

    def elapsed(self, job: Job) -> float:
        return (job.finished or self.clock()) - job.started

    def report(self, job_id: str, *, folder: Path, wording: StatusWording,
               completed: Callable[[Job], list]) -> list:
        """A status tool's reply. Every server words running, failed, interrupted and unknown jobs
        the same way; ``completed`` gives what a finished job returns (its text first)."""
        job = self.get(job_id)
        if job is None:
            return [f"Unknown job {job_id}: no such job was started, or it finished more than "
                    f"{RETENTION // 3600} hours ago and was forgotten. If the {wording.noun} is "
                    f"still wanted, look in {folder} before generating it again."]
        seconds = round(self.elapsed(job))
        if job.status == COMPLETED:
            text, *rest = completed(job)
            return [f"Job {job.id} completed after {seconds} s.\n{text}", *rest]
        if job.status == FAILED:
            return [f"Job {job.id} failed after {seconds} s: {job.error}"]
        if job.status == INTERRUPTED:
            return [f"Job {job.id} was interrupted: the server that ran it stopped (or was "
                    "restarted) before it finished, so the result is not known. The model may "
                    f"have received the request and the {wording.noun} may already be saved; look "
                    f"in {folder} for {wording.plural} made after the job started before "
                    "generating again."]
        return [f"Job {job.id} is running ({seconds} s so far). Check again in about "
                f"{wording.interval} seconds; do not start the {wording.noun} again."]

    async def settle(self) -> None:
        """Wait until every job started so far has finished (tests; an orderly shutdown)."""
        while self._tasks:
            waiting = dict(self._tasks)
            await asyncio.gather(*waiting.values(), return_exceptions=True)
            # Forget them here instead of waiting for their done-callbacks: on Python 3.12 gather()
            # of tasks that already finished does not yield to the event loop, so those callbacks
            # never got to run and this loop spun forever.
            for job_id in waiting:
                self._tasks.pop(job_id, None)

    # ── running ─────────────────────────────────────────────────────────
    async def _run(self, job: Job, run: Callable[[], Awaitable[list[Path]]]) -> None:
        try:
            job.paths = [str(p) for p in await run()]
            job.status = COMPLETED
        except Exception as exc:  # noqa: BLE001 - whatever went wrong is the job's answer
            job.error = str(exc) or type(exc).__name__
            log.warning("job %s failed: %s", job.id, job.error, exc_info=not str(exc))
            job.status = FAILED
        finally:
            # A cancelled task (the server is closing) leaves the file saying "running": the next
            # server reads that as interrupted.
            if job.status != RUNNING:
                job.finished = self.clock()
                self._save(job)

    # ── the records ─────────────────────────────────────────────────────
    def _refresh(self) -> None:
        """Read what earlier servers recorded (once), and forget what is old."""
        if not self._loaded:
            self._loaded = True
            self._load()
        now = self.clock()
        for job in list(self._jobs.values()):
            ended = job.finished or (job.started if job.status == INTERRUPTED else None)
            if ended is not None and now - ended > RETENTION:
                del self._jobs[job.id]
                self._remove(job.id)

    def _folder(self) -> Path:
        return self._directory() / JOBS_FOLDER

    def _load(self) -> None:
        folder = self._folder()
        if not folder.is_dir():
            return
        for file in folder.glob("*.json"):
            job = self._read(file.stem)
            if job is not None and job.id not in self._jobs:
                self._jobs[job.id] = job

    def _read(self, job_id: str) -> Job | None:
        """One record from disk, or None. A record that says "running" is read as interrupted:
        nothing in this server runs it (it may still run in another server that shares the
        folder, so the file itself is left as it is)."""
        file = self._folder() / f"{job_id}.json"
        try:
            job = Job(**json.loads(file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError):
            log.warning("ignoring the unreadable job record %s", file)
            return None
        if job.status == RUNNING and job.id not in self._tasks:
            job.status = INTERRUPTED
        return job

    def _save(self, job: Job) -> None:
        folder = self._folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            temporary = folder / f"{job.id}.tmp"
            temporary.write_text(json.dumps(asdict(job)), encoding="utf-8")
            os.replace(temporary, folder / f"{job.id}.json")
        except OSError as exc:      # an unwritable folder must not stop the image from being made
            log.warning("could not record job %s: %s", job.id, exc)

    def _remove(self, job_id: str) -> None:
        (self._folder() / f"{job_id}.json").unlink(missing_ok=True)
