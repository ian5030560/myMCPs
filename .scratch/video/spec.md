Status: ready-for-agent

# Video server: watch, extract frames, inspect

> Update (2026-11-29): the roughly 3 hour length limit for Gemini written below was disproved by a real run and is no longer in the code: the provider decides, and its error gets two ways forward appended. See [video-manual-findings 02](../video-manual-findings/issues/02-three-hour-limit-too-high.md).

## Problem Statement

The `video` server is a shell: it declares one purpose (`watch`) and exposes only `list_models`. An agent that is handed a video (a screen recording, a lecture, a clip, a security camera export) cannot get anything out of it through mymcps. Three jobs are missing, and they are different:

- **Understanding the video as a video.** The agent wants to ask a question that needs motion and sound (what happens, who says what, when something appears). Only some models can take a video file, and the agent cannot do this alone.
- **Looking at the picture itself.** An agent that can read images wants to see a handful of frames, at chosen moments, without a second model's paraphrase in between.
- **Knowing what it is dealing with.** Before asking anything, the agent wants to know how long the video is, how big, and whether it has sound, so it can pick a range instead of guessing.

Real videos run into limits the agent should not have to know about: Gemini takes about 20 MB inline, up to 2 GB per file through its Files API, and roughly 3 hours per prompt at the default resolution; a file uploaded to the Files API cannot be used until the vendor has finished processing it; raw videos are far bigger than any inline limit. Naive solutions fail in known ways: splitting a video to answer one question breaks answers that span the split, sending hundreds of frames to an agent can break the whole conversation (every image stays in its history and is re-sent on every turn, and the API refuses more than a fixed number of images per request), and a model that cannot read video fails with a vendor-specific message the agent cannot interpret.

## Solution

Three tools on the `video` server, plus the existing `list_models`.

- **`watch_video`** answers a free-text question about a video by giving the whole video to a model that can read video. It never splits; when a video is too long it fails with an error that tells the agent how to proceed on its own. This is the part an agent cannot do for itself: the model hears the sound and follows motion.
- **`extract_frames`** takes frames from a video and gives them to the agent to look at directly. It calls no model. Every frame is saved; only a bounded number of images is attached to the answer, and the rest are listed with their times and paths.
- **`video_info`** reports what a video is: length, size, resolution, frame rate, codec and whether it has sound. It calls no model.

`extract_frames` and `video_info` need no model setting and work on a server with nothing configured. `watch_video` needs `watch_model`. A model that only reads images is not used by `watch_video`: the agent looks at frames itself through `extract_frames`.

Videos are accepted as local paths or http(s) URLs. Times are written `[hh:mm:ss]`, relative to the original video, as in the audio server.

## User Stories

