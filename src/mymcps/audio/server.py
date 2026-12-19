from __future__ import annotations

from pathlib import Path

from mymcps.core.abilities import HEARS_AUDIO, TRANSCRIBES
from mymcps.core.jobs import Job, JobManager, Plan, StatusWording
from mymcps.core.server import BaseMediaServer
from mymcps.core.spec import Purpose, SectionField, ServerSpec

from .listener import Listener
from .transcriber import Transcriber

_STATUS = StatusWording(noun="transcript or answer", plural="transcripts and answers (.txt)",
                        interval=30)


def _begin(jobs: JobManager, tool: str, plan: Plan, work: str) -> str:
    """Start the job, or point at the one that already serves the same request."""
    job, existing = jobs.begin(tool, plan)
    head = (f"The same request is already job {job.id} ({job.status}); nothing new was sent."
            if existing else
            f"Started job {job.id}. The recording is being {work} in the background; a long "
            "recording can take several minutes.")
    return (f'{head}\nNext: call check_audio_status(job_id="{job.id}"), waiting about '
            f"30 seconds between calls. Do NOT call {tool} again with the same arguments: "
            "that is billed twice.")


def _completed(job: Job) -> list:
    """A finished job's text, read back from the file it was saved to."""
    path = Path(job.paths[0])
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"The result was saved to {path}, but it cannot be read now: {exc}"]
    return [f"Saved to {path}\n\n{text}"]


class AudioServer(BaseMediaServer):
    spec = ServerSpec("audio", purposes=(
        Purpose("listen", "answering questions about, summarising and translating audio",
                HEARS_AUDIO),
        Purpose("transcribe", "speech to text", TRANSCRIBES),
    ), fields=(
        # Minutes in which the same request counts as the same job (see check_audio_status).
        SectionField("duplicate_window_minutes", positive=True),
    ))
    instructions = (
        "Understand audio. `path` is a local path or an http(s) URL. `start` and `end` take "
        "seconds, mm:ss or hh:mm:ss, and limit the work to part of the recording. `model` is "
        "an alias from list_models or a LiteLLM string such as openai/whisper-1. "
        "transcribe_audio and listen_audio run as background jobs: each answers at once with a "
        "job id; call check_audio_status about every 30 seconds until the transcript or answer "
        "comes back, and never send the same request again while waiting.")
    default_port = 8703

    def register_tools(self) -> None:
        ctx = self.ctx
        transcriber, listener = Transcriber(ctx), Listener(ctx)

        @self.mcp.tool()
        async def transcribe_audio(path: str, start: str | float | None = None,
                                   end: str | float | None = None, language: str | None = None,
                                   timestamps: bool = False, model: str | None = None) -> str:
            """Transcribe speech in an audio (or video) file to text, as a background job.

            Answers at once with a job id; a long recording takes minutes. Then call
            check_audio_status(job_id) about every 30 seconds until it reports completed, which
            returns the full transcript and the .txt file it was saved to. Never call
            transcribe_audio again for the same recording while waiting: the same request is
            recognised for a few minutes, but a changed one starts (and bills) a new job.

            Args:
                path: Local path or http(s) URL of the recording.
                start: Where to begin (seconds, mm:ss or hh:mm:ss). Defaults to the beginning.
                end: Where to stop. Defaults to the end.
                language: Language spoken, as an ISO-639-1 code such as "en", or a region
                    code such as "zh-TW" (helps accuracy when you know it). For Chinese the
                    code also picks the script: bare "zh" means Simplified (it is sent as
                    zh-CN), "zh-TW" or "zh-Hant" asks for Traditional. Gemini ignores that
                    choice when `timestamps` is on and then writes Simplified.
                timestamps: Put [hh:mm:ss] before each segment, counted from the start of the
                    original recording. Fails if the model returns no times.
                model: Model alias or LiteLLM string. Defaults to the configured
                    `transcribe_model`.
            """
            plan = await transcriber.plan(path, start=start, end=end, language=language,
                                          timestamps=timestamps, model=model)
            return _begin(ctx.jobs, "transcribe_audio", plan, "transcribed")

        @self.mcp.tool()
        async def check_audio_status(job_id: str) -> list:
            """Report on a job started by transcribe_audio or listen_audio.

            Returns the status (running, completed, failed, interrupted or unknown). A completed
            job comes with the full text and the path of the .txt file it was saved to. While a
            job is running, call this again about every 30 seconds; never start the same
            request again.

            Args:
                job_id: The job id from transcribe_audio or listen_audio.
            """
            return ctx.jobs.report(job_id, folder=ctx.outputs.base_directory(),
                                   wording=_STATUS, completed=_completed)

        @self.mcp.tool()
        async def listen_audio(path: str, prompt: str, start: str | float | None = None,
                               end: str | float | None = None, timestamps: bool = False,
                               model: str | None = None) -> str:
            """Answer a question about an audio (or video) file by listening to it: who speaks,
            tone, music and other sounds, summaries, translation, as a background job. The whole
            recording is sent in one request and never split, so the answer can span it.

            Answers at once with a job id; a long recording takes minutes. Then call
            check_audio_status(job_id) about every 30 seconds until it reports completed, which
            returns the full answer and the .txt file it was saved to. Never call listen_audio
            again with the same question while waiting: the same request is recognised for a
            few minutes, but a changed one (another `prompt` too) starts (and bills) a new job.

            Args:
                path: Local path or http(s) URL of the recording.
                prompt: What you want to know.
                start: Where to begin (seconds, mm:ss or hh:mm:ss). Defaults to the beginning.
                end: Where to stop. Defaults to the end.
                timestamps: Ask the model to cite moments as [hh:mm:ss], counted from the start
                    of the original recording. An answer with no such marks is still returned; with
                    `start` it ends with a note saying how many seconds to add.
                model: Model alias or LiteLLM string. Defaults to the configured `listen_model`.
            """
            plan = await listener.plan(path, prompt, start=start, end=end,
                                       timestamps=timestamps, model=model)
            return _begin(ctx.jobs, "listen_audio", plan, "listened to")


main = AudioServer.main


if __name__ == "__main__":
    main()
