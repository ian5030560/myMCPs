# mymcps

Image, audio and video tools for AI agents (Claude Code, Claude Desktop, Codex, ...), as MCP
servers. Any model that [LiteLLM](https://docs.litellm.ai/) supports works: you pick it with a
`provider/model` string.

| Server | Tools | Providers tried so far |
|---|---|---|
| `mymcps-image` | `generate_image`, `edit_image`, `stability_edit` | Gemini, Stability (OpenAI untested) |
| `mymcps-audio` | `transcribe_audio`, `listen_audio` | Gemini (OpenAI transcription untested) |
| `mymcps-video` | `watch_video`, `extract_frames`, `video_info` | Gemini |

Every server also has `list_models`, which shows which model each job uses. It never shows keys.

## Quick start

**1. Install** (Python 3.10+). The constraints file pins every dependency, so a newly published
release is never picked up by accident ([why](docs/adr/0003-litellm-for-all-model-calls-pinned-exactly.md)):

```bash
pip install -c https://raw.githubusercontent.com/ian5030560/myMCPs/main/requirements.txt "mymcps[all] @ git+https://github.com/ian5030560/myMCPs.git"
```

**2. Choose your models** in `~/.mymcps/config.toml`. There are no built-in defaults:

```toml
[image]
gen_model  = "openai/gpt-image-2"

[audio]
listen_model     = "gemini/gemini-3.8-flash"
transcribe_model = "openai/whisper-1"

[video]
watch_model = "gemini/gemini-3.8-flash"
```

The model names are examples: use ones your account can access. Give each provider its key in the
same file (or set the standard variable, such as `GEMINI_API_KEY`, as an environment variable):

```toml
[providers.gemini]
api_key = "..."
```

**3. Register a server** with your agent. Use the full path to the command: if you installed into a
virtual environment, a bare `mymcps-video` is not on the agent's `PATH`. `--scope user` makes it
available in every project (the default covers only the current one):

```bash
claude mcp add --scope user video -- C:/path/to/.venv/Scripts/mymcps-video.exe
```

On macOS and Linux that is `/path/to/.venv/bin/mymcps-video`. Keep keys out of the command (`-e KEY=...`
would store them in plain text in `~/.claude.json`); the config file above is enough.

<details>
<summary>Claude Desktop, Codex, remote use</summary>

Use the full path to the command here too. Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "video": { "command": "C:/path/to/.venv/Scripts/mymcps-video.exe" }
  }
}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.video]
command = "C:/path/to/.venv/Scripts/mymcps-video.exe"
```

Over HTTP (`mymcps-video --http --port 8702`) there is **no authentication and no folder
restriction**: anyone who can reach the port can make the server read your files. Use the default
stdio unless you really need HTTP, and then keep it on localhost or behind a proxy that
authenticates.

</details>

### Claude Desktop: one-click bundle (image server only)

Instead of installing Python yourself, Claude Desktop can install the image server from a
`.mcpb` file (an MCP Bundle).

1. Download `mymcps-image-<version>.mcpb` from the project's GitHub Releases page.
2. Open Claude Desktop, go to **Settings → Extensions**, and drag the file in (or double-click it).
3. Fill in the form. Every field is optional: give a key for each vendor you use (Gemini, OpenAI,
   Stability), and optionally pick a config file. With the file field empty the server reads
   `~/.mymcps/config.toml`.
4. Choose your model there, as in step 2 above. The bundle has no built-in model, so at least this is
   needed:

   ```toml
   [image]
   gen_model = "gemini/gemini-3.1-flash-image"
   ```

Keys typed into the form are stored by Claude Desktop; a key in the config file works too.

Things to know:

- **Installing needs internet** (access to pypi.org): the bundle downloads its dependencies during
  installation, from a lock file so every install gets the same versions. Without a connection the
  installation fails with a uv error. Installing took about 20-30 seconds in testing; the first
  start after it took about 30 more, and later starts are faster.
- The bundle is **not signed**, so Claude Desktop may warn you before installing it.
- Tested on Windows x64 only, on a machine that already had [uv](https://docs.astral.sh/uv/)
  installed. macOS (Apple silicon and Intel) and Windows ARM64 are untested.
  On Intel Macs the bundle uses an older `cryptography` release
  ([why](docs/adr/0007-bundle-pins-cryptography-below-the-intel-mac-cutoff.md)).
- Only the image server has a bundle so far. Audio and video use the steps above.

To build it yourself you need [uv](https://docs.astral.sh/uv/) and Node.js:

```bash
python bundle/build.py image --pack     # writes dist/mymcps-image-<version>.mcpb
```

Without `--pack` it only stages the files in `build/bundle-image`.

## What the tools do

### Image

| Tool | |
|---|---|
| `generate_image` | Text to image. Options: `n`, `size`, `quality`. Starts a background job and answers at once with a job id. |
| `edit_image` | Edit an image, optionally with a `mask` and extra `references`. Also a background job. |
| `check_generation_status` | Reports on a job: running, completed (paths and a preview of each image), failed (why) or interrupted. |
| `stability_edit` | Stability operations such as `remove_background`, `erase`, `outpaint` and upscaling. Shown only when a Stability key is set. |

Image generation can take from seconds to a few minutes, longer than some clients wait for a tool, so
`generate_image` and `edit_image` answer at once with a job id and `check_generation_status` returns
the result. Sending the same request again within 10 minutes (`duplicate_window_minutes` in `[image]`)
returns the same job instead of paying twice. Results are saved to the output folder, and a finished
job returns the paths plus a small preview.
A mask is a black-and-white image: **white = change, black = keep**, for every provider.

### Audio

| Tool | |
|---|---|
| `transcribe_audio` | Speech to text, with optional `language` and `timestamps`. |
| `listen_audio` | Answers a question about a recording: who speaks, tone, music, summary, translation. |

Both take a local file or URL and an optional `start`/`end`. Long recordings are handled for you:
transcription is split at silences, while `listen_audio` always sends the whole recording. If the
provider says it is too long, you get its message plus two ways forward (work through it with
`start`/`end`, or transcribe first).

### Video

| Tool | |
|---|---|
| `watch_video` | Answers a question about a video, sound included. Needs a model that reads video (Gemini). |
| `extract_frames` | Gives you frames to look at yourself, by `times` or `count`, or as contact sheets with `grid`. Calls no model. |
| `video_info` | Duration, size, resolution, frame rate, codecs. Calls no model. |

`source` must be a video file or a link to one, not a web page such as YouTube. How long a video can
be depends on the model; if the provider says it is too long you get two ways forward, like audio.
`extract_frames` saves every frame but attaches at most 32 images (`max_returned_frames`), because
images are re-sent on every turn of the conversation.

With `timestamps`, `watch_video` and `listen_audio` cite moments as `[hh:mm:ss]`, counted from the
start of the original file.

## Configuration

Settings come from files only. A server reads, later overriding earlier:

1. `~/.mymcps/config.toml` (shared by all servers),
2. `~/.mymcps/<server>.toml` (optional, one server only),
3. a file you name with `--project-config` (optional). It can choose models and the output folder but
   never providers, endpoints or keys, so it is safe to commit.

`MYMCPS_CONFIG` or `--config` points at one file that replaces layers 1 and 2. A mistake stops the
server at startup and lists every problem, with file, section and field. A server starts even when a
job has no model; the tool then tells you which field to set, and passing `model` in the call always
works. See [config.example.toml](config.example.toml) for every setting.

<details>
<summary>Providers: self-hosted models, keys and endpoints</summary>

A **provider** holds connection details (endpoint, key) and a **model alias** points at it:

```toml
[providers.local]
vendor   = "openai"                    # which API it speaks
api_base = "http://localhost:8000/v1"
api_key  = "${LOCAL_API_KEY}"          # read from the environment; unset means no key