1. As an agent, I want `watch_video` to answer a question about a video, so that I can learn what happens in it without watching it myself.
2. As an agent, I want the model to hear the sound of the video, so that questions about speech, music and noise are answered too.
3. As an agent, I want to pass `start` and `end`, so that I can ask about one part of a long video.
4. As an agent, I want the times a model mentions in its answer to be relative to the whole video even when I passed `start`, so that I can use them with the same `start`/`end` arguments again.
5. As an agent, I want to pass `timestamps`, so that the model marks the moments it talks about as `[hh:mm:ss]`.
6. As an agent, I want a clear error when `timestamps` was asked for and the answer has no times, so that I do not mistake an untimed answer for a timed one.
7. As an agent, I want an answer I did not ask times for to be left exactly as the model wrote it, so that nothing I did not request is rewritten.
8. As an agent, I want to give a local path or an http(s) URL, so that I do not have to download a video myself.
9. As an agent, I want a URL that is a web page rather than a video (such as a YouTube watch page) to fail clearly, so that I know to download the video first instead of getting an answer about a web page.
10. As an agent, I want a large video to be sent without my doing anything, so that I never have to know the vendor's size limits.
11. As an agent, I want a video that is already small enough and not trimmed to be sent as it is, so that a long video is not re-encoded for nothing.
12. As an agent, I want a trimmed or oversized video to be re-encoded at a lower resolution with its sound kept, so that it fits one request and the model still hears it.
13. As an agent, I want a video too long for one request to fail with two ways forward (look at a part with `start`/`end`, or look at frames with `extract_frames`), so that I can continue without asking the user.
14. As an agent, I want the tool never to split a video and stitch answers together, so that an answer that spans the split is not silently wrong.
15. As an agent, I want an input with no video stream, an unreadable file, or a `start` after the end to fail before any model is called, so that I do not pay for a call that cannot work.
16. As an agent, I want a model that is known not to read video to fail at once with a message that names `extract_frames` and the setting to change, so that I know what to do instead of reading a vendor error.
17. As an agent, I want a model whose abilities are unknown to be tried anyway, so that self-hosted and brand-new models work.
18. As an agent, I want a rate limit to be reported as such, with the wait the vendor asked for, so that I can decide whether to retry.
19. As an agent, I want `extract_frames` to take frames at times I choose, so that I can look at exactly the moments I care about.
20. As an agent, I want `extract_frames` to take a number of frames spread evenly over a range, so that I get an overview without computing times.
21. As an agent, I want giving both "times" and "count" to be an error and giving neither to mean eight evenly spread frames, so that a call is never ambiguous.
22. As an agent, I want each returned frame preceded by its `[hh:mm:ss]` time, so that I know when in the video I am looking.
23. As an agent, I want every frame saved to the output folder with its path in the answer, so that I can open any frame again, also the ones not attached.
24. As an agent, I want the number of attached images to be bounded, so that one call cannot make my conversation unusable.
25. As an agent, I want frames beyond that bound listed with their time and path and a note saying how many were not attached, so that I know they exist and can open them.
26. As an agent, I want to ask for a contact sheet (a grid), so that many moments fit in few images, each cell labelled with its time.
27. As an agent, I want to choose how large frames are, so that I can trade detail against size.
28. As an agent, I want `video_info` to tell me the duration, size, resolution, frame rate, codec and whether the video has sound, so that I can plan `start` and `end` before any model call.
29. As an agent, I want `video_info` and `extract_frames` to work without any model configured, so that I can still look at videos on a bare setup.
30. As a user, I want to set `watch_model` once in the video section, so that every question goes to the model I chose.
31. As a user, I want to pass a `model` argument for one question, so that I can try another model without editing the configuration.
32. As a user, I want a warning shortly after startup when `watch_model` is a model that is known not to read video, so that I find the mistake without startup being delayed.
33. As a user, I want the number of images `extract_frames` attaches to be configurable, so that a client with more room can see more.
34. As a user, I want `list_models` to show the abilities derived for each configured model, including whether it reads video, so that I can see what the server will do.
35. As a user, I want uploaded files to be deleted from the vendor after use, also when the question failed, so that videos do not stay on a vendor's servers.
36. As a user, I want temporary files made while preparing a video to be deleted, so that my disk does not fill up.
37. As a user, I want nothing printed to stdout by the server, so that the stdio transport is not corrupted.
38. As a maintainer, I want the vendor's limits in one table, so that a change in a vendor's limits is one edit.
39. As a maintainer, I want a vendor that is not in the table to be sent the video inline with no refusal, so that new vendors are not blocked by guesses.
40. As a maintainer, I want the shared time helpers of the audio server reused, so that audio and video format and shift times identically.
41. As a maintainer, I want a manual test checklist for what mocks cannot prove (real Gemini, the Files API wait, how a client shows many images), so that releases can be checked by hand.

## Implementation Decisions

**Tools and configuration**

