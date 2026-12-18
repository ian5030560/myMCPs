Status: ready-for-agent

# Audio server: transcribe and listen

> Update (2026-11-29): the 9.5 hour listening limit for Gemini written below was disproved by a real run and is no longer in the code; see the update at the end of [ADR 0005](../../docs/adr/0005-long-audio-compress-first-split-only-transcription.md).

## Problem Statement

The `audio` server is a shell: it declares two purposes (`listen`, `transcribe`) and exposes only `list_models`. An agent that is handed a recording (a meeting, a lecture, a voice memo, a podcast) cannot get anything out of it through mymcps. Two jobs are missing, and they are different:

- **Getting the words out.** The agent wants a transcript, optionally with timestamps, in a given language.
- **Understanding the sound.** The agent wants to ask a question that a transcript cannot answer well (who is speaking, what the tone is, what music or noise is there, what happens around a given moment).

Real recordings run into vendor limits that the agent should not have to know about: Gemini takes 20 MB inline and up to 9.5 hours per prompt through its Files API, OpenAI transcription takes 25 MB per file, and raw recordings are far larger than that. Naive solutions fail in known ways: fixed-length chunks cut words in half, overlapping chunks need fuzzy deduplication and have lost audio silently when one half was rejected, and splitting a recording for a question silently breaks answers that span the split.

## Solution

Two tools on the `audio` server, both fed by one shared preparation step (see ADR 0005 for the reasoning behind every choice here).

- **`transcribe_audio`** returns a transcript. Long recordings are split into chunks at silence, each chunk is transcribed, and segment times are shifted back onto the original recording.
- **`listen_audio`** answers a free-text question about a recording, sending the whole recording in one request. It never splits; when a recording is too long it fails with an error that tells the agent how to proceed on its own.

Both tools first convert the input to mono 16 kHz 32 kbps mp3, which fits most recordings in one request. Both accept a local path or an http(s) URL and an optional `start`/`end` to work on part of a recording. Neither writes files; results come back as text.

## User Stories

