# Image tools start a job and answer at once

`generate_image` and `edit_image` check their arguments, record a job, start the model call in the background and return a job id in the same moment. `check_generation_status(job_id)` reports `running`, `completed` (paths and previews), `failed` (the reason), `interrupted` or `unknown`. Everything that can fail before the paid call (a bad `output_dir`, an unset model, an unreadable or unsupported input) still fails in the tool call itself.

The reason is the clients, not the model. One Gemini image took between 8 seconds and about 3 minutes in measurements, while the clients that were measured or reported give up after about 45 to 140 seconds (a remote device 140 s, Claude Code over stdio about 60 s, Claude Desktop about 60 s). A call that outlives the client shows the user nothing, the image is often made anyway, and the agent tends to send the request again and pay twice. Progress notifications are optional in the protocol (a client "MAY" reset its timeout on them) and cannot be relied on, and the Tasks extension is not supported by the SDK versions we checked (2.0 to 2.3), nor confirmed in Claude's clients.

## Considered Options

- **Wait up to about 45 seconds, then return a job id**: keeps the old behaviour for fast images. No project we found does this (the research notes in `.scratch/research/` list the ones that were read), the wait has to sit below the shortest client limit and that limit is not documented, and it gives the agent two different answers to the same call. Rejected for one rule that is the same every time.
- **Always wait**: what the official Google servers do, with a long timeout in their own client. It does not help when the client gives up first.
- **Progress notifications to keep the call alive**: works in some clients and not in others, with contradicting reports for Claude Desktop.
- **MCP Tasks**: the protocol's own answer, but an extension that neither our SDK nor, as far as we could confirm, the Claude clients support yet. The job statuses are kept close to it so a later move is small.

## Decisions

- **The same request is the same job.** A fingerprint of the tool, resolved model, arguments and the bytes of every input image is compared with jobs that are running or finished successfully within a window (10 minutes, `duplicate_window_minutes` in the server's section). A repeat gets the existing job id and a note that nothing new was sent. Failed and interrupted jobs are not matched, so a second try is allowed. There is no `idempotency_key`: the agent would have to supply it, and the one time it forgets is the time it matters.
- **A record is written before the paid call**, as one small file per job in a hidden `.jobs` folder inside the output folder (written to a temporary file and renamed). A server that restarts reads them: a finished job still returns its images, and a job recorded as running that nothing runs is reported `interrupted` with the output folder to look in, because the model may well have received the request. Memory alone would turn every restart into "unknown", which is the moment an agent sends the request again. The file is left untouched when it is read as interrupted, since another server sharing the folder may still be running it.
- **Finished jobs are remembered for 24 hours counted from their end**; a running job never expires. A failed job keeps its reason for the same time, so asking twice gives the same answer.
- **The job does not depend on the request.** It is its own task, so a client that cancels or closes does not stop it. There is no tool to cancel a job; that is a separate ticket, because stopping the vendor call and a cancel that races with completion need their own design (the one project we read that has a cancel tool only changes a database row and lets completion overwrite it).
- **Image calls carry an explicit timeout (600 s) and no retries of their own** (`max_retries=0`), so a retry the vendor bills cannot happen without the agent knowing. A model's own `extra` settings can still override the timeout.
- **A reply while running or failed carries no images**; the polling reply stays small and says what to do next, including not to start the image again.

## Consequences

- Every existing caller of `generate_image` and `edit_image` now gets a job id first. The tool descriptions and every reply tell the agent the next step. `stability_edit`, video and audio are unchanged for now; the job manager is in the core so they can use it.
- The output folder gains a `.jobs` folder. A record holds the id, the request fingerprint (a hash, not the prompt), times, the saved paths and, for a failed job, the vendor's error text, which is the one place a vendor could echo part of a request.
- `edit_image` reads and fingerprints its inputs before it answers, so a slow image URL delays the "immediate" reply by its download time.
- A job started by another server sharing the output folder is found by re-reading its record; until it ends it shows as `interrupted` to servers that do not run it.

## Update (2026-12-18): the audio tools use jobs too

ADR 0010 applies this decision to `transcribe_audio` and `listen_audio`, with their own status tool, `check_audio_status`. The wording for a running, failed, interrupted or unknown job moves to the core and is shared; `check_generation_status` keeps its name and its replies.
