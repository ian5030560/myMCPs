# mymcps

Image, audio and video tools for AI agents (Claude Code, Claude Desktop, Codex, ...), as MCP
servers. Any model that [LiteLLM](https://docs.litellm.ai/) supports works: you pick it with a
`provider/model` string.

| Server | Tools | Providers tried so far |
|---|---|---|
| [`mymcps-image`](src/mymcps/image/README.md) | `generate_image`, `edit_image`, `stability_edit` | Gemini, Stability (OpenAI untested) |
| [`mymcps-audio`](src/mymcps/audio/README.md) | `transcribe_audio`, `listen_audio`, `check_audio_status` | Gemini (OpenAI transcription untested) |
| [`mymcps-video`](src/mymcps/video/README.md) | `watch_video`, `check_video_status`, `extract_frames`, `video_info` | Gemini |

Every server also has `list_models`, which shows which model each job uses. It never shows keys.
What each server's tools do is described in the README next to its code (linked above).

## Quick start

**1. Install** (Python 3.10+). The constraints file pins every dependency, so a newly published
release is never picked up by accident ([why](docs/adr/0003-litellm-for-all-model-calls-pinned-exactly.md)):

```bash
pip install -c https://raw.githubusercontent.com/ian5030560/myMCPs/main/requirements.txt "mymcps[all] @ git+https://github.com/ian5030560/myMCPs.git"
```

The test suite runs on Linux and Windows with Python 3.10 and 3.12 (GitHub Actions); checks against
real providers were done on Windows 11 only. macOS has not been checked.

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

**3. Register a server** with your agent. `--scope user` makes it available in every project (the
default covers only the current one):

```bash
claude mcp add --scope user video -- mymcps-video
```

If the agent cannot find the command, give it the full path instead. Keep keys out of the command
(`-e KEY=...` would store them in plain text in `~/.claude.json`); the config file above is enough.

<details>
<summary>Claude Desktop, Codex, remote use</summary>

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "video": { "command": "mymcps-video" }
  }
}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.video]
command = "mymcps-video"
```

Over HTTP (`mymcps-video --http --port 8702`) there is **no authentication and no folder
restriction**: anyone who can reach the port can make the server read your files. Use the default
stdio unless you really need HTTP, and then keep it on localhost or behind a proxy that
authenticates.

</details>

## MCP Bundles

Some servers are also packed as an [MCP Bundle](https://github.com/modelcontextprotocol/mcpb)
(`.mcpb`), one file per server. The install form has one optional field, the configuration file
(empty means `~/.mymcps/config.toml`). Put your models and API keys in that file, and write the key
itself (`api_key = "..."`): Claude Desktop does not pass system environment variables to the
extension, so `${GEMINI_API_KEY}` would find nothing. The latest version of each:

- [mymcps image, audio and video 0.3.0](https://github.com/ian5030560/myMCPs/releases/tag/v0.3.0)

What changed in each version: [CHANGELOG.md](CHANGELOG.md).

## Configuration

Settings come from files only. A server reads, later overriding earlier:

1. `~/.mymcps/config.toml` (shared by all servers),
2. `~/.mymcps/<server>.toml` (optional, one server only),
3. a file you name with `--project-config` (optional). It can choose models and the output folder but
   never providers, endpoints or keys, so it is safe to commit.

`MYMCPS_CONFIG` or `--config` names one file that replaces layers 1 and 2. A mistake stops the
server at startup and lists every problem. See [config.example.toml](config.example.toml) for every
setting.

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

## Development

```bash
pip install -c requirements.txt -e ".[all,dev]"

ruff check .
pytest                                    # mocks only, no API keys needed
pytest -m "not ffmpeg"                    # skip tests that run the bundled ffmpeg
docker compose run --rm --build test      # Linux check (set PYTHON_VERSION for another Python)
```

## License

MIT