- The server keeps its one purpose, `watch`, configured as `watch_model` in the `[video]` section. `extract_frames` and `video_info` use no purpose. A server with a purpose but no model configured still starts; only `watch_video` fails, naming the field, as in the other servers.
- The server gains one section field of its own, the maximum number of images `extract_frames` attaches, with a default of 32. It is a behaviour setting of the server, not a model ability, so it does not conflict with the rule that model abilities are never declared.
- The need attached to the `watch` purpose changes from "a chat model that reads video or images" to "a chat model that reads video". The startup check stays a warning, issued only when a model is known not to meet it. The ability "reads video" stays derived from LiteLLM's table plus the vendor rule that Gemini chat models read video. Nothing about models is declared in configuration.
- The config-file spec deferred a tool argument for forcing the video route versus frames to this design. It is resolved by not having two routes: `watch_video` has only the video route, and frames are the agent's own tool.

**`watch_video`**

- Arguments: source, prompt, start, end, timestamps (default off), model (overrides `watch_model`). Frame rate and resolution of the vendor are not exposed in this version.
- The model is resolved first. A model known not to read video fails immediately with an unsupported-capability error naming `extract_frames` and the setting to change. A model with unknown abilities is tried.
- Preparation is a shared step in the style of the audio server's preparation: resolve the input (path or URL), validate it with ffmpeg (readable, has a video stream, sane `start`/`end`), all before any model call; temporary files are always deleted.
- The video is re-encoded only when needed: when `start` or `end` is given (the range is cut locally, so times are exact), or when the file is over the inline size limit. Re-encoding limits the height to 720 px, keeps the sound as mono, and keeps the picture quality modest. Otherwise the original file is sent as it is. Re-encoding a long video takes minutes; this is why untouched files are not re-encoded.
- Delivery follows the audio server's pattern: if the prepared file is within the vendor's inline limit it is sent inside the request; otherwise it is uploaded through the vendor's Files API and referenced, and the uploaded file is always deleted afterwards, whether the question succeeded or not. A vendor without a Files API gets the file inline whatever its size and the vendor's own error is passed on.
- After an upload the file is not usable until the vendor reports it as processed. The client polls its state at a fixed short interval, continues when it is active, fails with the vendor's reason when it is failed, and fails with a message suggesting a shorter range when it has not become active after five minutes. The language-model client gains one operation for reading a file's state so that nothing outside it knows about the vendor library.
- If the prepared video is longer than what one prompt takes (about three hours at the default resolution), the call fails before any model is called, with two ways forward: use `start`/`end` to look at a part, or use `extract_frames` to look at frames. The tool never splits (same principle as ADR 0005).
- All vendor limits live in one table in the video package, like the audio package's: inline size, whether a Files API exists, largest file, longest video per prompt. A vendor or a limit that is not listed is unknown and nothing is refused for it.
- Timestamps use the same `[hh:mm:ss]` format as the audio server, relative to the original video, built on the audio server's helpers (moved to the shared core or imported across, whichever keeps the servers independent). When `timestamps` is on, the prompt asks the model to mark the moments it describes, and times a model cites are shifted by `start`, ranges included. When `timestamps` is on and the answer contains no time, the call fails with an error saying how to proceed; when it is off the answer is returned as the model wrote it.
- Errors from the vendor are translated by the existing client into the usual error types; a rate limit carries the wait and whether waiting helps. Nothing is retried by `watch_video` itself: a single question is one request, so the agent decides.
- A URL that does not return a video (a web page, as YouTube watch pages do) is detected after download by the failed validation, and the error says the URL does not serve a video file and that the agent should download the video first. YouTube URLs are not handled specially.
- The answer is plain text; no files are written.

**`extract_frames`**

