# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- `edit_image` now tells the agent not to call `edit_image` again while its job runs. Its reply
  used to name `generate_image` and say the image was being generated.

### Removed

- The error for a config file that still uses the old server sections (`[image_gen]`,
  `[video_watch]`, `[audio_listen]`) or the old model fields (`image_model`, `video_model`,
  `audio_model`, `transcription_model`) no longer names what replaced them. Such a file still
  fails to load, with "unknown section" or "unknown field" and the valid names. Rename the
  sections to `[image]`, `[video]` and `[audio]`, and set `gen_model` / `edit_model`,
  `watch_model`, `listen_model` or `transcribe_model` instead.

## [0.3.0] - 2026-12-24

### Added

- MCP Bundle for the `video` server (`watch_video`, `check_video_status`, `extract_frames`,
  `video_info`). ffmpeg and Pillow come with the bundle; nothing else to install.
- `check_video_status(job_id)` reports on a `watch_video` job: still running, failed and why, or
  completed with the full answer and the path of the `.txt` file it was saved to.
- `duplicate_window_minutes` in `[video]`: how long the same request counts as the same job
  (10 minutes by default).

### Changed

- **`watch_video` now answers at once with a job id** instead of the answer, so a question about a
  long video no longer outlasts the client's wait. Call `check_video_status` about every 30
  seconds to get the answer. A video over a vendor's fixed length limit and the other problems
  with the request (no model set, a model that cannot read video, a bad `start` or `end`, an
  unreadable file, a failed download, an output folder that cannot be written) are still reported
  by the call itself; a problem with the model call, such as a missing API key, now shows up as a
  failed job. The same question about the same video within the window returns the existing job;
  another `prompt` is a new job. Answers are saved as `answer-*.txt` in the output folder.
  `extract_frames` and `video_info` are unchanged.

## [0.2.0] - 2026-12-20

### Added

- `check_audio_status(job_id)` reports on a `transcribe_audio` or `listen_audio` job: still
  running, failed and why, or completed with the full transcript or answer and the path of the
  `.txt` file it was saved to.
- `duplicate_window_minutes` in `[audio]`: how long the same request counts as the same job
  (10 minutes by default).

### Changed

- **`transcribe_audio` now answers at once with a job id** instead of the transcript, so a long
  recording no longer outlasts the client's wait. Call `check_audio_status` about every 30
  seconds to get the transcript. Problems with the request (no model set, a bad `start` or `end`,
  an unreadable file, a failed download, an output folder that cannot be written) are still
  reported by the call itself; a problem with the model call, such as a missing API key, now
  shows up as a failed job. Sending the same request again within the window returns the
  existing job instead of transcribing (and billing) the recording twice. Transcripts are saved
  as `transcript-*.txt` in the output folder.
- **`listen_audio` now answers at once with a job id** too; `check_audio_status` returns the
  answer. A recording over a vendor's fixed length limit and the other problems with the request are
  still reported by the call itself. The same question about the same recording within the window
  returns the existing job; another `prompt` is a new job. Answers are saved as `answer-*.txt` in
  the output folder. `watch_video` is unchanged.
- `transcribe_audio`, `listen_audio` and `watch_video` no longer let LiteLLM resend a failed model
  call on its own, so a vendor never bills a request you did not see. As with image calls, one
  request to the model gives up after 10 minutes (a model's `extra` settings can change that); a
  long recording sent in parts can take longer in total. `transcribe_audio` still waits out a rate
  limit and resends that part of the recording.

## [0.1.2] - 2026-12-19

### Added

- MCP Bundle for the `audio` server (`transcribe_audio`, `listen_audio`). ffmpeg comes with the
  bundle; nothing else to install.

### Changed

- `listen_audio` waits until an uploaded recording is ready before asking about it, as
  `watch_video` already did.
- A missing API key is reported with the configuration file's `api_key` first, then the
  environment variable.
- Pillow is installed by the `image`, `video` and `all` extras instead of always, so a pip install
  for the image or video server needs its extra (the README's `mymcps[all]` has both). The audio
  bundle no longer installs Pillow.

### Removed

- The API key fields of the bundle install form. The form has one optional field, the
  configuration file. A key typed into the 0.1.1 form is no longer used: write it in the
  configuration file (`api_key = "..."`). `${GEMINI_API_KEY}` does not work in a bundle, because
  Claude Desktop does not pass system environment variables to extensions.

## [0.1.1] - 2026-12-15

### Changed

- The server answers the client without waiting for LiteLLM to load. In Claude Desktop the first
  start after installing went from about 30 seconds to about 6. A warning about a configured model
  of the wrong kind now appears in the server's log a few seconds after the start
  ([ADR 0008](docs/adr/0008-purpose-check-runs-after-the-handshake.md)).

## [0.1.0] - 2026-12-13

### Added

- First release: the `image`, `video` and `audio` MCP servers, installed with pip.
- MCP Bundle for the `image` server.

[Unreleased]: https://github.com/ian5030560/myMCPs/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/ian5030560/myMCPs/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/ian5030560/myMCPs/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/ian5030560/myMCPs/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/ian5030560/myMCPs/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ian5030560/myMCPs/releases/tag/v0.1.0
