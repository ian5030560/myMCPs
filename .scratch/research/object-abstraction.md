# Object abstraction in mymcps: what exists, and where it is weak

> Research date 2026-12-16, commit `50098bd` (main, clean tree). Read-only survey. Sources: the code under `src/mymcps/` and `tests/`, `CLAUDE.md`, `GLOSSARY.md`, `docs/adr/0001`–`0008`, `.scratch/audio/spec.md`, `.scratch/video/spec.md`, `docs/manual-testing/audio.md` / `video.md` and their run records, GitHub issue #18, and the installed libraries in `.venv/Lib/site-packages` (`mcp` 2.3.0, `litellm` 1.104.0, `pillow` 12.3.0). Vocabulary: module, interface, depth, seam, adapter, leverage, locality, as defined in `.claude/skills/codebase-design/SKILL.md` and `DEEPENING.md`. Every claim cites `path:line` or an ADR; anything not checked against a primary source is marked **unverified**.

## Answer

- **The shape is sound: one injection point, deep core modules, thin servers.** `AppContext` (`src/mymcps/core/context.py:18`) is a hand-written container; every server-side class takes it whole; `server.py` files only wire tools. The deepest modules are `SettingsLoader` (one `load()` over ~350 lines of layering and validation, `core/config.py:177-528`), `JobManager` (`core/jobs.py:65`), `Transcriber` (`audio/transcriber.py:56`) and `plan_chunks` (`audio/planner.py:24`).
- **The LiteLLM seam is sealed on the response side and open on the request side.** No LiteLLM response shape leaks past `core/llm.py` + `core/responses.py` (grep finds none), but the request vocabulary does: message parts (`{"type": "input_audio"...}`, `{"type": "file"...}`), `drop_params`, `response_format`, `timestamp_granularities` are built in `audio/listener.py:78,87`, `video/watcher.py:80`, `video/upload.py:38`, `audio/transcriber.py:204-206` and four image files, and pass through `**kw`.
- **Audio and video have the same "ask a model about one media file" flow written twice.** `Listener.listen` (`audio/listener.py:43-67`) and `Watcher.watch` (`video/watcher.py:30-55`) go through the same ten steps; "inline if small, else upload, always delete" is duplicated (`audio/listener.py:69-100` vs `video/watcher.py:57-81` + `video/upload.py:31-65`), as are the range check, the `VendorLimits` fields and the too-long advice. The video spec says delivery "follows the audio server's pattern" (`.scratch/video/spec.md:88`). The code was copied, not shared.
- **The copies have already drifted, in three ways that matter.** (1) Video polls an uploaded file until it is `active` and audio does not. (2) With a known inline limit and no Files API, audio refuses (`audio/listener.py:80-84`, test `tests/audio/test_listen_large_files.py:90`) while video sends inline anyway (`video/watcher.py:65-67`, test `tests/video/test_watch_large_files.py:118`). (3) Only video checks the Files API's largest file (`video/watcher.py:70`).
- **The audio polling gap is real in the code, but the one real run did not hit it.** LiteLLM's Gemini upload returns `status="uploaded"` without waiting (`litellm/llms/gemini/files/transformation.py:207`). Audio manual item #29 passed once, on 2026-11-07, with a 91-minute file (`docs/manual-testing/runs/audio-2026-11-07.md:44`). Video needed two polls, about 4 s (`runs/video-2026-11-28.md:39`). Whether Gemini audio files can stay in `PROCESSING` is **unverified**.
- **`Plan`/`JobManager` is in the core but has an image-shaped interface.** `Plan.run` returns `list[Path]` (`core/jobs.py:40`), `Job.paths` (`:61`), status reporting lives in `image/server.py:22-108`, and the core reads the image-declared field `duplicate_window_minutes` by name (`core/context.py:49`, declared at `image/server.py:40`). Issue #18 (long audio over the client's wait limit) points straight at reusing it.
- **Pillow is forced on audio by `core`.** `core/outputs.py:12` imports PIL at module top, `context.py:14` imports `outputs`, so importing `mymcps.audio.server` loads `PIL` (checked: `'PIL' in sys.modules` is `True`), although audio never touches `ctx.outputs` (grep). Pillow is also a base dependency (`pyproject.toml:18`), so a lazy import alone would not drop it from the audio bundle.
- **Vendor switching is consistent:** every behavioural branch reads `ResolvedModel.vendor` (`core/models.py:39-42`); the only string-prefix test is a table lookup (`core/llm.py:125`). But vendor knowledge is spread over 9 places in 7 files rather than one profile. Today that is acceptable locality, because each rule sits next to the feature it serves.
- **Patterns are mostly consistent, with naming collisions.** "prepare" means three things: a method that returns a `Plan` (`image/editor.py:34`), an async context manager (`audio/prepare.py:43`), and `prepared`/`opened` (`video/prepare.py:32,100`). Two error idioms coexist: `stability.py` raises bare `MediaToolError` for argument errors (`image/stability.py:78,86,89`) where the rest use `InputError`. There is some dead interface: `FFmpeg.cut`, `FFmpeg.split`, `MediaInput.to_data_url` have no caller in `src/`.
- **Highest-leverage move:** one core module that attaches a prepared media file to a chat request (inline / upload / wait until active / always delete) and owns the message-part shapes. It fixes the polling gap, forces a decision on the inline-vs-refuse drift, and moves request shapes toward `llm.py` as ADR 0003 intends. Next comes a generic job result, but only once #18 is designed.