- Arguments: source, either `times` (a list of moments) or `count` (frames spread evenly over the range), start, end, maximum size of a frame's longer side (default 768 px), and a switch for a contact sheet. Giving both `times` and `count` is an error; giving neither means `count` with its default of 8.
- Frames are cut with ffmpeg from the original video, not from a re-encoded copy. `times` are relative to the whole video; `start`/`end` bound the range for `count`.
- Every frame is saved to the output folder, whatever its number. There is no limit on how many frames can be taken.
- The answer lists every frame in time order: its `[hh:mm:ss]` time and its saved path. Images are attached for at most the configured number of frames, chosen evenly across the list so the sample still covers the range; for the rest the answer says how many were not attached and that they can be opened from their path or combined with the contact sheet switch. Each attached image is directly preceded by its time as text.
- With the contact sheet switch, frames are combined 16 to a sheet (four by four), each cell labelled with its time, and the sheets are what is attached (still bounded by the same maximum). The individual frames are still saved and listed.
- The reason for the bound is that images stay in an agent's conversation history and are re-sent every turn, vendors refuse requests with more than a fixed number of images (for example 100 for Claude models with a 200k window), and clients limit the size of one tool result. Returning many images at once can make the rest of a conversation fail, not only the one call.
- Frames are saved and returned through the same output-manager path the image server uses, so the returned content is the usual text plus images.

**`video_info`**

- Argument: source. Returns duration, file size, resolution, frame rate, video codec, and whether there is an audio stream (with its codec). It reads the file with ffmpeg and calls no model. The media-info reading in the shared ffmpeg wrapper is extended with the fields it does not yet report (frame rate, codecs, size); existing callers are unaffected.

**Modules**

- A video preparation module (resolve, validate, trim/re-encode as needed, always clean up), a vendor-limits table, a watcher class (the `watch_video` logic), a frame extractor class (frames, contact sheet, bounded attachment) and an info class; the server module only wires them to tools. All are plain classes built from the application context, like the audio and image servers.
- One new operation in the language-model client (read the state of an uploaded file). The only module that imports the vendor library remains the client.
- The ability need for the `watch` purpose is tightened; the config-file spec is updated to record the deferred item as resolved.

## Testing Decisions

- A good test drives the server through the in-memory MCP client, with the fake language-model client, and asserts what the agent sees (the tool result, the error, the calls the model would have received, the files left behind) rather than how the classes are arranged inside. This is the single seam of this spec; no new seam is introduced. The vendor table, the preparation step and the formatting helpers are covered through it, and need not have separate seams beyond what pure-function tests give naturally (for example the contact-sheet layout and the choice of which frames to attach).
- Tests that run the bundled ffmpeg carry the existing `ffmpeg` marker and generate their videos with ffmpeg's test sources (a coloured test pattern, a tone, a known duration), as the audio tests do, so no fixtures are committed.
- The fake language-model client gains what the Files API wait needs: a scripted sequence of file states, so "processing, then active", "failed" and "never active" can be exercised, with the wait time replaced as in the audio tests so tests do not sleep.
- Cases to cover: a small untrimmed video is sent as the original file, inline; a trimmed video is cut at the exact range and re-encoded with sound kept and height limited; an oversized video is uploaded, the wait ends on active, the question refers to the uploaded file, and the file is deleted after success and after failure; failed and never-active states give the right errors and still delete the file; a video past the longest allowed gives the two-way-forward error before any call; a vendor not in the table is sent inline whatever its size; an input with no video stream, an unreadable file and a bad range fail before any model call; a model known not to read video fails at once naming `extract_frames`; a model with unknown abilities is tried; a URL that serves a web page fails with the download hint; `timestamps` on with an untimed answer fails, off leaves the answer untouched; cited times and ranges are shifted by `start`; rate limits carry the wait; temporary files are removed in every case; `extract_frames` with `times`, with `count`, with neither, with both; each frame's time precedes its image; more frames than the bound attach exactly the bound, evenly spread, and list the rest with paths and the not-attached note; the bound is configurable; the contact sheet has 16 cells per sheet, labelled; every frame is saved; `video_info` reports every field and works with no model configured; `extract_frames` and `video_info` are registered and work on a server with no `watch_model`; `list_models` shows "reads video" for a Gemini model; the startup warning appears only for a model known not to read video; importing the video server loads no vendor library and the server writes nothing to stdout.
- **Prior art:** the audio server's tests (`transcribe_audio`, `listen_audio`, the large-file upload tests with their lavfi-generated recordings and the Files API fakes), the image server's tests for returning images, the core tests for the model client and the ability derivation, and the existing smoke test that starts a real stdio subprocess.
- Behaviour that mocks cannot prove goes in a manual checklist for the video server, following the repository's manual-testing rules: a real Gemini question about a short inline video; a video large enough to need the Files API (the wait and the deletion); the three-hour error; a real timestamped question with `start` set; how a real client shows 32 attached images and the contact sheet; a model that does not read video; stdio start-up.

