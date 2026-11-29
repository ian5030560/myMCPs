# mymcps

MCP servers for AI agents (Claude Code, Claude Cowork, Codex, OpenClaw, ...):

| Command | What it does | Status |
|---|---|---|
| `mymcps-image` | Generate and edit images (OpenAI, Gemini/Imagen, Stability, ...) | Available |
| `mymcps-video` | Questions about videos, frame extraction and video facts | Available |
| `mymcps-audio` | Transcription, Q&A, summaries and translation for audio | Available |

All model calls go through [LiteLLM](https://docs.litellm.ai/), so any `provider/model` string works.

> **Coming from the earlier layout?** The servers, config sections and several settings were
> renamed or removed. See [Migrating](#migrating-from-the-earlier-layout).

## Image server tools

| Tool | What it does |
|---|---|
| `generate_image` | Text to image with the `gen_model` you configured. `model`, `n`, `size`, `quality`, `output_dir`. |
| `edit_image` | Edit with the `edit_model` you configured;  optional `mask` (inpainting) and `references` (extra images). |
| `stability_edit` | Stability AI operations: `remove_background`, `erase`, `outpaint`, `search_and_replace`, `search_and_recolor`, `upscale_fast`, `upscale_conservative`. Only listed when a key is reachable for `stability/...` models (`STABILITY_API_KEY`, or a key on `[providers.stability]`). |
| `list_models` | The model each job uses (or "not configured") and the configured aliases; never shows keys. |

Images are written to disk in the configured output folder (the system temp folder by default); each
tool returns the file paths plus a small preview the agent can look at. The `output_dir` tool argument
may only name a subfolder inside that folder (for example `logos`); absolute paths and `..` are
rejected. `image`, `mask` and `references` accept any local path or http(s) URL.

**Masks:** one convention for every provider: a black-and-white image the same shape as the input,
**white = change, black = keep**. mymcps converts it for each provider.

| Model | mask | references |
|---|---|---|
| `openai/...` | native | yes |
| `gemini/...` | simulated: Gemini is shown the mask, then the result is pasted back so pixels outside the mask are unchanged | yes |
| `stability/...` | native (`edit_image` inpaints); other operations via `stability_edit` | no (one image at a time) |

Not available through Stability: `style`, `style-transfer`, `replace-background-and-relight`,
`creative` upscale, `sketch` and `structure` (LiteLLM routes or forwards them incorrectly or does not
support Stability's asynchronous API).

The image tools have only been tested against a mocked LiteLLM; real API calls are not verified yet.

## Audio server tools

| Tool | What it does |
|---|---|
| `transcribe_audio` | Speech to text with the `transcribe_model` you configured. `path`, `start`, `end`, `language`, `timestamps`, `model`. For Chinese, `language` also picks the script: `zh` is Simplified, `zh-TW` or `zh-Hant` asks for Traditional (Gemini ignores it, and writes Simplified, when `timestamps` is on). |
| `listen_audio` | Answers a question about a recording with the `listen_model` you configured (who speaks, tone, music, summaries, translation). `path`, `prompt`, `start`, `end`, `timestamps`, `model`. |
| `list_models` | The model each job uses (or "not configured") and the configured aliases; never shows keys. |

`path` is a local audio or video file, or an http(s) URL. `start` and `end` take seconds, `mm:ss` or
`hh:mm:ss` and limit the work to part of the recording. Neither tool writes files; the result is text.

Both tools first check the input and convert it to mono 16 kHz 32 kbps mp3, so a bad file fails
before any paid call and most recordings fit one request. For transcription one request takes up to
1 hour (30 minutes when `timestamps` is on) with Gemini's transcription model, and about 104 minutes
(OpenAI's 25 MB) with OpenAI; chat audio goes inline up to about 83 minutes (Gemini's 20 MB).

- **`transcribe_audio`** splits a recording that is still too big into chunks, cutting in the middle of
  the longest silence near each target length so words are not cut in half, and moves segment times back onto the
  original recording. A chunk the provider rejects is marked in the transcript as
  `[not transcribed hh:mm:ss-hh:mm:ss: reason]`; it is never dropped silently. When the provider
  rate-limits a chunk the server waits as long as the provider asks (up to 2 minutes, 5 resends)
  and sends it again; if it stays limited, that chunk and the ones after it are marked and the text
  already finished is returned. `timestamps` puts
  `[hh:mm:ss]` before each line (sentence times from models that give them, such as `openai/whisper-1`;
  word times, grouped into lines at pauses over 0.8 s or after 10 s, from Gemini's transcription
  models) and fails if the model returns no times.
- **`listen_audio`** never splits a recording, because only the agent knows whether its question
  survives being split. Over Gemini's inline limit it uploads the audio through the Files API and
  deletes it after the answer. It sets no length limit of its own, because how many hours fit in one
  prompt depends on the model and the content; when the provider says a recording is too long, its
  words are kept and followed by two ways forward: work through the recording in order with `start`/`end`, carrying notes into each next `prompt`, or call
  `transcribe_audio` first. With `timestamps` the model is asked to cite `[hh:mm:ss]`, which are then
  moved onto the original recording. An answer with none is still returned; with `start` it then
  ends with a note saying how many seconds to add.

Vendor limits live in one table in `src/mymcps/audio/limits.py`; the reasons for this design are in
[ADR 0005](docs/adr/0005-long-audio-compress-first-split-only-transcription.md).

The audio tools have only been tested against a mocked LiteLLM. What still has to be checked against
real providers is listed in [docs/manual-testing/audio.md](docs/manual-testing/audio.md).

## Video server tools

| Tool | What it does |
|---|---|
| `watch_video` | Answers a question about a video with the `watch_model` you configured: the whole video, sound included, goes to a model that reads video. `source`, `prompt`, `start`, `end`, `timestamps`, `model`. |
| `extract_frames` | Takes frames from a video for you to look at yourself; calls no model. `source`, `times` or `count` (default 8), `start`, `end`, `max_side`, `grid`. |
| `video_info` | Duration, file size, resolution, frame rate, codecs and whether there is sound; calls no model. `source`. |
| `list_models` | The model each job uses (or "not configured") and the configured aliases; never shows keys. |

`source` is a local video file or an http(s) URL **of a video file** (a web page, such as a YouTube
watch page, is refused with advice to download the video first). `start` and `end` take seconds,
`mm:ss` or `hh:mm:ss`. `extract_frames` and `video_info` need no model and no key.

- **`watch_video`** needs a model that reads video, which today means a Gemini chat model; a model
  known not to read video is refused at once and the error points at `extract_frames`, and a model
  LiteLLM does not know is simply tried. It never splits a video, because only the agent knows
  whether its question survives being split. A video is sent as it is when it is under Gemini's
  20 MB inline limit and no range was asked for; otherwise it is cut to `start`/`end` and re-encoded
  (at most 720 px high, sound kept) first. Still over the inline limit, it is uploaded through the
  Files API, the server waits until Gemini has processed it, and the upload is deleted after the
  answer. There is no length limit of its own: how many hours fit in one request depends on the
  model and on what is in the video (2.9 hours was refused and 2.81 accepted by one Gemini model),
  so the provider decides. When it says the video is too long, its message is kept and followed by
  two ways forward: work through the video in order with `start`/`end`, or look at frames with
  `extract_frames`. The video is cut, re-encoded and uploaded before the provider can say so, which
  takes minutes for a very long one, so try a part with `start`/`end` first. With `timestamps` the
  model is asked to cite `[hh:mm:ss]`, which are moved onto the original video. An answer with
  none is still returned; with `start` it then ends with a note saying how many seconds to add.
- **`extract_frames`** saves every frame to the output folder and lists each with its time and path.
  Times are shown to the second, so with many frames several can share one time: the list and the
  attached images are in time order, and each file name starts with the frame's number in the
  answer (`frame-03-...`). Only a limited number of images is attached to the answer (32 by default, set `max_returned_frames`
  in `[video]`), spread over the whole range, because images stay in an agent's conversation and are
  sent again on every turn; the answer says how many were left out. With `grid` the frames are
  combined into contact sheets of 16 (4 by 4), each cell labelled with its time, and the sheets are
  what is attached.

Vendor limits live in one table in `src/mymcps/video/limits.py`. The video tools have only been
tested against a mocked LiteLLM; what still has to be checked against real providers is listed in
[docs/manual-testing/video.md](docs/manual-testing/video.md). Not built yet: generating video (Veo),
handing frames to a cheaper model to read, scene detection, choosing the vendor's frame rate and
resolution, and special handling of YouTube.

## Install

Requires Python 3.10+. Always install with the pinned constraints file `requirements.txt`
(see *Security*):

```bash
pip install -c https://raw.githubusercontent.com/ian5030560/myMCPs/main/requirements.txt "mymcps[all] @ git+https://github.com/ian5030560/myMCPs.git"
```

Replace `[all]` with `[image]`, `[video]` or `[audio]` to install only what one server needs
(`video` and `audio` add the bundled ffmpeg).

`-c` only fixes versions; it never installs a package your platform does not need, so the same file
works on Windows, macOS and Linux.

From a clone:

```bash
pip install -c requirements.txt ".[all]"
```

Development:

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (use `source .venv/bin/activate` elsewhere)
pip install -c requirements.txt -e ".[all,dev]"
```

## Register with an agent

Each server is registered separately and started with `mymcps-<name>`. Put your keys in the config
file as `api_key = "${OPENAI_API_KEY}"`-style references, or pass the standard variables in `env`.
Use **absolute paths** in registrations: MCP clients start servers from different working
directories (one report says Claude Desktop uses the filesystem root).

Claude Code:

```bash
claude mcp add image -e OPENAI_API_KEY=sk-... -- mymcps-image --config /home/me/.mymcps/config.toml
```

Claude Desktop / Cowork (`claude_desktop_config.json`), here with a project layer:

```json
{
  "mcpServers": {
    "image": {
      "command": "mymcps-image",
      "args": ["--project-config", "/home/me/work/site/.mymcps/image.toml"],
      "env": { "OPENAI_API_KEY": "..." }
    }
  }
}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.image]
command = "mymcps-image"
args = ["--project-config", "/home/me/work/site/.mymcps/image.toml"]
env = { OPENAI_API_KEY = "..." }
```

Remote use: `mymcps-image --http --host 127.0.0.1 --port 8701` (Streamable HTTP). The HTTP server has
**no authentication and no folder restriction**: any client that can reach the port can make it read
any file the process can read and write into its output folder. Keep it on localhost or put it
behind a proxy that authenticates.

## Configuration

See [config.example.toml](config.example.toml). Settings come from files only; `MYMCPS_CONFIG` (the
path to a file) is the one environment variable read.

**Layers.** A server reads up to three files, later ones overriding earlier ones:

1. the shared file `~/.mymcps/config.toml`, for every server;
2. an optional server file `~/.mymcps/image.toml` (or `video.toml`, `audio.toml`), for that server
   only. It may hold top-level settings, providers, models and its own server's section, and nothing
   else, so a mistake in it stops only that server;
3. an optional project layer, only when you name it with `--project-config <file>` in the server's
   registration (use an absolute path; the conventional place is `<project>/.mymcps/<server>.toml`).
   Nothing is discovered automatically, so a repository you merely cloned cannot change your setup.

`--config` or `MYMCPS_CONFIG` names a file that is the whole global layer by itself: no server file
is loaded next to it. A path you name explicitly must exist.

A single value (`output_dir`, `max_download_mb`) is overridden by the later file, a server section is
merged field by field, and providers and model aliases merge by name with the **whole entry**
replaced, never half-mixed. The `output_dir` tool argument is a subfolder of the result. The output
folder is the server section's `output_dir`, else the top-level one, else `<temp>/mymcps/<server>`.

**The project layer cannot change where data is sent.** It may set the top-level `output_dir`, its
server's section, and model aliases that give only `model` and a `provider` link to a provider of
your own files. Providers, endpoints, keys, passthrough parameters and `max_download_mb` there are
errors, and it expands only the built-in variables, never environment variables. So it never holds
a secret and is safe to commit (see [ADR 0002](docs/adr/0002-project-layer-cannot-change-where-data-is-sent.md)).

On startup the server writes to stderr which files it loaded and as which layer (paths only, never
a value), so "why is my setting ignored" can be answered.

**Choose your models.** There are no built-in default models: each server section has one
`<job>_model` field per job, holding a `[models.<alias>]` name or a LiteLLM string such as
`openai/gpt-image-2`:

| Server | Section | Fields |
|---|---|---|
| image | `[image]` | `gen_model` (generate_image), `edit_model` (edit_image) |
| video | `[video]` | `watch_model`; also `max_returned_frames` (images `extract_frames` attaches, default 32) |
| audio | `[audio]` | `listen_model`, `transcribe_model` |

A mistake in the config stops the server at startup, and every problem is listed at once, each naming
the file, section and field (never the value). Unknown fields and sections are errors, with a
suggestion when it looks like a typo. A server checks only the top-level settings, the model aliases
and its own section, so a typo in another server's section does not stop it, but a section named
after no server (for example `[imgae]`) does. A config path you name with `--config` or `MYMCPS_CONFIG`
must exist; a missing `~/.mymcps/config.toml` is simply skipped.

A server starts even when a job has no model. The tool that needs it then fails with a message naming
the field to set, and passing `model` in the call always works. `list_models` shows each job's model.

The servers do not restrict which files a tool may read: any local path or URL the agent passes is
accepted. Access control is left to the agent and its MCP client
(see [ADR 0001](docs/adr/0001-servers-do-not-restrict-file-access.md)).

**Providers.** Connection details (endpoint, key, passthrough parameters) live in
`[providers.<name>]`, defined once and shared by several `[models.<alias>]` entries. Every model uses
exactly one provider:

1. the provider its alias links to (`provider = "local"`), else
2. the provider named after its vendor (the part of the model string before the slash), so
   `[providers.stability]` applies to every `stability/...` model, raw strings included, else
3. a built-in default that uses LiteLLM's standard variables (`OPENAI_API_KEY`, `GEMINI_API_KEY`,
   `STABILITY_API_KEY`, ...).

A provider whose name is not a vendor (say `local`) is reached only through an explicit link, so a raw
`openai/...` string still goes to the real OpenAI and your OpenAI key never reaches your local server.
A provider says which vendor's API it speaks with `vendor`; that defaults to its name when it is a
known vendor, otherwise to the vendor of the models linked to it. Behaviour that differs per vendor
(mask handling, Stability's one-image-per-call) follows the provider's vendor, so a self-hosted
OpenAI-compatible server is treated like OpenAI. For local servers LiteLLM's dedicated prefixes
(`hosted_vllm/`, `lm_studio/`, `ollama/`) usually need no link at all.

The key is the single field `api_key`: a literal, or `${LOCAL_API_KEY}` to keep the secret out of the
file. A key whose variable is unset means "no key": the server still starts, `list_models` shows
`key_configured: false`, and an authentication failure names the variable.
Passthrough parameters (`[providers.x.extra]`, `[models.x.extra]`) merge provider first, then model,
and the model wins on the same key. An alias name cannot contain `/`; a link to an undefined
provider, or to a provider of another vendor, stops the server. `list_models` shows each alias with
its provider, vendor and `key_configured` (false only when a key is expected but missing), and never a
key or an endpoint.

**Variables and paths.** Every string value in the config can use `${NAME}`: the built-ins
`${CONFIG_DIR}` (the folder of the file the value is written in), `${CWD}` (the working directory,
which differs per MCP client, so avoid it), `${TEMP}` and `${SERVER}` (the server's name), then any
environment variable. Built-ins win over environment variables of the same name. A leading `~` is the
home directory, `$$` is a literal `$`, and expansion happens once, so a value is never expanded
twice. An undefined variable stops the server (naming file, section and field), except in `api_key`.
Variables are never expanded in tool arguments. A relative path in a config file is relative to that
file, so `output_dir = "results"` means the same whichever client started the server; `--config` and
`MYMCPS_CONFIG` themselves are used as given. On Windows write paths with forward slashes or
single-quoted strings, because `"C:\Users"` is a TOML escape error. Register servers with absolute
paths, since client working directories differ.

**Model abilities are derived, never declared.** The servers read what a model can do (chat, image
output, transcription, vision, audio input) from LiteLLM's model table, plus one rule: Gemini chat
models read video directly. A model the table does not list (self-hosted, brand new) is *unknown*
and simply tried; it is never treated as incapable. At startup each configured purpose is checked,
and a model that is known to be the wrong kind (say a chat model as `gen_model`, or a model without
audio input as `listen_model`) produces a warning on stderr; the server starts anyway, because the
table can be out of date. `list_models` shows the abilities of each alias and of each configured purpose's model, or `"unknown"`. Checking
needs LiteLLM's table, so a server with a configured model loads LiteLLM at startup.

**Servers that need no model.** A server that declares no model jobs (a future file converter, say)
does not read, expand or validate `[providers]` and `[models]`, does not load LiteLLM and has no
`list_models` tool, so a broken provider setting can never stop it. It still checks the top-level
settings and its own section.

## Migrating from the earlier layout

The project is unreleased, so the old names were removed rather than kept alongside the new ones.
Every one of them now fails loudly: an old name in a config file stops the server with an error that
says what replaced it and points here.

| Earlier | Now |
|---|---|
| commands `image-gen`, `video-watch`, `audio-listen` | `mymcps-image`, `mymcps-video`, `mymcps-audio` |
| sections `[image_gen]`, `[video_watch]`, `[audio_listen]` | `[image]`, `[video]`, `[audio]` |
| `default_model`, `image_model`, `video_model`, `audio_model`, `transcription_model` | one field per job: `gen_model`, `edit_model` (image), `watch_model` (video), `listen_model`, `transcribe_model` (audio). There are no built-in defaults |
| `api_base` and `api_key` on `[models.<alias>]` | move them to `[providers.<name>]` and link the alias with `provider = "<name>"` |
| `api_key_env = "VAR"` | `api_key = "${VAR}"`. An unset variable means "no key" |
| `capabilities = [...]` | removed; abilities are derived from LiteLLM's table (`list_models` shows them) |
| `allowed_dirs` and `MYMCPS_ALLOWED_DIRS` | removed. Servers read any path or URL the agent gives them; the `output_dir` tool argument is a subfolder of the output folder |
| `MYMCPS_OUTPUT_DIR`, `MYMCPS_IMAGE_MODEL`, ... | removed; settings come from files. Only `MYMCPS_CONFIG` is read. Old ones set in `env` are ignored with a warning |
| `[models.stability]` supplying the Stability connection | `[providers.stability]`, which applies to every `stability/...` model |
| one `config.toml` for everything | still works, plus an optional `~/.mymcps/<server>.toml` and a `--project-config` layer |
| relative paths resolved against the working directory | resolved against the config file's folder |

A minimal before and after for the image server. Before:

```toml
[image_gen]
default_model = "mine"
allowed_dirs = ["~/Pictures"]

[models.mine]
model = "openai/qwen"
api_base = "http://localhost:8000/v1"
api_key_env = "LOCAL_API_KEY"
capabilities = ["vision"]
```

After:

```toml
[providers.local]
vendor = "openai"
api_base = "http://localhost:8000/v1"
api_key = "${LOCAL_API_KEY}"

[models.mine]
model = "openai/qwen"
provider = "local"

[image]
gen_model  = "mine"
edit_model = "mine"
```

## Development

```bash
ruff check .
pytest                                    # mocks only, no API keys needed
pytest tests/image/test_editor.py     # one file (or append ::test_name for one test)
pytest -m "not ffmpeg"                    # skip tests that run the bundled ffmpeg binary
```

Linux check in Docker. It installs with `-c requirements.txt` and runs the tests against the
installed package:

```bash
docker compose run --rm --build test
```

Pick the Python version with `PYTHON_VERSION` (default 3.12):

```powershell
$env:PYTHON_VERSION = "3.10"; docker compose run --rm --build test
```

Add `--progress plain` to `docker compose build` to see pip's live output. `docker compose run --rm
freeze` lists the exact versions installed on Linux.

Verified: the full suite on Windows + Python 3.10, and in Docker on Linux with Python 3.10 and 3.12
(333 passed, 1 skipped each). macOS has not been checked.

Project documents:

- [GLOSSARY.md](GLOSSARY.md): the project's vocabulary.
- [docs/adr/](docs/adr/): architecture decisions and why they were made.
- [docs/manual-testing/](docs/manual-testing/): checks against real providers that the mock tests cannot make.
- `.scratch/`: specs and issues (local markdown tracker, see [docs/agents/](docs/agents/)).

## Security

LiteLLM versions 1.82.7 and 1.82.8 were compromised on PyPI on 2026-03-24 by publishing new,
malicious releases. `requirements.txt` pins the exact version of every runtime dependency, direct and
transitive, so a newly published release is never picked up until the pins are deliberately updated
(see [ADR 0003](docs/adr/0003-litellm-for-all-model-calls-pinned-exactly.md)).

Limits of this approach:

- pip does not support hashes in a constraints file, so files are not hash-verified.
- `requirements.txt` is generated on Windows. A package needed only on macOS/Linux would not appear in
  it and would resolve to its latest version there. On Linux this currently affects no runtime
  dependency (checked against what Linux actually installs); macOS has not been checked.

Updating dependencies:

1. `pip-compile pyproject.toml --extra all --strip-extras -o requirements.txt --upgrade-package <name>`
   (or `--upgrade` for everything).
2. Review the diff of `requirements.txt`. For a LiteLLM bump, check its release notes and security
   advisories first.
3. Install into a clean venv with `pip install -c requirements.txt ".[all]"`, confirm no unexpected
   `.pth` files appear in `site-packages`, and run the tests.

## License

MIT
