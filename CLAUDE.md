# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

One Python package, `mymcps`, that ships several independent MCP servers (today `image`, `video`, `audio`, started with `mymcps-image` and so on; all three have real tools). All model calls go through LiteLLM. MCP SDK is `mcp` 2.x (`MCPServer` from `mcp.server.mcpserver`, snake_case result fields such as `is_error`).

**Configuration** follows `.scratch/config-file/spec.md` (implemented; tickets in `.scratch/config-file/issues/`): servers `image`/`video`/`audio` started with `mymcps-<name>`; one `<purpose>_model` per job and no built-in default models; providers (connection details, with a vendor) and model aliases; a single `api_key` field and `${NAME}` variables; strict validation scoped to the running server; layered files (shared, server file, `--project-config` layer); model abilities derived from LiteLLM's table, never declared; servers with no purposes read no model settings. The only environment variable is `MYMCPS_CONFIG`. Names from the earlier layout are rejected with an error that says what replaced them (`LEGACY_*` in `core/config.py`). Read the spec and `docs/adr/` before changing config or core behaviour.

## Commands

Python 3.10 is the baseline (pip + venv, no uv). Always install through the constraints file:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -c requirements.txt -e ".[all,dev]"
```

```bash
ruff check .                                   # lint (line length 100)
pytest                                         # all tests (mocks only, no API keys needed)
pytest tests/image/test_editor.py::test_stability_with_mask_uses_inpaint   # one test
pytest -m "not ffmpeg"                         # skip tests that run the bundled ffmpeg binary
python bundle/build.py image                   # stage the MCP Bundle files in build/bundle-image
python bundle/build.py image --pack            # also lock, validate, pack: dist/mymcps-image-<version>.mcpb (needs uv and Node)
docker compose run --rm --build test           # Linux check, installs with -c requirements.txt
mymcps-image                                   # run a server over stdio
mymcps-image --http --port 8701                # Streamable HTTP (8701/8702/8703 per server)
```

Linux on another Python: `$env:PYTHON_VERSION = "3.10"; docker compose run --rm --build test`. Add `--progress plain` to `docker compose build` to see pip output.

Dependencies: `requirements.txt` pins every runtime dependency (used as a pip constraints file, no hashes). LiteLLM is pinned to an exact version on purpose (ADR 0003). To change a dependency: `pip-compile pyproject.toml --extra all --strip-extras -o requirements.txt --upgrade-package <name>`, review the diff, install into a clean venv and check `site-packages` for unexpected `.pth` files (a malicious package can run code at every Python start through a `.pth` file). `pip` does not verify hashes in a constraints file, and `requirements.txt` is generated on Windows, so a package needed only on macOS or Linux would resolve to its latest version there.

## Architecture

- **`core/spec.py` `ServerSpec` / `Purpose`**: a server declares its name (lowercase, digits, hyphens) and its purposes; the core knows no server by name. A purpose `gen` is configured as `gen_model` in the `[<server name>]` section. Every server is also listed in the `mymcps.servers` entry-point group in `pyproject.toml`, which the name-uniqueness test iterates, so a new server is covered automatically (reinstall with `pip install -e .` after adding one).
- **`core/server.py` `BaseMediaServer`**: each server subclasses it, sets `spec`, `default_port`, and registers tools in `register_tools()`. The command is `mymcps-<name>`. The base registers `list_models` and parses `--http/--host/--port/--config`.
- **`core/context.py` `AppContext`**: the dependency-injection point. Holds settings, `LLMClient`, `ModelRegistry`, `InputResolver`, `OutputManager`; `ffmpeg` is a lazy property so servers that never use it need no `imageio-ffmpeg`. Tests build it directly with fakes.
- **`core/ffmpeg.py` `FFmpeg`**: only what every server needs: `run` (stderr back, `check=False` for jobs that exit non-zero on purpose), `probe`, `new_path` / `series` (temporary file names in the work folder), `range_args`, and the public `exe` / `workdir`. Creating one imports nothing: `exe` finds the bundled binary on first use and raises `MissingExtraError` naming the server's extra; `AppContext.ffmpeg` stays lazy so the image server never builds one (`test_the_image_server_never_builds_ffmpeg`). The operations one server uses are module functions next to it that take the context's `FFmpeg` as the first argument: `audio/ffmpeg_ops.py` (`extract_audio`, `detect_silences`, `split_at`) and `video/ffmpeg_ops.py` (`extract_frames`, `compress`). Time strings are parsed in `core/timing.py` (`parse_timestamp`), not here; tests that replace an operation patch it on its `ffmpeg_ops` module.
- **`core/llm.py` `LLMClient`** is the only module that imports `litellm`. The import is lazy (servers start and list tools without it); when a model is configured, the purpose check (`ModelRegistry.check_purposes`, which reads LiteLLM's model table) loads it in a daemon thread that `BaseMediaServer` starts once serving begins, so the handshake never waits for it (ADR 0008; tests join `server.purpose_check`) and wrapped in `redirect_stdout(sys.stderr)`, because **stdout is the stdio MCP transport**: nothing may print to stdout. `BaseMediaServer` closes LiteLLM's HTTP clients through the MCP lifespan (`LLMClient.aclose`), otherwise Windows prints "Event loop is closed" to stderr at exit. Image, question and transcription calls carry `timeout=600` and `max_retries=0` (`_MODEL_CALL`; a model's `extra` may override), so a vendor never bills a retry the agent does not know about; waiting out a rate limit stays in the caller. LiteLLM exceptions are translated into the `ToolError` subclasses in `core/errors.py` so the agent sees a readable message. Its calls return plain values from `core/responses.py` (`Transcription`, `GeneratedImage`, answer text, file id), converted once there, so nothing else knows what a LiteLLM response looks like (objects or dicts).
- **`core/models.py`**: `ModelRegistry.resolve(purpose, model)` picks the model for one of the server's purposes (a `model` argument wins; an unset purpose raises `PurposeNotConfiguredError` naming the field), and `resolve_model(name)` turns an alias from `[models.*]` or a raw `vendor/model` string into a `ResolvedModel`; `call_kwargs()` is what gets passed to LiteLLM. A model's provider is its explicit link, else the provider named after its vendor, else a built-in default; `ResolvedModel.vendor` (the provider's vendor) is what vendor-specific behaviour reads, never a string prefix. `core/vendors.py` holds the known vendors and their standard key variables.
- **`core/inputs.py` / `core/outputs.py` / `core/previews.py`**: tools accept local paths or http(s) URLs (downloaded to temp, cleaned up after use) and save results via `OutputManager.save`; tools that return images call `previews.image_result(paths)`, a `[text, Image, ...]` list that MCPServer turns into text plus image content blocks. `previews.py` is the only core module that imports pillow, and only the image and video servers import it: pillow is in the `image`, `video` and `all` extras, not in the base dependencies, so the audio server does not install it (`test_the_audio_server_does_not_load_pillow` keeps it that way).
- **`core/questions.py` `MediaQuestion`** (ADR 0009, ADR 0010): one question about one whole media file, in two halves. Checking (`_check`, in the tool call): resolve the model, refuse one known not to read the medium (an unknown one is tried), `open` the file (a `MediaTooLong` raised there gets the subclass's `advice`). Answering (`_answer`, may run in a job): `prepared`, send it inline or upload it through the Files API (wait until `active`, polling every 2 s up to 5 minutes; refuse a file over `max_bytes`; always delete it), ask, append `advice` to the provider's `ContextTooLongError`, reject an empty answer, move cited times by `start`. `ask()` does both and returns text; `plan()` also checks the output folder is writable and returns a `Plan` whose fingerprint is `tool`, the model, `start`/`end` as seconds, `prompt`, `timestamps` and the file's SHA-256, and whose job saves `answer-*.txt`. A vendor with no Files API gets an oversized file inline anyway; only then a `ProviderError` gets the size and the way forward appended, conditionally (LiteLLM has no reliable "too large" mark). Subclasses give `cannot_read`, `limits_for`, `inline_part`, and either `open` + `prepared` (checks in the call, can `plan()`: `Listener`) or only `prepare` (everything while answering, `ask()` only: `Watcher`). `PreparedMedia`, `MediaLimits` and `OpenedMedia` are the shared types.
- **`core/jobs.py` `JobManager`** (ADR 0006): a long model call runs as a job. `Plan` is a call that has been checked (everything that can fail before the paid call has failed) and carries a `fingerprint` of the request, a `run` coroutine and an optional `discard` (what to delete when the plan is not run: `begin` calls it for a duplicate, or when recording the job fails); `JobManager.start` records the job in `<output folder>/.jobs/<id>.json` before the call, runs it as its own task, and `duplicate_of` finds a running or recently finished job with the same fingerprint (window `duplicate_window_minutes`, default 10). Records are read once per server; a record still "running" that this server does not run is `interrupted`. Finished jobs are forgotten after 24 hours; running ones never. `JobManager.report` is every status tool's reply: running, failed, interrupted and unknown are worded once, from the server's `StatusWording` (noun, plural, polling interval); the server's `completed` callback gives what a finished job returns. `AppContext.jobs` is lazy. Tests set `ctx.jobs.clock` and call `await ctx.jobs.settle()`.
- **image server** (`image/`): `ImageGenerator`, `ImageEditor`, `StabilityEditor` are plain classes built from the context; `server.py` only wires them to tools. `generate_image` and `edit_image` do not return images: each has `prepare` (validation, model resolution, reading inputs, vendor capability checks: errors surface in the call itself) that returns a `Plan`, and the tool answers at once with a job id; `check_generation_status` returns the images. `generate`/`edit` still run prepare and the plan in one go (used by tests and by anything that wants the result directly). Behaviour branches on the vendor:
  - **Masks** use one convention, white = edit (`masks.py` `Mask`), converted per vendor. OpenAI wants transparent = edit; Stability takes it as-is. Gemini has no mask parameter, so the editor shows Gemini the mask and then pastes the result back with `Mask.composite`, leaving pixels outside the mask unchanged.
  - **Stability** gets one image per request and does not implement `n` in LiteLLM, so the code loops.
  - **`stability_edit`** maps operations to `stability/<operation>` model strings and is only registered when a Stability key is available. `style`, `style-transfer`, `replace-background-and-relight` and `creative` upscale are deliberately excluded (LiteLLM routing bugs or async APIs).
- **audio server** (`audio/`, design in `docs/adr/0005-...` and `.scratch/audio/spec.md`): `Transcriber` and `Listener` are plain classes built from the context; `server.py` only wires them to the tools `transcribe_audio` and `listen_audio` (purposes `transcribe` and `listen`) and `check_audio_status`.
  - **Jobs** (ADR 0010): `transcribe_audio` and `listen_audio` answer at once with a job id. `Transcriber.plan` does everything that can fail in the call (model, output folder writable via `OutputManager.check_writable`, download, ffmpeg checks, the SHA-256 of the recording for the fingerprint, with `start`/`end` as seconds) and returns a `Plan` whose `run` compresses, splits, transcribes and saves `transcript-*.txt`; `Plan.discard` deletes the download when `JobManager.begin` finds the same request already has a job. `transcribe()` is check-then-run and returns the text. `listen_audio` uses `MediaQuestion.plan` (the duration cap fails in the call; the answer is saved as `answer-*.txt`). `check_audio_status` reads the text back from the saved file. The window is `duplicate_window_minutes` in `[audio]`.
  - **`prepare.py`** is shared and comes in two halves: `open_recording` resolves the input and validates it with ffmpeg (readable, has audio, sane `start`/`end`, optional duration cap) and returns a `Recording` that keeps a download until `close()`; `compressed` converts it to mono 16 kHz 32 kbps mp3 and deletes that file on exit. Everything that can fail on the input fails before any model call.
  - **`limits.py`** is the one table of vendor limits (transcription request size and duration, with a shorter duration when word times are asked for, inline size, duration cap, Files API). An unlisted vendor or an unset limit means unknown: nothing is split or refused for it.
  - **Transcription** splits only when the compressed file is over the vendor's size limit. `planner.py` (`plan_chunks`, pure) picks each cut in the middle of the longest silence near the target length (never at a silence's edge, which loses the word before it); `audio/ffmpeg_ops.py` (`detect_silences`, `split_at`) does the work. A chunk the vendor rejects is marked in place in the transcript, never dropped; auth and model-not-found errors abort. A rate limit is waited out (`RateLimitError.retry_after` is parsed from the `Retry-After` header or "retry in 51s" in the message, capped at 2 minutes, up to 5 resends of the same chunk); a chunk that stays limited is marked and the chunks after it are marked "not sent", while the finished text is kept (it is an error only when nothing finished).
  - **Listening** never splits. `Listener` is a `MediaQuestion` (ADR 0009). Gemini has no duration cap of its own (the provider's `ContextTooLongError` gets the two ways forward appended, as in video); a vendor with a fixed cap fails in the tool call (no job is created) with the same two ways forward. The answer is saved as `answer-*.txt`.
  - **Timestamps** (`timestamps.py`): `[hh:mm:ss]`, rounded to the second, relative to the original recording. Vendors are asked differently (`verbose_json` for OpenAI-style, `timestamp_granularities=["word"]` for Gemini); word times are grouped into lines at pauses over 0.8 s or after 10 s. Times a model cites in a `listen_audio` answer are shifted by `start` (`core/timing.py` `cite_request` is the shared, tested wording of the request; an answer with no marks is returned with a note, never dropped).
- **video server** (`video/`, design in `.scratch/video/spec.md`): plain classes built from the context; `server.py` only wires them to `watch_video` (purpose `watch`), `extract_frames` and `video_info` (these two call no model and need no `watch_model`). There is one route: the video itself goes to a model that reads video, and a model that only reads images is not used by `watch_video`; the agent looks at frames itself with `extract_frames`.
  - **`prepare.py`**: `opened` resolves the input and checks it is a readable video (a URL that returns a web page fails with "download the video first"), `check_range` validates `start`/`end`, `prepared` cuts and re-encodes (720 px high, mono sound kept) only when a range is asked for or the file is over the inline limit; otherwise the original is sent. All before any model call.
  - **`limits.py`** is the one table of vendor limits (inline size, Files API, largest file, longest video per prompt). An unlisted vendor or an unset limit means unknown: nothing is refused. Gemini has no length cap on purpose (it varies with model and content); the provider's `ContextWindowExceededError` is classified as `ContextTooLongError` in `core/llm.py` and `MediaQuestion` adds the two ways forward to its words.
  - **`watcher.py`** never splits. `Watcher` is a `MediaQuestion` (ADR 0009); its `advice` names the two ways forward (`start`/`end`, or `extract_frames`). Timestamps use `core/timing.py` (`format_time`, `shift_cited_times`, `cite_request`, `move_cited_times`, shared with audio).
  - **`frames.py` / `sheets.py`**: every frame is saved, only `max_returned_frames` (a section field the server declares through `ServerSpec.fields` / `SectionField`, default 32) images are attached, picked evenly; `grid` combines 16 frames per labelled contact sheet. Times past the last frame are moved back onto it.
- **Tool signatures and annotations**: modules use `from __future__ import annotations`, and MCPServer resolves annotations against the module's globals. Types used in a tool signature must therefore be module-level (see `Operation` in `image/server.py`), not locals.

## Tests

- `tests/conftest.py` provides `FakeLiteLLM` (records calls; set `.response` / `.raises`) and `make_ctx(server=..., sections=..., **settings)` to build an `AppContext` around it (it configures `gen_model` and `edit_model` for the image server unless you pass `sections`), plus `png_bytes()` and `image_response()` helpers imported as `from conftest import ...`.
- `FakeLiteLLM` also has `.queue` (one result or exception per call, used before `.response`), `.transcriptions` and `.uploads` (the audio each call carried, kept because the caller deletes its files), plus `transcription_response()` and `completion_response()` helpers. `make_ctx(server=AudioServer.spec, ffmpeg=...)` builds the audio server with `listen_model` and `transcribe_model` set. `call_and_wait(server, tool, **args)` calls an audio tool, settles its job and returns the saved text (or the call's error or the job's failure) shaped like a tool result, so tests of the transcription or the answer itself need not poll; `transcribe_and_wait` and `listen_and_wait` name the tool. `tests/audio/conftest.py` generates recordings with lavfi (tone, silences) and checks what was sent with the real bundled ffmpeg; those tests carry the `ffmpeg` marker.
- Server tests use the in-memory `mcp.Client(server.mcp)`; `test_server_smoke.py` also starts a real stdio subprocess.
- `test_llm.py` checks that importing the servers does not load litellm and that a real litellm import writes nothing to stdout. Keep both true.

## Changelog

`CHANGELOG.md` follows [Keep a Changelog 1.0.0](https://keepachangelog.com/en/1.0.0/), in English.

- Record a change under `## [Unreleased]` in the commit that makes it, under one of `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`.
- Write for users, not from `git log`: what they will notice, not how it was done. Internal refactors and test-only fixes are left out. A change that breaks an upgrade says what the user must do.
- On release, rename `[Unreleased]` to `## [x.y.z] - YYYY-MM-DD` (the release date, ISO), open a new empty `[Unreleased]`, and update the compare links at the bottom.
- The GitHub Release body follows the earlier releases: a `## mymcps ... x.y.z (MCP Bundle)` title, what the bundles are and which file to download, `### Changes since <previous>` holding that version's changelog section unchanged (its headings one level down, wrapped lines joined, because a release renders every line break), then `### Known limits`.

