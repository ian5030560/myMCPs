"""The status tools of every server word running, failed, interrupted and unknown jobs the same
way (ADR 0010); each server only says what a completed job returns. Written with the image
server's words, so these tests also pin the replies of check_generation_status."""

import asyncio
from pathlib import Path

import pytest

from mymcps.core.jobs import Job, JobManager, Plan, StatusWording, saved_text, started_message

IMAGE = StatusWording("check_generation_status", noun="image", plural="images", interval=20)
VIDEO = StatusWording("check_video_status", noun="answer", plural="answers", interval=30)
FOLDER = Path("C:/out")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def jobs(tmp_path, clock):
    return JobManager(lambda: tmp_path, clock=clock)


def plan(run) -> Plan:
    return Plan(fingerprint="f", run=run)


def completed(job) -> list:
    return [f"Saved: {', '.join(job.paths)}", "<preview>"]


def report(jobs, job_id) -> list:
    return jobs.report(job_id, folder=FOLDER, wording=IMAGE, completed=completed)


async def test_a_running_job_says_when_to_check_again(jobs, clock):
    gate = asyncio.Event()

    async def run():
        await gate.wait()
        return []

    job = jobs.start("generate_image", plan(run))
    clock.now += 7
    assert report(jobs, job.id) == [
        f"Job {job.id} is running (7 s so far). Check again in about 20 seconds; do not start "
        "the image again."]
    gate.set()
    await jobs.settle()


async def test_a_completed_job_is_rendered_by_the_server(jobs, clock):
    async def run():
        clock.now += 12
        return [Path("a.png")]

    job = jobs.start("generate_image", plan(run))
    await jobs.settle()
    assert report(jobs, job.id) == [
        f"Job {job.id} completed after 12 s.\nSaved: a.png", "<preview>"]


async def test_a_failed_job_gives_the_reason(jobs, clock):
    async def run():
        clock.now += 3
        raise RuntimeError("the key was refused")

    job = jobs.start("generate_image", plan(run))
    await jobs.settle()
    assert report(jobs, job.id) == [f"Job {job.id} failed after 3 s: the key was refused"]


async def test_a_job_whose_server_stopped_is_interrupted(tmp_path, jobs, clock):
    gate = asyncio.Event()

    async def run():
        await gate.wait()
        return []

    job = jobs.start("generate_image", plan(run))
    restarted = JobManager(lambda: tmp_path, clock=clock)
    assert report(restarted, job.id) == [
        f"Job {job.id} was interrupted: the server that ran it stopped (or was restarted) before "
        "it finished, so the result is not known. The model may have received the request and "
        f"the image may already be saved; look in {FOLDER} for images made after the job "
        "started before generating again."]
    gate.set()
    await jobs.settle()


def test_an_unknown_job_points_at_the_output_folder(jobs):
    assert report(jobs, "0123456789ab") == [
        "Unknown job 0123456789ab: no such job was started, or it finished more than 24 hours "
        f"ago and was forgotten. If the image is still wanted, look in {FOLDER} before "
        "generating it again."]


def test_the_noun_and_interval_come_from_the_server(jobs):
    audio = StatusWording("check_audio_status", noun="transcript or answer", 
                          plural="transcripts or answers", interval=30)
    reply = jobs.report("0123456789ab", folder=FOLDER, wording=audio, completed=completed)
    assert "If the transcript or answer is still wanted" in reply[0]


# ── the replies the text tools share ─────────────────────────────────────────────────────

async def test_started_message_names_the_job_and_the_next_call(jobs):
    async def run():
        return []

    text = started_message(jobs, "watch_video", plan(run), VIDEO,
                           subject="video", work="watched")
    job_id = jobs.get(text.split("job ")[1].split(".")[0]).id
    assert f"Started job {job_id}. The video is being watched" in text
    assert f'check_video_status(job_id="{job_id}")' in text and "30 seconds" in text
    assert "Do NOT call watch_video again with the same arguments" in text
    await jobs.settle()


async def test_started_message_for_a_repeat_points_at_the_existing_job(jobs):
    gate = asyncio.Event()

    async def run():
        await gate.wait()
        return []

    first = started_message(jobs, "t", plan(run), VIDEO, subject="video", work="watched")
    second = started_message(jobs, "t", plan(run), VIDEO, subject="video", work="watched")
    assert "nothing new was sent" in second and "Started job" in first
    gate.set()
    await jobs.settle()


def test_saved_text_returns_the_path_and_the_text(jobs, tmp_path):
    saved = tmp_path / "answer.txt"
    saved.write_text("hello", encoding="utf-8")
    job = Job("a", "t", "f", 0.0, "completed", paths=[str(saved)])
    assert saved_text(job) == [f"Saved to {saved}\n\nhello"]


def test_saved_text_says_so_when_the_file_cannot_be_read(tmp_path):
    missing = tmp_path / "gone.txt"
    job = Job("a", "t", "f", 0.0, "completed", paths=[str(missing)])
    [text] = saved_text(job, "answer")
    assert text.startswith(f"The answer was saved to {missing}, but it cannot be read now")


def test_document_writes_the_interval_into_a_tools_description():
    @IMAGE.document
    def tool():
        """Call {other} about every {interval} seconds."""

    assert tool.__doc__ == "Call {other} about every 20 seconds."
