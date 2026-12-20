# Audio tools start jobs and answer at once

`transcribe_audio` and `listen_audio` now work like the image tools (ADR 0006): every call checks what can fail, records a job, starts the model call in the background and returns a job id at once, and `check_audio_status(job_id)` reports on it. Long recordings outlive the clients: a 91-minute transcription took 138 to 176 seconds without timestamps and about 430 seconds with them, and a question about an 8.6-hour recording about 100 seconds, while Claude Code over stdio gives up after about 60 seconds, a remote device after about 140, and Claude Desktop's local chat waited at least 138. A call that outlives the client shows nothing, the vendor may still bill it, and the agent tends to send it again. The reasons for a job rather than progress notifications or a short wait are those of ADR 0006 and are not repeated here.

## Decisions

- **Every call is a job**, for both tools and whatever the recording's length, so the agent learns one kind of answer.
- **What can fail, fails in the call**: resolving the model and refusing one known not to read audio, parsing `start`/`end`, checking that the output folder can be written, downloading a URL, checking with ffmpeg that the file is readable and has sound, the vendor's duration cap, and the fingerprint. **Everything else runs in the job**: compressing, splitting, uploading, the model calls, saving the result and deleting temporary files. Compression is in the job because its time for a recording of several hours was never measured and could itself approach a client's limit.
- **The same request is the same job**, as in ADR 0006: the fingerprint is the tool, the resolved model, `start` and `end` as seconds (so `1:00` and `60` match), the other arguments as given, and the SHA-256 of the recording's bytes. The window is `duplicate_window_minutes` in the `[audio]` section, 10 minutes by default. A repeat deletes its own download before it answers with the existing job id.
- **The result is a text file** in the output folder (a transcript or an answer, `.txt`), and the job keeps its path like an image job, so a restarted server still returns it and a job record still holds no content. The tools get no `output_dir` argument.
- **One status tool per server.** `check_audio_status` reports on jobs from both audio tools; the image tool keeps its name. The wording for a running, failed, interrupted or unknown job is shared in the core, and each server writes what a completed job returns: the image server its previews, the audio server the full text and the file's path. A running job reports only the time so far and asks for another check in about 30 seconds; there is no progress count and no partial transcript.
- **Audio model calls carry `timeout=600` and `max_retries=0`**, as image calls do, so a billed retry cannot happen without the agent knowing. The transcriber's own waiting out of rate limits stays: it is this project's code and it is logged. The question call is shared with `watch_video`, so video questions get the same two settings; nothing else about video changes.
- **The question template and the transcriber gain a plan step** that does the checks and returns the job's plan; `ask()` and `transcribe()` stay as plan-then-run and still return text. The order of the steps that ADR 0009 gives to `ask()` is now split between the plan and the coroutine it returns. `watch_video` keeps calling `ask()` and does not change.

## Considered Options

- **Only `transcribe_audio`**: a question about a long recording already takes longer than Claude Code waits.
- **The result's text inside the job record**: records would grow with every transcript, against ADR 0006's rule that a record holds a hash, not the request or its result. **Memory only**: a restart loses the result, which is when an agent sends the request again.
- **A fingerprint from the path, size and modification time**: cheaper, but the same recording passed by another path or URL would be billed again.
- **Progress or finished chunks while running**: the record would have to change during the job and the reply would get more complex; left for a later ticket.
- **Video in the same change**: left for its own ticket once audio is measured; the core parts are written so that video can use them unchanged.

## Consequences

- Every caller of the two tools gets a job id first. A missing key now shows as a failed job when the agent checks, not as an error in the call, as for images.
- The output folder gains `transcript-*.txt` and `answer-*.txt` files next to the `.jobs` records.
- Downloading a URL and hashing a recording of several hundred megabytes delay the immediate reply by a few seconds.
- A server stopped in the middle of a job leaves that job's temporary files in the system's temporary folder.
- The tools' answers change shape, so the next release is 0.2.0.

## Later: video

`watch_video` became a job too, with the same reasons (a question about a long video outlasts the client's wait, and the agent sends it again). Everything under "Decisions" applies unchanged: every call is a job, what can fail fails in the call (including the vendor's fixed length cap), the fingerprint is the tool, the resolved model, `start` and `end` as seconds, `prompt`, `timestamps` and the SHA-256 of the video, the result is an `answer-*.txt` file kept by the job record, and the window is `duplicate_window_minutes`, now also in `[video]`. Cutting and re-encoding run in the job, as compression does for audio.

What differs:

- **The status tool is `check_video_status`**, one per server as decided above; it reports on `watch_video` only.
- **`extract_frames` and `video_info` stay direct.** They call no model, so nothing can be billed after a client gives up, and seeking for frames is quick.
- **The question flow has one route.** `Watcher` gives `open` and `prepared`, so `MediaQuestion.plan()` serves it as it serves `Listener`; the earlier note that `watch_video` keeps calling `ask()` no longer holds.