## Commit messages

Format: `TYPE: SUBJECT`, then an optional body and an optional footer, each separated by a blank line. Chinese or English; this project writes them in Traditional Chinese. Only commit when the user asks.

- **Types** (capitalised): `Feat` new feature, `Modify` change to the requirements of an existing feature, `Fix` bug fix, `Docs` documentation only, `Style` formatting only, `Refactor` restructuring without changing logic, `Test` adding or refactoring tests, `Chore` build configuration, versions and other routine work, `Revert` undoing a commit (`revert: type(scope): subject (回覆版本：xxxx)`).
- **Subject**: at most 50 characters, imperative and brief, no full stop at the end; capitalise the first letter when it is English.
- **Body** (optional): say what changed and why, at most 72 characters per line.
- **Footer** (optional): issue references such as `Resolves: #123` (GitHub issue). An older issue that is still a local file is referenced by its path (`Resolves: .scratch/<feature>/issues/01-....md`).

### Suggesting commits

Whenever you finish an implementation (a spec, tickets, code, tests, docs), end your report with a suggested batch of commits. Show each commit's full message and file list on screen, then ask whether to commit. Do not commit before the user says yes; after a yes, run the commit yourself.

- **Batching**: split along what can stand alone, in dependency order. Typically: design docs (glossary, ADR, spec) first; shared or core support next; then independent pure modules; then the feature that uses them. Split by file, not by hunk: do not use `git add -p` to rebuild intermediate versions that were never tested. If several tickets share files, one commit for them is better than untested halves.
- **Ticket files** (status and ticked boxes) go in the commit that implements them, never earlier; tickets still open go with the design docs.
- **Each commit must pass `pytest` and `ruff check .` on its own.** Mention `git rebase --exec ".venv/Scripts/python -m pytest -q -x" <base>` as an optional way to check every commit once all are made.
- **Format of the suggestion**: a table of the batches (contents and why they are separate), then for each commit the list of files to add and the complete message in a fenced block, and a question asking whether to commit. Messages follow the format above and end with the attribution line from the system reminder. After a yes, write the message to a file in the scratchpad directory and run `git add <files> && git commit -F <message file>` (this avoids quoting and line-break mistakes in `-m`), then delete the file.
- Run `git status` first so the suggestion reflects what is actually uncommitted, and check that every changed file belongs to exactly one batch.

## Agent skills

### Issue tracker

**New issues go on GitHub Issues** (`ian5030560/myMCPs`, use `gh`), each with one feature label named like its `.scratch/<feature>/` folder (`mcpb`, `audio`, ...) and one triage label. Issues that already exist as files under `.scratch/<feature>/issues/` stay there and are not moved; never create new issue files. Specs and research stay in `.scratch/<feature>/spec.md` and `.scratch/research/`. `/wayfinder` maps stay local files until the first real use. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-label vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`, recorded as the `Status:` line of each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Manual testing

Checks that mocks cannot prove (real APIs, stdio, platforms) live in checklists under `docs/manual-testing/`, one per server, with stable `#N` item IDs. Read `docs/agents/manual-testing.md` before creating or changing one.