## 1. Method

I read every module under `src/mymcps/` in full (core 13 modules, image 6, audio 7, video 8), `tests/conftest.py`, `tests/audio/conftest.py` and `tests/video/conftest.py`, and the large-file tests. I grepped for seam use (`monkeypatch.setattr`, `http_client_factory`, `jobs.clock`, `gate`) and for leaks (`choices`, `b64_json`, message-part literals, `vendor ==`). Library claims were checked in `.venv/Lib/site-packages`:

- MCP 2.3 turns any non-`ToolError` into `UnexpectedToolError`, whose message is only "Error executing tool <name>" (`mcp/server/mcpserver/tools/base.py:140-161`, `exceptions.py:61-67`). That is why every tool error must derive from `ToolError` (`core/errors.py:5,20`).
- Tool annotations are resolved with `inspect.signature(func, eval_str=True)` (`mcp/server/mcpserver/utilities/func_metadata.py:322`), which evaluates against the function's module globals. This backs the "module-level types" rule in `CLAUDE.md` (`image/server.py:15-16`).
- `mcp.server.mcpserver.Image` does not import PIL (`mcp/server/mcpserver/utilities/types.py:1-9`), and neither `mcp` nor `litellm` requires pillow (their `METADATA` `Requires-Dist`).
- LiteLLM's Gemini file mapping: `ACTIVE` maps to `processed`, `FAILED` to `error`, anything else to `uploaded` (`litellm/llms/gemini/files/transformation.py:290-295`). Create-file returns `uploaded` (`:207`). `core/responses.py:87-96` matches this.

## 2. Inventory

Depth is judged as leverage per unit of interface: what a caller must know (signature, invariants, errors, ordering) against what it gets.

### 2.1 Core

| Module | Interface (what a caller must know) | What it hides | Depth |
|---|---|---|---|
| `BaseMediaServer` `core/server.py:25` | set `spec`, `instructions`, `default_port`; implement `register_tools()`; `main()` | argparse, stdio/HTTP choice, config errors to stderr, `list_models`, purpose check thread (ADR 0008), LiteLLM client close in lifespan (`:38-44`) | **Deep** |
| `ServerSpec` / `Purpose` / `SectionField` `core/spec.py:18-84` | frozen values with name rules | validation, `field`/`command` derivation | Right-sized values |
| `SettingsLoader.load()` / `Settings` / `ServerSection` `core/config.py:86-528` | `load()` gives `Settings` or raises `ConfigError(problems)` | 3 layers, strict per-server schema built from the spec (`:151`), legacy names, `${NAME}` expansion, project-layer restrictions (ADR 0002) | **Deep**. Weak spot: `ServerSection.option(name, default)` (`:131-133`) is untyped, and each caller supplies its own default (`context.py:49-50`, `video/frames.py:104-105`) |
| `ModelRegistry` `core/models.py:65` | `resolve`, `resolve_model`, `has_key`, `key_configured`, `check_purposes`, `describe` (6) | alias/provider precedence (`:182-192`), key-variable rules, ability warnings | Medium-deep |
| `ResolvedModel` / `ResolvedProvider` `core/models.py:19-62` | `model`, `vendor`, `call_kwargs()`, `supports()` | provider merge of `extra` | Value object **with a hidden service reference** (`_llm`, `:37`): `abilities()` silently returns `None` when it is absent (`:55-56`) |
| `LLMClient` `core/llm.py:69` | 10 public methods, mostly one per LiteLLM function (`complete`, `generate_image`, `edit_image`, `transcribe`, `upload_file`, `file_state`, `delete_file`, `get_vendor`, `table_entry`, `aclose`), each taking `**kw` | lazy import with stdout redirected (`:75-90`), error translation (`:194-228`), retry-after parsing, image timeouts (`:62`), the Gemini "thought" prefix (`:143-144`), response conversion | Deep on errors and responses; **shallow on requests**: `**kw` and `messages` are LiteLLM's own vocabulary, so callers must know it (§4.2) |
| `core/responses.py` | `Transcription`, `Segment`, `Word`, `GeneratedImage`, `FileState`; `*_from` converters | object-or-dict access (`:50-51`) | Right-sized; the converters are used only by `llm.py` and tests |
| `InputResolver` / `MediaInput` `core/inputs.py:27-104` | `resolve(src)` gives an async CM; `read_bytes(src)` | URL download with a size cap, temp-file cleanup, MIME guess | **Deep**. `to_data_url` (`:48`) has no caller in `src/` |
| `OutputManager` `core/outputs.py:18` | `base_directory`, `validate`, `directory`, `save`, `thumbnail`, `image_result` (6) | folder policy (ADR 0001: writes stay inside), unique names | Two jobs in one module: folder policy (all servers) and image rendering with PIL (image and video only). See §4.1 |
| `FFmpeg` `core/ffmpeg.py:55` | `probe`, `extract_frames`, `extract_audio`, `cut`, `split`, `split_at`, `detect_silences`, `compress`, static `parse_timestamp` (9) | the binary, the work folder, stderr parsing (`failure_reason`, `:32`) | Adapter over a subprocess, wider than its use: `cut` and `split` are used only in `tests/core/test_ffmpeg.py:99,101`, and the `fps` mode of `extract_frames` only in tests. `parse_timestamp` is argument parsing, not ffmpeg (used by `core/timing.py:33`) |
| `JobManager` / `Plan` / `Job` `core/jobs.py:34-200` | `begin`/`start`, `get`, `duplicate_of`, `elapsed`, `settle`; `clock` | records written before the paid call, dedupe window, retention, "interrupted" across restarts, strong task refs (ADR 0006) | **Deep**, but image-shaped (§4.3) |
| `core/timing.py` | `format_time`, `parse_seconds`, `shift_cited_times`, `cite_request`, `move_cited_times` | the `[hh:mm:ss]` regex, range shifting, the no-marks note | Deep, and already shared by audio and video |
| `core/abilities.py` | `derive`, `Need`, four `Need` constants | "unknown is not incapable" (`:1-7`) | Right-sized |
| `core/errors.py` | hierarchy under `MediaToolError(ToolError)` | n/a | See §5.4 |