[models.mine]
model    = "openai/qwen"
provider = "local"

[image]
gen_model = "mine"
```

Without a link, a model uses the provider named after its vendor, and then LiteLLM's usual key
variables (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `STABILITY_API_KEY`). A provider with a custom name
such as `local` is used only through an explicit link, so your OpenAI key never reaches your local
server.

</details>

<details>
<summary>Variables and paths</summary>

Any string can use `${NAME}`: the built-ins `${CONFIG_DIR}`, `${TEMP}`, `${SERVER}` and `${CWD}`
(avoid it, it differs per client), then any environment variable. `~` is your home folder. A
relative path is relative to the config file. On Windows use forward slashes or single quotes, since
`"C:\Users"` is a TOML escape error.

</details>

The servers do not restrict which files a tool may read; access control is up to the agent and its
client ([why](docs/adr/0001-servers-do-not-restrict-file-access.md)).

## Development

```bash
python -m venv .venv
.venv\Scripts\activate                    # or: source .venv/bin/activate
pip install -c requirements.txt -e ".[all,dev]"

ruff check .
pytest                                    # mocks only, no API keys needed
pytest -m "not ffmpeg"                    # skip tests that run the bundled ffmpeg
docker compose run --rm --build test      # Linux check (set PYTHON_VERSION for another Python)
```

The suite passes on Windows with Python 3.10. The Docker run on Linux (Python 3.10 and 3.12) was
last done when the suite was much smaller and has not been repeated; macOS has not been checked.

More: [GLOSSARY.md](GLOSSARY.md) (vocabulary), [docs/adr/](docs/adr/) (why things are the way they
are), [docs/manual-testing/](docs/manual-testing/) (checks against real providers) and `.scratch/`
(specs and issues).

## License

MIT