1. As an agent, I want `transcribe_audio` to return the transcript of a recording, so that I can read what was said.
2. As an agent, I want to pass a local path or an http(s) URL, so that I do not have to download audio myself.
3. As an agent, I want to pass `start` and `end`, so that I can transcribe or listen to only part of a recording.
4. As an agent, I want times in the output to be relative to the original file even when I passed `start`, so that I can refer back to the real position.
5. As an agent, I want a `timestamps` option that puts `[hh:mm:ss]` before each segment, so that I can point at a place in the recording.
6. As an agent, I want a clear error when I ask for timestamps and the model returns none, so that I do not mistake a plain transcript for a timed one.
7. As an agent, I want a `language` option on `transcribe_audio`, so that I can improve accuracy when I know the language.
8. As an agent, I want `listen_audio` to take a free-text `prompt`, so that I can ask the question I care about.
9. As an agent, I want `listen_audio` to accept the same `start`/`end` and a `timestamps` option, so that answers can cite moments in the recording.
10. As an agent, I want to pick a model per call through a `model` argument, so that I can override the configured model.
11. As an agent, I want a long recording to be transcribed without my doing anything special, so that I do not have to know the vendor's size limit.
12. As an agent, I want a recording to be split only when the compressed file is still over the vendor's size limit, so that ordinary recordings stay one request and keep their context.
13. As an agent, I want chunks cut at silence rather than at fixed offsets, so that words and sentences are not cut in half.
14. As an agent, I want segment times shifted onto the original recording after chunking, so that the transcript reads as one continuous timeline.
15. As an agent, I want a chunk the vendor rejects to be reported with its time range, never silently dropped, so that I know the transcript has a hole.
16. As an agent, I want `listen_audio` never to split the recording, so that answers that span the whole recording are not silently wrong.
17. As an agent, I want `listen_audio` to upload a recording over Gemini's inline limit through the Files API, so that long recordings up to the vendor's cap still work in one request.
18. As an agent, I want uploaded Gemini files to be deleted after the answer, so that nothing is left on the vendor's side.
19. As an agent, I want a recording longer than the listening limit to fail with an error naming two ways forward (work through it in order with `start`/`end`, carrying notes into each next `prompt`, or transcribe it first), so that I can choose the approach that fits my question.
20. As an agent, I want the recording validated (readable, has an audio stream, within limits) before any paid model call, so that a bad input never costs money.
21. As an agent, I want a bad path, a failed download, an unreadable file or a file with no audio stream to produce a readable error, so that I can fix the input.
22. As an agent, I want an error that names the missing setting when `transcribe_model` or `listen_model` is not configured, so that I know what to ask the user for.
23. As an agent, I want an error that names the configured model when it cannot do the job (a model that does not hear audio for `listen`, or does not transcribe for `transcribe`), so that I can pick another.
24. As a user, I want `transcribe_model` and `listen_model` to be separate settings in the `[audio]` section, so that I can use a cheap dedicated model for transcription and a multimodal model for listening.
25. As a user, I want a missing-ffmpeg error that names the `audio` extra to install, so that I know the fix.
26. As a user, I want temporary files (downloads, compressed audio, chunks) removed after every call, including failed ones, so that nothing piles up on disk.
27. As a user, I want nothing printed to stdout by the server, so that the stdio transport stays intact.
28. As a maintainer, I want the vendor limits (inline size, per-file size, maximum duration) kept in one place, so that a vendor change is a one-line edit.
29. As a maintainer, I want a vendor with a duration limit instead of a size limit left unsupported until manual testing confirms it, so that unverified numbers never ship.
30. As a maintainer, I want the cut-point planning to be a pure function with property-style tests, so that the data-loss edge cases are cheap to test and a later strategy change does not break the tests.
31. As a maintainer, I want an `audio` manual-testing checklist created together with the tools, so that the real-provider behaviour (compression accepted by the vendor, Files API upload and delete, real timestamps) is checked as `docs/agents/manual-testing.md` requires.

## Implementation Decisions