### 2.2 Image

| Module | Interface | Hides | Notes |
|---|---|---|---|
| `ImageGenerator` `image/generator.py:13` | `prepare(...) -> Plan`, `generate(...)` | Stability's n-loop (`:40-41`) | `generate` has no caller in `src/` (only in `tests/image/test_generator.py`) |
| `ImageEditor` `image/editor.py:21` | `prepare(...) -> Plan`, `edit(...)` | one path per vendor (`:53-60`), capability refusals before billing (`:63-78`), Gemini mask simulation (`:88-102`) | **Deep**. `edit` has no caller in `src/` |
| `StabilityEditor` `image/stability.py:58` | `available(ctx)`, `run(operation, ...)` with 13 keyword arguments | operation table (`:36-55`), argument rules | Wide interface by nature: it mirrors a wide tool. It does not use `Plan` (ADR 0006: "unchanged for now") |
| `ImageResultReader` `image/results.py:19` | `read`, `ext_of`, `save_bytes`, `save` | b64-or-URL, format sniffing | The only domain class that takes narrow dependencies (`inputs`, `outputs`) instead of `AppContext` (`:20`) |
| `Mask` `image/masks.py:16` | `load`, `to_openai_png`, `to_stability_png`, `to_visible_png`, `composite` | the "white = edit" convention and per-vendor conversion | **Deep** and pure; the model of a good small module |

### 2.3 Audio

| Module | Interface | Hides | Notes |
|---|---|---|---|
| `Transcriber.transcribe` `audio/transcriber.py:60` | one method, 6 arguments, returns text | chunking by size and duration, silence detection, rate-limit retries (`:122-134`), holes instead of drops (`:178-181`), per-vendor timing parameters (`:198-206`) | **Deepest server module** |
| `Listener.listen` `audio/listener.py:43` | one method, returns text | inline or upload, too-long advice, cited-time shift | Duplicates video (§3) |
| `prepare()` `audio/prepare.py:43` | async CM yielding `PreparedAudio(path, offset, duration, size)` | resolve, probe, range check, compression, cleanup | Deep. `RecordingTooLong`'s own message (`:28-30`) is never shown: the only caller that passes `max_seconds` rewords it (`listener.py:59-61`), and `transcriber.py:73` passes none |
| `plan_chunks` `audio/planner.py:24` | pure function | cut-placement rules | **Deep and pure** |
| `group_words` / `mark_segments` `audio/timestamps.py` | pure functions | CJK-aware joining | Right-sized |
| `limits.py` `audio/limits.py:16-46` | `VendorLimits`, `LIMITS`, `limits_for` | the vendor numbers | Module-global dict; tests replace it with `monkeypatch.setitem` (`tests/audio/test_listen_large_files.py:28`) |

### 2.4 Video

| Module | Interface | Hides | Notes |
|---|---|---|---|
| `Watcher.watch` `video/watcher.py:30` | one method | inline/upload, `max_bytes`, too-long advice | Duplicates audio (§3) |
| `uploaded()` `video/upload.py:31` | async CM yielding a message part | upload, poll until active (2 s, 5 min), delete | Deep, but video-only by placement and by type (`PreparedVideo`) |
| `opened` / `check_range` / `prepared` `video/prepare.py:32-133` | 2 async CMs + 1 function | the web-page URL hint, re-encode only when needed | Deep |
| `FrameExtractor.extract` `video/frames.py:43` | one method, 7 arguments | moments, last-frame clamp, bounded attachments, sheets | Deep |
| `VideoInfo.describe` `video/info.py:16` | one method | a `MediaInfo`-to-dict mapping | Shallow but cheap. Removing it would just move 10 lines into `server.py` |
| `sheets.py` | pure PIL functions | layout | Right-sized |