## Out of Scope

- Generating video (Veo and similar). The calls are asynchronous (submit, poll, download), failures can look like completion, they take minutes and cost far more than reading a video; they share almost no code with this work. They are a separate design.
- A second way to read a video through a model that only reads images (frames sent to it by the server). The agent looks at frames itself with `extract_frames`. If an agent that cannot read images, or a need to save an agent's context, appears, this can be added later; it is not hard to reverse.
- Choosing the vendor's frame rate or resolution, and sending only a time range to the vendor instead of cutting locally.
- Scene detection and other ways of choosing frames automatically.
- Transcribing the speech of a video: the audio server's `transcribe_audio` is expected to accept a video file because it extracts the audio with ffmpeg; this is to be confirmed in the audio manual checklist, not built here.
- Special handling of YouTube and other page URLs; downloading from streaming sites.
- Splitting a video, stitching answers, and any cost limit.
- Editing videos (trimming, converting, compressing as a tool of its own).
- Declaring in configuration which models read video.

## Further Notes

- The domain glossary gains the term **Frame** (a still image taken from a video at one point in time). Nothing else new in the language: a video is given to a model as a video, so no separate term for how it travels is needed.
- No new decision record is proposed: "never split, compress first" is already ADR 0005's reasoning; the bound on attached images and the single route are easy to change and have no surprising cost.
- Facts behind the numbers, from the vendor's documentation and LiteLLM at the pinned version, are not all verified against the real service: the inline limit of about 20 MB, the 2 GB file limit, about three hours per prompt, the need to wait for an uploaded file to become active, and that a YouTube URL given through LiteLLM's Gemini route is fetched as a web page (read from LiteLLM's code, never run). The manual checklist is where each is confirmed or corrected, and the vendor table is the one place to edit afterwards.
- How a given client counts or shows several images in one tool result is not documented; reports suggest large image results can be refused or turned into text. The default of 32 attached images is a starting value to be checked by hand, which is why it is configurable.
- Re-encoding a long video can take minutes. The first version does not report progress.

# Change: one shared template for questions about a video (ADR 0009)

Decided in a grilling session after research found the audio and video question code had drifted apart. `watch_video` and `listen_audio` now subclass one base class in the core. The core runs the steps in a fixed order, and each server supplies only what differs: the error for a model that cannot read video, its vendor limits, how the file is prepared, and how the file is put inline. The tool's behaviour stays as specified above, with these exceptions:

- **A vendor without a Files API** still gets the file inline whatever its size, as the Implementation Decisions above say. In addition, when the file is over the inline limit listed in the vendor table and the vendor returns an error, the vendor's message is kept and followed by:
  - the file's size;
  - the listed limit;
  - the way forward, worded conditionally ("If the error is about size: ...").

  The error is not recognised by its wording, because LiteLLM 1.104.0 has no reliable mark for "request too large". A vendor or limit that is not listed still means nothing is refused and nothing is added.
- **Too long for the vendor's cap**: the message names the vendor ("over the 3.0 hours <vendor> takes in one request"). The two ways forward are unchanged.
- The tool's method is `ask()`, shared with `listen_audio`. The tool's name and parameters are unchanged.


# Change: watch_video starts jobs, and video ships as a bundle (extends ADR 0010)

Decided in a grilling session after the audio tools became jobs (release 0.2.0). The reasons are those of ADR 0010 and issue #18: a model call about a long recording outlasts the client's wait, the vendor may still bill it, and the agent tends to send it again. `watch_video` has the same problem, and more of it: a cut or re-encoded video is prepared in the tool before the model is called. Measured so far: a 12.6 MB video took 9.9 s and a 61.9 MB one (through the Files API) 32.6 s, both short and cheap to re-encode; a 2.8 hour black video cut with `end` took 47 s. A real video of several hours with a range cut out has not been measured. Claude Code over stdio gives up after about 60 s; Claude Desktop's local chat waited at least 138 s. The `video` server also gets a bundle, the third after `image` and `audio`. Both ship in 0.3.0, because the new `watch_video` answer breaks callers.

## Problem Statement

A Claude Desktop user who wants the video tools faces the manual setup the other two bundles removed: Python, a virtual environment, pip with a constraints file and a hand-edited JSON file. Adding the bundle as it is would make it worse, because asking a question about a long video can take longer than the client waits: the agent sees nothing, the vendor may still bill the call, and the agent sends it again.

## Solution

`watch_video` answers at once with a job id, as `listen_audio` does; the new `check_video_status` reports on it and returns the answer and the `.txt` file it was saved to. Everything that can fail before the paid call still fails in the call itself. `extract_frames` and `video_info` call no model, cost nothing and stay as they are. The `video` server is also packed as an MCP Bundle with the same build command as `image` and `audio`.

## User Stories

1. As a Claude Code user, I want `watch_video` to answer at once with a job id, so that a question about a long video does not run past the client's wait.
2. As an agent, I want `check_video_status(job_id)` to tell me whether the job is running, completed, failed or interrupted, so that I know whether to keep waiting.
3. As an agent, I want a running job to say how long it has run and when to ask again (about 30 seconds), so that I do not poll too often or send the question again.
4. As an agent, I want a completed job to return the full answer and the path of the `.txt` file it was saved to, so that I can quote it or read it again later.
5. As a user, I want the answer saved as `answer-*.txt` in the output folder, so that it survives a restart of the server.
6. As a user, I want a missing key, an unknown model or a vendor error to show as a failed job with the reason, so that I can fix the configuration and ask again.
7. As a user, I want a missing `watch_model`, a model that cannot read video, a bad `start` or `end`, an unreadable file, a failed download, an output folder that cannot be written and a video over the vendor's fixed length limit to be reported by the call itself, so that no job is created and nothing is billed.
8. As a user, I want the two ways forward (`start`/`end`, or `extract_frames`) in the message about a video that is too long, so that I know what to do next; as before they come from the call for a fixed cap and from the failed job when the vendor decides.
9. As an agent, I want the same question about the same video sent twice to give the same job id, so that a resend is never billed twice.
10. As an agent, I want a different `prompt`, `start`, `end`, `timestamps` or model to be a new job, so that I can ask several questions about one video.
11. As an agent, I want `1:00` and `60` to count as the same `start`, and the same video by another path or URL to count as the same video, so that a resend is recognised however it is written.
12. As a user, I want the window in which the same request counts as the same job to be `duplicate_window_minutes` in `[video]`, 10 minutes by default, so that I can change it as I can for image and audio.
13. As a user, I want the video I passed by URL to be deleted when the job ends or when the request turns out to be a repeat, so that the system's temporary folder does not fill up.
14. As a user, I want the cut or re-encoded copy and an uploaded file to be deleted when the job ends, also when it fails, so that nothing stays on my disk or at the vendor.
15. As an agent, I want a restarted server to report a job it can no longer find running as interrupted and name the output folder, so that I look there before asking again.
16. As an agent, I want `extract_frames` and `video_info` to keep answering directly, so that looking at frames stays quick.
17. As an agent, I want times cited in an answer to be counted from the start of the original video, as before, with or without `start`.
18. As a Claude Desktop user without Python, I want to install the video server by opening one file, so that I do not need a terminal.
19. As a Claude Desktop user, I want the install form to ask for one optional field, the configuration file, so that the video bundle behaves like the other two.
20. As a Windows or macOS user, I want the bundle to install with everything it needs, ffmpeg and pillow included, so that `extract_frames` returns pictures and `grid` works.
21. As a user, I want the bundle to offer all three tools, `watch_video`, `extract_frames` and `video_info`, so that nothing is missing compared with the pip install.
22. As a maintainer, I want `python bundle/build.py video --pack` to work like the other two builds, so that I keep one build.
23. As a maintainer, I want the wheel check to cover the video extra and fail before packing when a supported platform has no prebuilt wheel for it, so that a broken bundle is never shipped.
24. As a maintainer, I want the `image` and `audio` bundles rebuilt at the same version, so that the three bundles are released together.
25. As a maintainer, I want the video checklist to cover the jobs and the bundle with stable item IDs, so that the manual checks are repeatable and the old run records stay valid.
26. As a maintainer, I want each question class to give `open` and `prepared`, and the base class to have no second route for `watch_video`, so that a class that forgets a hook fails when it is built and the base class has one flow only.
27. As a reader of the docs, I want the README of the video server and the root README to say that `watch_video` is a job and that a video bundle exists, so that they match what the tools do.

## Implementation Decisions

- **Every `watch_video` call is a job**, whatever the video's length, so the agent learns one kind of answer (ADR 0010). The tool's name and parameters, `source` included, are unchanged; its answer is a job id and what to do next.
- **What can fail, fails in the call**, in the order the question template gives: resolve the model and refuse one known not to read video; open the file (download, readable video, a video stream); validate `start`/`end`; the vendor's fixed length cap; check that the output folder can be written; the SHA-256 of the video. **Everything else runs in the job**: cutting and re-encoding, the inline or Files API step, the model call, saving the answer and deleting temporary files. Re-encoding is in the job for the same reason as compression is in audio: its time for a long video is not measured and may itself approach a client's limit.
- **`Watcher` gives `open` and `prepared`** instead of `prepare`, so `MediaQuestion.plan()` works for it unchanged. `video/prepare.py` comes in two halves like `audio/prepare.py`: the first resolves the input, probes it and checks the range and the cap, and keeps a download until it is closed; the second cuts and re-encodes only when a range is asked for or the file is over the inline limit, and deletes its copy on exit. `opened` and `check_range`, which `extract_frames` and `video_info` use, keep their behaviour.
- **The base class loses its second route.** `open` and `prepared` become abstract methods; `prepare` and the placeholder that made a class that only gives `prepare` ask without checking are deleted. The test subclass in the core tests gives the two hooks instead. ADR 0009's list of hooks is annotated: `open` and `prepared` take the place of `prepare`.
- **Fingerprint**: the tool's name, the resolved model, `start` and `end` as seconds, `prompt`, `timestamps`, and the SHA-256 of the video's bytes, as `MediaQuestion.plan()` builds it. The window is `duplicate_window_minutes` in the `[video]` section, a positive section field like the other two servers'. A repeat deletes its own download before the existing id is returned.
- **The result is a text file** `answer-<time>-<random>.txt` in the output folder, kept by the job record. `watch_video` gets no `output_dir` argument.
- **`check_video_status`** is the server's one status tool, built on `JobManager.report` with the server's wording: noun "answer", polling interval 30 seconds, `.txt` files. A completed job returns the full answer and the file's path. Its description and the server's instructions say so, as for audio.
- **`extract_frames` and `video_info` stay direct.** They call no model, so nothing can be billed after a client gives up; frame extraction by seeking is quick.
- **The model call** already carries `timeout=600` and `max_retries=0` (the question call is shared with audio since 0.2.0).
- **The bundle**: `bundle/video/manifest.json` follows the audio manifest: name `mymcps-video`, one optional form field (the configuration file, empty default), run as `uv run --frozen --python 3.10 --extra video` starting `mymcps.video.server`, platforms `win32` and `darwin`. The video extra carries ffmpeg and pillow, so the bundle installs both. The build, lock and wheel check take the server's name and need no code change; the wheel check must pass for the video extra on every supported platform before packing.
- **Release**: 0.3.0, because the answer of `watch_video` changes. The `image` and `audio` bundles are rebuilt at the same version, as their code is unchanged apart from shared core files. The release notes' known limits say what was and was not tried on Claude Desktop.
- **ADRs**: no new one. ADR 0010 gets a closing section "Later: video" with what was reused (everything in "Decisions") and what differs (the status tool's name, `extract_frames` and `video_info` staying direct, the question flow having one route). ADR 0009 gets the annotation above.
- **Glossary**: **Job** now also covers a question about a video, and **Bundle** lists `image`, `audio` and `video`. Both change when the feature is done, since the glossary describes what is.

## Testing Decisions

A good test checks what the agent or the user can observe at a tool, a manifest or a document, not how the code gets there. The four seams below already exist; no new seam is added.

- **The video server's tools** (in-memory `mcp.Client(server.mcp)`, `FakeLiteLLM`, the real bundled ffmpeg; the `ffmpeg` marker): a call answers with a job id and the model is called only by the job; `check_video_status` returns the answer and the saved file once settled; each error listed above comes back from the call with no job and no model call; the same request twice gives one job and one model call and leaves no temporary file; `1:00` and `60` are the same request; another `prompt` or model is a new job; a failing model call is a failed job with the reason; a restarted server reports a running record as interrupted; no temporary file remains after success, failure or a repeat; an uploaded file is deleted when the job ends, also when it fails. The existing `watch_video` tests (basic, timestamps, large files) keep their assertions and wait for the job through a shared helper like `call_and_wait` for audio, which the video tests' conftest gives. Prior art: `tests/audio/test_listen_jobs.py`.
- **The question template** (`tests/core/test_questions.py`, the `Probe` subclass): a subclass that does not give `open` or `prepared` cannot be built; the flow's existing tests keep passing with `Probe` giving the two hooks.
- **The manifest** (`tests/bundle/test_manifest.py`): the checks are written for every server that has a bundle, so the video manifest is judged by the same rules (one optional empty field, the configuration file passed as the one config variable, no key variable, its own extra and module, the project's declarations) without editing the test. `test_build` and `test_wheels` cover the build and the platform wheels the same way.
- **The checklist's shape** (`tests/docs/test_manual_testing.py`): the video checklist and every video run record satisfy the structure rules, so each old record gets the new items as skipped.
- **By hand, before the release** (`docs/manual-testing/video.md`): the jobs against the real vendor, including a question about a video that takes more than 60 s in Claude Code; the bundle's install and first start; a short and a long video asked about in Claude Desktop's local chat; `extract_frames` shown in Claude Desktop with `grid` working. Other bundle items may be skipped, with the reason in the run record.

## Out of Scope

- Making `extract_frames` or `video_info` jobs; they cost nothing and are quick.
- Renaming `source` to `path` so that the video tools match the audio tools.
- Progress or finished parts while a job runs, and cancelling a job (issue #7 covers images).
- A status tool shared by all servers.
- Cleaning up the temporary files of a job whose server was stopped.
- Measuring how long cutting and re-encoding takes for a real video of several hours; the manual checks record what is seen.
- Signing the bundles, and machines other than Windows x64 (the same limits as the other bundles).

## Release

- 0.3.0, with the `video` bundle new and `image` and `audio` rebuilt; the 0.3.0 notes follow the earlier releases. The known limits say which Claude Desktop checks were done.