- **Tools**
  - `transcribe_audio(path, start=None, end=None, language=None, timestamps=False, model=None)` returns text.
  - `listen_audio(path, prompt, start=None, end=None, timestamps=False, model=None)` returns text.
  - `start`/`end` accept `hh:mm:ss`, `mm:ss` or seconds; `start` defaults to the beginning and `end` to the end.
  - Neither tool writes files; there is no `output_dir`.
  - Tool signatures use module-level types (annotations are resolved against the module's globals).
- **Purposes** stay as declared in the shell: `transcribe` (needs the transcribing ability) and `listen` (needs the audio-hearing ability); the configured model's abilities are derived from LiteLLM's table, never declared.
- **Shared preparation step** (the one deep module, used by both tools): resolve the input (path or URL, existing input resolver), probe it with ffmpeg and reject anything unreadable or without an audio stream, cut to `start`/`end`, and convert to mono 16 kHz 32 kbps mp3. All of this happens before any model call. The 32 kbps choice replaces an earlier idea of 16 kbps: Gemini's internal 16 Kbps representation is not the same thing as compressing the upload that low.
- **Transcription path**
  - If the compressed file fits the vendor's size limit, send it as one request.
  - Otherwise plan chunks: use ffmpeg `silencedetect` to find silence, then cut at the silence nearest each target length; if no silence is near, cut at the target length. No chunk exceeds the vendor limit, chunks tile the recording with no overlap and no gap, and no chunk has zero length.
  - Shift every segment's time by its chunk's start so the transcript is on the original timeline.
  - A chunk the vendor rejects is reported by time range in the result or error and never dropped silently.
  - OpenAI notes: only `whisper-1` returns timestamps (through the verbose response format), and `whisper-1` and the diarizing model are scheduled for deprecation on 2027-02-26; an error for `timestamps` on a model that returns none is required (story 6).
- **Listening path**
  - Send the whole compressed recording in one request.
  - If it exceeds Gemini's inline limit, upload it through the Files API, ask, then delete the uploaded file, also on failure.
  - If it exceeds the vendor's duration cap (9.5 h for Gemini), fail before calling the model with the error described in story 19.
  - Vendors other than Gemini that hear audio: the same limits table applies; an unknown vendor limit means the recording is sent inline and the vendor's own error is passed through readably.
- **Timestamps**: `timestamps` produces `[hh:mm:ss]` before each segment, relative to the original file. For `listen_audio` the model is instructed to cite times in that form; if none are produced the tool errors (story 6) rather than returning an unmarked answer.
- **LLM client**: `core/llm.py` gains a way to delete an uploaded file (there is only upload today) and keeps being the only module that imports `litellm`. LiteLLM errors are translated into the existing `ToolError` subclasses.
- **ffmpeg**: reuse the existing helpers (`probe`, `cut`, `split`, `compress`, `extract_audio`); add the `silencedetect` call beside them. ffmpeg stays a lazy property so servers that never use it need no `imageio-ffmpeg`; a missing install raises the existing missing-extra error naming `audio`.
- **Cut-point planning** is a pure function: inputs are the total duration, the silence intervals, the target chunk length and the hard maximum; output is the list of chunk start/end times. Detection (running ffmpeg and parsing its output) is separate and is not unit-tested on its own.
- **Limits table**: vendor, inline size limit, per-file size limit, duration cap, in one module. Initial values: Gemini 20 MB inline and 9.5 h through the Files API (about 32 tokens per second of audio); OpenAI transcription 25 MB per file.
- **Cleanup**: every temporary file created during a call is removed in a `finally`, as in the existing input resolver.
- **Docs**: `GLOSSARY.md` (Transcript, Segment, Chunk) and `docs/adr/0005-...` are already written. The README gains the audio tools and settings; `docs/manual-testing/audio.md` is created with the tools (this satisfies the "tool added" rule in the manual-testing convention).

## Testing Decisions

- Good tests check what the agent sees (the tool result or error) and what crossed the boundary to the vendor (which calls were made, with what format and size), not how the code is organised internally.
- **Seam 1: the audio server through the in-memory `mcp.Client`, with `FakeLiteLLM` and the real bundled ffmpeg.**
  - `FakeLiteLLM` is extended to record transcription calls (and their audio payload), file uploads and deletes, and to return configurable segments with times.
  - `make_ctx` is extended so it can build the audio server (configuring `transcribe_model` and `listen_model` unless `sections` is passed).
  - Audio inputs are generated with ffmpeg's lavfi sources (sine tones and silence), in tests marked `ffmpeg` like the existing core tests.
  - Behaviours covered: compressed upload is mono 16 kHz mp3; a short recording is one request; a long recording is split into chunks that end at silence; segment times are shifted correctly; a rejected chunk is reported with its range; validation fails before any model call (no fake calls recorded); `start`/`end` trim and offset times; `timestamps` formatting and the no-timestamps error; the Gemini Files API path uploads, asks and deletes (also when the ask fails); a too-long recording for listening gives the two-ways-forward error; unset purpose and wrong-ability model give readable errors; temporary files are gone afterwards; a missing ffmpeg gives the message naming `audio`.
- **Seam 2: the cut-point planner as a pure function.** It is tested directly with plain numbers, parametrised, and asserts properties rather than exact values: every chunk is within the maximum; chunks are contiguous and cover the whole recording; cut points strictly increase and no chunk has zero length; a cut falls inside a silence interval whenever one lies within the allowed window, otherwise at the target length. Boundary cases: no silence at all, silence at the very start or end, a silence longer than a chunk, total length equal to, just under and just over the limit, many dense silences. One or two concrete examples pin the "nearest silence" rule itself. These tests need no ffmpeg.
- Not tested automatically: real vendor acceptance of the compressed format, the real Files API, real timestamps (manual-testing checklist), and `silencedetect` output parsing on its own (covered by seam 1 with real audio).
- Two existing guarantees stay true: importing the servers does not load `litellm`, and a real `litellm` import writes nothing to stdout.
- Prior art: `tests/image/test_server.py` (in-memory client), `tests/core/test_ffmpeg.py` (real ffmpeg, `ffmpeg` marker, lavfi sources), `tests/conftest.py` (`FakeLiteLLM`, `make_ctx`).

## Out of Scope

- Splitting for `listen_audio`, in any form (map-reduce, accumulate, overlap); the agent does this itself with `start`/`end`.
- Writing audio or transcript files; speaker diarization; translation; text-to-speech; audio generation or editing.
- Vendors whose limit is a duration rather than a size, until manual testing confirms the numbers.
- Streaming or realtime audio.
- Video: extracting audio from video files is the `video` server's concern.
- Overlapping chunks and deduplication.

## Further Notes

- The design was settled in a grilling session; the decisions and the rejected options are recorded in ADR 0005 (fixed-length chunks, overlapping chunks, always-split-then-compress, map-reduce, accumulate, transcribe-then-answer).
- `gemini/gemini-3.5-transcribe` already exists in LiteLLM's table, so a dedicated Gemini transcription model is a valid `transcribe_model`.
- The existing docs check requires a record to list exactly its checklist's IDs, which breaks old records when an item is added later; this does not affect creating the audio checklist, but should be revisited before the checklist grows.

# Change: one shared template for questions about a recording (ADR 0009)

Decided in a grilling session after research found the audio and video question code had drifted apart. `listen_audio` and `watch_video` now subclass one base class in the core. The core runs the steps in a fixed order, and each server supplies only what differs: the error for a model that cannot hear audio, its vendor limits, how the recording is prepared, and how the recording is put inline. `transcribe_audio` is unchanged. For `listen_audio`:

- **Waiting for an uploaded recording**: a recording uploaded through the Files API is asked about only once the vendor reports it active. The server polls every 2 seconds, for at most 5 minutes, as video does, because LiteLLM's Gemini upload returns before the file can be used. A file the vendor fails to process, or that is never ready, is an error, and the file is still deleted. This is checked by hand in audio#51.
- **Largest file the Files API takes**: if a vendor lists one, a larger recording is refused before uploading.
- **A vendor without a Files API**: the recording is sent inline whatever its size. Before this change it was refused, which no spec had said. When the recording is over the listed inline limit and the vendor returns an error, the vendor's message is kept and followed by:
  - the size;
  - the listed limit;
  - the way forward, worded conditionally ("If the error is about size: ...").
- **Too long for the vendor's cap**: the length is shown in hours, minutes or seconds, whichever fits, rather than always in hours. The message names the vendor and gives the same two ways forward as before.
- The tool's method is `ask()`, shared with `watch_video`. The tool's name and parameters are unchanged.

# Change: audio tools start jobs (ADR 0010)

Decided in a grilling session on issue #18. Long recordings take longer than the clients wait (a 91-minute transcription 138 to 430 seconds, a question about an 8.6-hour recording about 100 seconds; Claude Code over stdio gives up after about 60 seconds), the vendor may still bill a call the client gave up on, and the agent tends to send it again. Both audio tools now answer at once with a job id, as the image tools do (ADR 0006). Video is out of scope; the core parts are written so that it can use them later.

## Behaviour

- **Every call to `transcribe_audio` or `listen_audio` is a job**, whatever the recording's length. The tool's name and parameters are unchanged; its answer is now a job id and what to do next.
- **Errors that can be found before the model call still come back from the call itself**, and no job is created: an unset or unsuitable model, a bad `start`/`end`, an output folder that cannot be written, a URL that cannot be downloaded, a file ffmpeg cannot read or that has no sound, a recording over the vendor's duration cap.
- **`check_audio_status(job_id)`** reports on jobs from both tools:
  - running: the time so far, and to check again in about 30 seconds without starting the job again;
  - completed: the full transcript or answer, and the path of the `.txt` file it was saved to;
  - failed: the reason (a missing key now shows up here, not in the call);
  - interrupted: the server stopped before the job ended, with the output folder to look in;
  - unknown: no such job, or it ended more than 24 hours ago.
- **The same request within 10 minutes is the same job**: the agent gets the existing job id and a note that nothing new was sent. The window is `duplicate_window_minutes` in the `[audio]` section.
- **Results are files**: a transcript is saved as `transcript-<time>-<random>.txt` and an answer as `answer-<time>-<random>.txt` in the output folder. There is no `output_dir` argument.
- The tool descriptions and the server's instructions say all this, as the image tools' do.

## Implementation Decisions

- **Plan and run.** `MediaQuestion` and `Transcriber` get a plan step (`plan(...)`) that does the checks above and returns a `Plan`: the fingerprint and the coroutine the job runs. The coroutine compresses, splits, uploads, calls the model, saves the text with `OutputManager.save` and returns the path; it deletes the job's temporary files, including a download, when it ends, whether it succeeds or fails. `ask()` and `transcribe()` remain as plan-then-run and return text; `watch_video` keeps using `ask()`.
- **Preparing in two halves.** `audio/prepare.py` is split: the first half resolves the input, probes it and checks the range and the cap, and keeps the download; the second half compresses. The download stays until the job ends.
- **Fingerprint.** The tool's name, the resolved model, `start` and `end` as seconds, the other arguments as given (`language`, `timestamps`, `prompt`), and the SHA-256 of the recording's bytes, using `core/jobs.py`'s `fingerprint`. When `JobManager` finds a running or recent job with the same fingerprint, the new plan's download is deleted before the existing id is returned.
- **Shared status wording.** The replies for running, failed, interrupted and unknown jobs move from `image/server.py` to the core, with the polling interval and the noun ("image", "transcript or answer") as parameters; each server renders a completed job itself. `check_generation_status` keeps its name and its wording.
- **Model calls.** `LLMClient.complete` and `LLMClient.transcribe` get the same `timeout=600` and `max_retries=0` as image calls; `_IMAGE_CALL` gets a name that is not about images. The transcriber's own rate-limit waits are unchanged.
- **Configuration.** The audio server declares `duplicate_window_minutes` as a section field (`SectionField`, positive), as the image server does.
- **Glossary.** **Job** now covers any model call running in the background (done in this change).

## Testing Decisions

- Automated, at the server's tools with `FakeLiteLLM` and the real bundled ffmpeg: a call answers with a job id and the model is called only by the job; `check_audio_status` returns the text and the saved file once settled; each error listed under Behaviour comes back from the call with no job and no model call; the same request twice gives one job and one model call, and leaves no temporary file; `1:00` and `60` are the same request; a failing model call is a failed job with the reason; a restarted server reports a running record as interrupted; no temporary file remains after success or failure.
- The shared status wording is tested once in the core; the image server's existing replies must not change.
- Manual (`docs/manual-testing/audio.md`): every item that expected a result from `transcribe_audio` or `listen_audio` keeps its ID and gets its expected column reworded to "a job id, then `check_audio_status` returns ..."; items that fail in the call are unchanged, and #4 (no key) becomes a failed job. New items from #52: a job id comes back at once and the file is in the output folder; the same request sent again gets the same job id and the vendor sees one request; restarting the server while a job runs reports it interrupted with the output folder; in Claude Code, a recording that takes more than 60 seconds is transcribed completely by polling.

## Out of Scope

- Video (`watch_video`), and a status tool shared by all servers.
- A progress count or finished chunks while a job runs.
- Cancelling a job (issue #7 covers images).
- Cleaning up the temporary files of a job whose server was stopped.

## Release

- This changes what the tools answer, so it goes into 0.2.0, after 0.1.2 (#23) is released.