## 3. Duplication and missing abstractions between audio and video

### 3.1 The same flow, twice

Step by step, `Listener.listen` (`audio/listener.py:43-67`) and `Watcher.watch` (`video/watcher.py:30-55`) do the same thing:

| Step | audio | video |
|---|---|---|
| resolve purpose | `:45` `resolve("listen")` | `:32` `resolve("watch")` |
| refuse a known-incapable model | `:46-49` (CHAT, AUDIO_INPUT) | `:33-37` (CHAT, VIDEO_INPUT) |
| vendor limits | `:50` `limits_for` | `:38` `limits_for` |
| prepare the file (async CM) | `:53` `prepare(...)` | `:39` `prepared(...)` |
| cite request | `:55` `cite_request("recording")` | `:41` `cite_request("video")` |
| message part (async CM) | `:56` `_audio_part` | `:42` `_video_part` |
| one `complete` call, same message layout | `:57-58` | `:44-45` |
| provider too-long gets advice appended | `:62-63` | `:46-49` |
| empty answer is `ProviderError` | `:103-106` | `:51-52` |
| shift cited times | `:67` | `:55` |

What differs is data, not logic: purpose name, required ability, noun, advice text, how a file becomes an inline part, and whether to poll.

### 3.2 Range check: two copies

- `audio/prepare.py:53-67` does it inline: parse, clamp `end` to the duration, "at or past the end of the recording", "must be before".
- `video/prepare.py:53-63` `check_range`: the same five rules with "video" in the text.

Both use `core/timing.parse_seconds`. Only the noun differs. One test asserts the wording (`tests/audio/test_transcribe_audio.py:115`, "past the end"), and both manual checklists have an item for it (audio #7 `docs/manual-testing/audio.md:95`, video #7 `video.md:82`).

### 3.3 `VendorLimits`: two classes with three fields in common

- `audio/limits.py:17-23`: `transcribe_bytes`, `transcribe_seconds`, `timed_transcribe_seconds`, `inline_bytes`, `max_seconds`, `files_api`.
- `video/limits.py:16-20`: `inline_bytes`, `files_api`, `max_bytes`, `max_seconds`.

Shared: `inline_bytes`, `files_api`, `max_seconds` (same meaning: chat-request limits). Both `limits_for` functions are identical (`audio/limits.py:45-46`, `video/limits.py:37-38`). Each spec chose one table *per package* on purpose (`.scratch/audio/spec.md:84`, `.scratch/video/spec.md:91`: "like the audio package's"), so merging the tables would go against a spec decision. Extracting the shared part would not.

### 3.4 Inline or upload: two copies, already drifted

| | audio `_audio_part` `listener.py:69-89` | video `_video_part` `watcher.py:57-75` + `upload.py` |
|---|---|---|
| inline part | `{"type": "input_audio", "input_audio": {data, format: "mp3"}}` (`:78`) | `{"type": "file", "file": {"file_data": data-URL, "format"}}` (`:80`) |
| over the limit, no Files API | **refuses** with `InputError` (`:80-84`) | **sends inline anyway**, and the vendor's error is passed on (`:65-67`) |
| largest uploadable file | not checked (no field) | `max_bytes` check (`:70-73`) |
| upload | `_upload` (`:91-93`) | `uploaded` (`upload.py:34-35`) |
| wait until active | **no** | polls every 2 s for up to 300 s (`upload.py:43-57`) |
| delete, failure only logged | `_delete` (`:95-100`) | `_delete` (`upload.py:60-65`), same text with "audio" swapped for "video" |
| file part | `{"type": "file", "file": {"file_id", "format": "audio/mpeg"}}` (`:87`) | same shape (`upload.py:38`) |

The refuse-vs-inline difference is pinned by tests in opposite directions: `tests/audio/test_listen_large_files.py:90` (`test_a_vendor_without_a_files_api_refuses_oversized_audio`) and `tests/video/test_watch_large_files.py:118` (`..._gets_the_video_inline_whatever_its_size`). Neither spec decides this case outright. The audio spec covers only an *unknown* limit ("sent inline", `.scratch/audio/spec.md:79`). The video spec says a vendor without a Files API "gets the file inline whatever its size" (`.scratch/video/spec.md:88`) *and* that this "follows the audio server's pattern" (same line), which it does not. Today the audio branch is unreachable with the shipped table: Gemini has `files_api=True`, and OpenAI has no `inline_bytes` (`audio/limits.py:37-42`). So the drift is latent, not live.

### 3.5 Waiting for `active`: a real gap, not yet observed

- Code: audio goes straight from upload to `complete` (`listener.py:85-87`). LiteLLM's Gemini create-file returns `status="uploaded"` and does not wait (`litellm/llms/gemini/files/transformation.py:207`).
- The checklist expects the question: audio #29 is "Is the uploaded file ready", and it asks for a ticket to add polling if a `PROCESSING`/not-`ACTIVE` error appears (`docs/manual-testing/audio.md:149`).
- Records: #29 passed once, on 2026-11-07, with a 91-minute file of 21.9 MB and no PROCESSING error (`runs/audio-2026-11-07.md:10,44`). Every later run skipped it (`audio-2026-11-08.md:46` through `audio-2026-12-16.md:42`). For video, #26 recorded "2 polls, 4 s" before the file was usable (`runs/video-2026-11-28.md:39`).
- Verdict: a behaviour gap in the code, with one passing sample. A larger audio upload, or a slower day at the vendor, could fail where video would wait. Whether Gemini puts audio files through a `PROCESSING` state is **unverified**: I did not read Gemini's documentation for this survey. Adding the poll costs one `afile_retrieve` call when the file is already active.

### 3.6 Too-long advice: three texts

- `audio/listener.py:27-32` `_TOO_LONG` repeats `_TOO_LONG_ADVICE` (`:33-36`) word for word inside itself.
- `audio/prepare.py:24-32` `RecordingTooLong` carries a third message that is never shown (§2.3).
- `video/prepare.py:68-88` has `TOO_LONG_ADVICE`, `VideoTooLong` and `_length` (hours/minutes/seconds), while audio always formats hours.

ADR 0005 ("Consequences") fixes the *content* of the audio advice (two ways forward). It does not fix where the text lives.

## 4. Coupling and leaks

### 4.1 Pillow on audio, through `core/outputs.py`

- `core/outputs.py:12` `from PIL import Image as PILImage`. It is used only by `thumbnail` (`:67-76`), and through it by `image_result`.
- `core/context.py:14` imports `OutputManager` at top. So every server imports PIL; checked with `.venv\Scripts\python -c "import mymcps.audio.server"`, after which `PIL` is in `sys.modules` (and `litellm` and `imageio_ffmpeg` are not).
- Audio never uses `ctx.outputs`: grep finds `.outputs` only in `image/` and `video/frames.py`.
- Pillow is a base dependency (`pyproject.toml:18`), not an `image`/`video` extra (`:23-26`). `bundle/build.py:172-196` installs "the project's own dependencies plus its extra named after the server", so the audio bundle installs pillow. I infer this from the build logic and did not open a built lock (**unverified** in an actual `.mcpb`).
- This is not an ADR violation (ADR 0004 is about config and names), but it is the same kind of coupling `AppContext.ffmpeg` was made lazy to avoid (`context.py:53-56`, "so the image server does not need imageio-ffmpeg").

### 4.2 The LiteLLM seam: sealed for responses, open for requests

- **Responses:** sealed. All conversion is in `core/responses.py:54-96`, called only from `core/llm.py:140-185`. A grep for `choices`, `b64_json`, `status_details` outside `responses.py` finds nothing. Even the image code names results `response` but receives `list[GeneratedImage]` (`image/editor.py:85`).
- **Requests:** callers build LiteLLM's (OpenAI-style) request vocabulary themselves:
  - message parts: `audio/listener.py:57-58,78,87`, `video/watcher.py:44-45,80`, `video/upload.py:38`;
  - pass-through keywords: `drop_params` (`image/editor.py:106,115`, `image/generator.py:38`, `image/stability.py:95`), `response_format` / `timestamp_granularities` (`audio/transcriber.py:204-206`), `mask` / `n` / `size`.
- Effect: ADR 0003's "LiteLLM is imported in exactly one place" holds for the *import*. But the knowledge of LiteLLM's request formats is in eight modules, and `FakeLiteLLM` tests assert those exact shapes (e.g. `tests/audio/test_listen_large_files.py:44-47`). A LiteLLM change to how files are referenced would touch audio, video and their tests. Whether to seal this side is a judgement call: `**kw` is also what lets a model's `extra` settings through (ADR 0006 "Decisions"). It is not a defect, but it makes the seam leakier than the docs suggest.
- Vendor-specific behaviour inside `llm.py`: the Gemini "thought" strip (`core/llm.py:143-144,231-235`) is response cleanup, which is the right place for it.

### 4.3 Jobs: in the core, shaped like image

- `Plan.run: Callable[[], Awaitable[list[Path]]]` (`core/jobs.py:40`), `Job.paths: list[str]` (`:61`), and `_run` stores paths (`:135`). A transcript or an answer is text, not paths.
- The reporting side (`completed` with previews, `failed`, `interrupted` texts, "unknown") is in `image/server.py:78-108`, and `_begin` (`:22-31`) has "generate_image" in its advice.
- `AppContext.jobs` reads `option("duplicate_window_minutes")` (`core/context.py:49`), a field only the image server declares (`image/server.py:40`). ADR 0004 says the core contains "no server names or per-server special cases". This is not a server name, but it is a core read of one server's field. It works for other servers only because `option` returns `None` for an undeclared field.
- ADR 0006 "Consequences" says that "the job manager is in the core so they [stability, video, audio] can use it". Issue #18 is open and asks for exactly that for long audio (91 minutes: about 176 s to transcribe without times, 430 s with times; clients give up after about 60–140 s). Today there is one adapter (image), so by the "one adapter = hypothetical seam" rule, generalising before #18 is designed would be speculative.

### 4.4 Vendor branching

Every behaviour switch reads `ResolvedModel.vendor` (`core/models.py:39-42`); there are no string-prefix tests on model names, except table normalisation (`core/llm.py:125`). The places:

- `core/abilities.py:41` (Gemini chat models read video)
- `core/llm.py:143` (thought prefix), `:221` (key hint)
- `image/editor.py:54,56,65,75` (paths per vendor; a mask-capable allow-list `("gemini", "openai", "azure")`)
- `image/generator.py:41` (Stability n-loop)
- `audio/transcriber.py:204` (timing parameters)
- `audio/limits.py:37-42`, `video/limits.py:32-34`

Each rule sits next to its feature, so a single "vendor profile" object would cut locality rather than add it. The one place where the rules are hard to see together is image editing, and there `_check_supported` (`image/editor.py:63-78`) already gathers them before billing.

### 4.5 `AppContext` is used as a service locator

Every domain class takes the whole context (`Transcriber`, `Listener`, `Watcher`, `FrameExtractor`, `VideoInfo`, `ImageGenerator`, `ImageEditor`, `StabilityEditor`) and reaches through it (`self._ctx.settings.section(self._ctx.server.name).option(...)`, `video/frames.py:104`). The only exception is `ImageResultReader(inputs, outputs)` (`image/results.py:20`). Within one package this is cheap and keeps `make_ctx` as the single test entry point, so it is a trade-off, not a defect. Its cost is that a class's real dependencies are visible only by reading its body.

## 5. Consistency of patterns

### 5.1 Plain classes vs module functions

The rule in practice: a stateful or context-bound job is a class with `__init__(ctx)` and one public method; pure logic is module functions (`plan_chunks`, `group_words`, `sheets.*`, `timing.*`, `Mask` being a pure class). The classes keep no state beyond `_ctx` (and the image classes' `_reader`), so they are partially applied functions. This is consistent across all three servers.

### 5.2 The word "prepare"

| Name | Kind | Yields / returns |
|---|---|---|
| `ImageGenerator.prepare` `image/generator.py:25` | sync method | `Plan` |
| `ImageEditor.prepare` `image/editor.py:34` | async method | `Plan` |
| `audio.prepare.prepare` `audio/prepare.py:43` | async CM function | `PreparedAudio` |
| `video.prepare.opened` / `prepared` `video/prepare.py:32,100` | async CM functions | `OpenedVideo`, `PreparedVideo` |

The audio/video CMs share one idea: check everything before paying, and clean temporary files on exit. Image's `prepare` shares the first half, while "before paying" becomes a `Plan` instead of a scope. `PreparedAudio` (`path, offset, duration, size`) and `PreparedVideo` (`path, mime, size, offset, duration`) are the same value except for `mime`; audio's mime is the constant `audio/mpeg` (`audio/listener.py:26`).

### 5.3 Async context managers for cleanup

This is used well and uniformly. `MediaInput` (`core/inputs.py:34-43`), `audio.prepare`, `video.opened`/`prepared`, `video.upload.uploaded`, and `Listener._audio_part` all guarantee cleanup "also after errors", and tests check the work folder is empty (`tests/audio/conftest.py:17-19`, `tests/video/conftest.py:18-21`). The transcriber's chunk files are cleaned with an explicit `try/finally` instead (`audio/transcriber.py:78-84`), which is fine.

### 5.4 Errors

- The hierarchy is sound and necessary: anything that is not a `ToolError` reaches the agent only as "Error executing tool <name>" (§1).
- Inconsistencies:
  - `image/stability.py:78,86,89` raises bare `MediaToolError` for bad arguments, where every other module uses `InputError`.
  - The server-specific `RecordingTooLong` and `VideoTooLong` subclass `InputError` in their packages (fine), but `RecordingTooLong` has `seconds`/`limit` attributes that exist only to be reworded.
  - `ConfigError` is correctly outside `ToolError` (`core/errors.py:8-17`).
- An `OSError` from `OutputManager.save` (`core/outputs.py:59-65`; for example a full disk) is not translated, so it would surface as the opaque `UnexpectedToolError`. Inside a job it is caught and stored as text (`core/jobs.py:137-140`). Low impact.

### 5.5 `Plan` / `JobManager` used only by image

As designed (ADR 0006). `stability_edit` still returns synchronously (`image/server.py:152-164`), as the ADR says.

## 6. Seams and injection, and which ones tests use

| Seam | Kind (DEEPENING.md category) | Adapters | Used by tests |
|---|---|---|---|
| `LLMClient(module=...)` `core/llm.py:70-73` | true external (mock) | real `litellm`; `FakeLiteLLM` (`tests/conftest.py:19-95`) | Everywhere, through `make_ctx` (`tests/conftest.py:156-179`). Note the fake sits *below* `LLMClient`, so tests also exercise error translation and response conversion: a good choice that keeps `LLMClient` inside the test surface |
| `AppContext(..., ffmpeg=)` `core/context.py:28-29` | local-substitutable | the real bundled binary; no fake exists (grep: no `FakeFFmpeg`) | Audio/video tests pass a real `FFmpeg` with its own work folder (`tests/audio/conftest.py:11-13`) and generate media with lavfi. One test patches a method (`tests/audio/test_listen_large_files.py:129`) |
| `InputResolver(http_client_factory=)` `core/inputs.py:53-56` | true external | `httpx.AsyncClient`; `httpx.MockTransport` | Video only (`tests/video/conftest.py:93`) |
| `JobManager.clock`, `FakeLiteLLM.gate` | in-process | | Image jobs tests (10 hits) |
| `ModelRegistry(environ=)` `core/models.py:68` | in-process | | `make_ctx(environ=...)` |
| `SettingsLoader(environ=, known_servers=)` `core/config.py:187-190` | in-process | | config tests |
| module-global `LIMITS` dicts | in-process | | `monkeypatch.setitem` (`tests/audio/test_listen_large_files.py:28`, `tests/video/test_watch_large_files.py:46`, `tests/audio/conftest.py:95`) |
| module-level `_pause` functions (`audio/transcriber.py:44`, `video/upload.py:26`) and `ACTIVE_TIMEOUT` | in-process | | `monkeypatch.setattr` (`tests/audio/test_chunked_transcription.py:222`, `tests/video/test_watch_large_files.py:39,89`) |
| `AppContext.create` vs the constructor | DI point | | Tests always use the constructor; one test patches `mymcps.core.context.LLMClient` (`tests/core/test_purpose_check.py:56`) |

Test surface. Audio and video tests go through the MCP interface only: they use `mcp.Client(server.mcp)` and never build `Transcriber`/`Listener`/`Watcher` or call `prepare`/`check_range` directly (grep: zero hits). That is the "interface is the test surface" rule, and it means §3's refactors would need **no audio/video test rewrites**, except where a test asserts the exact LiteLLM call sequence. Image tests mix tool-level tests (`tests/image/test_server.py`, `test_jobs.py`) with class-level tests through `generate`/`edit`, which exist only for them (§2.2).

## 7. Candidate improvements, ranked by leverage

Each candidate lists what moves where, what it buys, the cost (tests and manual checklist items to re-run), the risk, and the ADR or spec decision it touches.

### 7.1 One core module for "a media file in a chat request" (highest leverage)

- **Move.** A new `core/attach.py` (name open) with an async CM along the lines of `attached(ctx, model, file: path+mime+size, limits: inline_bytes/files_api/max_bytes) -> message part`. It owns: the inline-or-upload decision, the `max_bytes` check, upload, wait until `active` (moved from `video/upload.py:43-57`), and delete-and-log. The *shapes* of message parts (inline audio, inline file, file reference) move into `LLMClient` as small builders, or into `responses.py`'s request-side twin, so they sit with ADR 0003's single LiteLLM module. `Listener._audio_part/_upload/_delete` and `Watcher._video_part` + `video/upload.py` shrink to calls. Optionally, the whole flow of §3.1 becomes one function parameterised by purpose, ability, noun and advice.
- **Buys.** It closes the audio polling gap (§3.5) by construction, and forces one decision on refuse-vs-inline (§3.4). Audio gains the `max_bytes` check. The next server that sends a file to a chat model, and the next Files API fix, cost one place. Request-shape knowledge leaves the server packages (§4.2).
- **Cost.** Tests: `tests/audio/test_listen_large_files.py` (the `names(...) ==` sequences at `:40,57,74,81,87` gain an `afile_retrieve`, and `FakeLiteLLM`'s default `{"ok": ...}` maps to `processing`, so queued tests need an `ACTIVE` state as video's do, `tests/video/test_watch_large_files.py:27-29`). `tests/video/test_watch_large_files.py` should pass unchanged if the shapes are kept. Manual: audio #29–#32 (`docs/manual-testing/audio.md:149-152`), #33; video #25, #26, #29 (`video.md:115-119`). These need a Gemini key and are billed.
- **Risk.** Low to medium. The behaviour change is in the refuse-vs-inline case, which no shipped vendor reaches today.
- **Touches.** `.scratch/video/spec.md:88-89` (and audio spec `:77,79`): the case "known inline limit, no Files API" must be decided and written into one spec. It is consistent with ADR 0005 (listening never splits) and strengthens ADR 0003.

### 7.2 Generic jobs, only together with issue #18

- **Move.** `Plan[T]` with a result type, or a `Plan` that returns a small result value (paths and/or text); `Job` stores that value. Status texts become a core function taking a per-tool "how to show a completed result" callback (image: `image_result`; audio: the text). `duplicate_window_minutes` becomes a field the core declares for any server that starts jobs, or a `ServerSpec` flag, instead of a name read in `context.py:49`.
- **Buys.** Audio (and possibly `watch_video`) can answer within the client's wait limit. The dedupe guards against paying twice (#18 acceptance criteria). It also removes the core's read of an image field (§4.3).
- **Cost.** `tests/image/test_jobs.py` (319 lines) must keep passing, and the record format on disk changes (ADR 0006 records are JSON: old records need a reader, or acceptance that they read as unreadable or `interrupted`). Manual: the image job items in `docs/manual-testing/image.md` (**unverified** which IDs; not opened for this survey), plus new audio items.
- **Risk.** Medium. Until #18's design is grilled (the issue says so), this is a one-adapter seam, so do it with #18, not before.
- **Touches.** ADR 0006 (the job record format; "a reply while running or failed carries no images"), ADR 0004 (no per-server special cases in core), ADR 0005 (audio jobs must still never split listening).

### 7.3 Shared range check and duration wording

- **Move.** `core/timing.py` gains `check_range(duration, start, end, noun) -> (first, last)`. `audio/prepare.py:53-67` and `video/prepare.py:53-63` call it. Optionally add a `too_long(seconds, limit, advice)` formatter with video's `_length` (`video/prepare.py:83-88`), and drop `RecordingTooLong`'s unused message.
- **Buys.** Small. One place for the five range rules, and identical error wording across tools.
- **Cost.** `tests/audio/test_transcribe_audio.py:115` and the video range tests (wording only). Manual audio #7 and video #7 (free, no key).
- **Risk.** Low. **Touches.** Nothing in ADRs. ADR 0005 fixes the advice content, which stays.

### 7.4 Take pillow off the audio server

- **Move.** Import PIL inside `OutputManager.thumbnail`, or move `thumbnail`/`image_result` into a small image-results module that image and video import. Move `pillow` from base dependencies to the `image` and `video` extras (`pyproject.toml:18,23-25`), regenerate `requirements.txt` as `CLAUDE.md` describes, and have a missing PIL raise `MissingExtraError` as ffmpeg does (`core/ffmpeg.py:63-66`).
- **Buys.** A smaller audio bundle and faster audio import. It also makes "each server pays only for what it uses" (ADR 0004's spirit, and `context.py:55`'s stated intent) true for images too.
- **Cost.** Bundle builds for image and audio (`python bundle/build.py <name> --pack`), the wheel check (ADR 0007's `check_wheels`), audio bundle items #38–#50, the image bundle items, and `tests/bundle/*`. A test like `test_importing_servers_does_not_load_litellm` (`tests/core/test_llm.py:164`) could be extended to PIL for audio.
- **Risk.** Medium-low: a user who installs `mymcps` without extras gets an image server that fails at first thumbnail instead of at install. **Touches.** ADR 0003's pinning procedure (requirements regeneration) and ADR 0007 (bundle lock), procedurally only.

### 7.5 Share the common part of `VendorLimits`, keep two tables

- **Move.** A core `ChatFileLimits(inline_bytes, files_api, max_bytes, max_seconds)` that both packages' `VendorLimits` embed or extend; `limits_for` becomes one generic helper. The tables stay in their packages.
- **Buys.** This is the type 7.1 needs. On its own it buys little.
- **Cost / risk.** Low. Tests that `setitem` the tables (`tests/audio/test_listen_large_files.py:28,92,102`, `tests/video/test_watch_large_files.py:46`) change constructors. **Touches.** Audio spec `:84` and video spec `:91` ("one table in the video package"), which this respects.

### 7.6 Small cleanups (low leverage, near-zero risk)

- Drop or justify the dead interface: `FFmpeg.cut`, `FFmpeg.split`, the `fps` branch of `extract_frames` (`core/ffmpeg.py:148-154,164-170`), and `MediaInput.to_data_url` (`core/inputs.py:48`). Each removal also removes a line of `tests/core/test_ffmpeg.py`/`test_inputs.py`.
- Move `parse_timestamp` from `FFmpeg` into `core/timing.py`, so argument parsing does not live on the subprocess adapter (`core/timing.py:13,33`).
- Use `InputError` for stability argument errors (`image/stability.py:78,86,89`).
- Collapse `_TOO_LONG`/`_TOO_LONG_ADVICE` in `audio/listener.py:27-36` (this falls out of 7.3).
- Give `ServerSection.option` typed access with declared defaults on `SectionField` (`core/spec.py:37-54` currently says the server supplies the default "where it reads the value"). That is a deliberate choice, so only change it together with 7.2.

### Not recommended

- **One vendor-profile object** gathering all `vendor ==` branches (§4.4): it would cut locality, and there is no second consumer.
- **Merging the audio and video limit tables:** it contradicts both specs (§3.3) for no gain beyond 7.5.
- **A fake `FFmpeg`:** the real binary plus lavfi media is the local stand-in, and it catches real format problems (`tests/audio/conftest.py:1`). One adapter is enough here.

## 8. Not verified

- Whether a Gemini *audio* upload can stay in `PROCESSING` long enough to fail a question asked at once. Only one real run exists, and it passed (`runs/audio-2026-11-07.md:44`). Gemini's documentation was not read for this survey.
- Whether the built audio `.mcpb` lock actually contains pillow. This is inferred from `pyproject.toml:18` and `bundle/build.py:172-196`; no lock was built.
- Which `docs/manual-testing/image.md` item IDs cover jobs (7.2). The file was not opened.
- Import-time cost of PIL for the audio server: not measured.
