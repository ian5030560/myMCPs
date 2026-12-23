# mymcps

MCP servers that give AI agents media abilities (today: images, video and audio), sharing one configuration language. This glossary covers that shared vocabulary.

## Language

**Server**:
One program an agent connects to, known by one short name (`image`, `video`, `audio`) everywhere in configuration.
_Avoid_: Service, function, tool (a tool is one thing a server offers)

**Purpose**:
A job a server needs a model for, such as `image`'s `gen` or `audio`'s `transcribe`; each is configured as `<purpose>_model` in that server's section.
_Avoid_: Role, task, default model

### Models and connections

**Vendor**:
The company or API family that serves a model, written as the part of a model string before the slash (`openai`, `gemini`, `stability`).
_Avoid_: Vendor prefix, provider prefix

**Provider**:
A named set of connection details (which vendor's API it speaks, where requests go, which key they carry) that several models share. Every model has exactly one provider; one named after a vendor applies to all of that vendor's models, any other only to models that link to it.
_Avoid_: Backend, endpoint profile, connection

**Model alias**:
A short name for a model string, optionally linked to a provider.
_Avoid_: Model name, preset, profile

**Raw model string**:
A `vendor/model` identifier given directly instead of through a model alias.
_Avoid_: Model id, bare model

### Configuration layers

**Global layer**:
The user's own config: a shared file for all servers plus an optional server file for each. It alone defines providers and keys.
_Avoid_: User config, system config, base config

**Server file**:
The part of the global layer that applies to one server only.
_Avoid_: Function file, per-server config

**Project layer**:
An optional config file named explicitly when a server is registered, which can choose models and output locations for one project but can never change where data is sent.
_Avoid_: Local config, workspace config

**Built-in variable**:
A `${NAME}` placeholder defined by the config language itself (config folder, working directory, temp folder, server name), as opposed to an environment variable.
_Avoid_: Path variable, placeholder, macro

### Distribution

**Bundle**:
One server packed as a single `.mcpb` file (an MCP Bundle) that a client installs as a unit; today the `image`, `audio` and `video` servers have one. It carries the server's source, a manifest, and a lock file, and its dependencies are installed on the user's machine when the client installs it. Built by `bundle/build.py`; it pins versions like `requirements.txt` except for the exceptions recorded in an ADR.
_Avoid_: Extension (one client's word for an installed bundle), package (the Python package `mymcps`), installer

### Image editing

**Mask**:
A black-and-white image the same shape as the image being edited; white marks the area to change and black the area to keep.
_Avoid_: Stencil, alpha map

**Job**:
One model call running in the background: an image generation or edit, a transcription, or a question about a recording or a video. The tool answers at once with the job's id, and the server's status tool reports whether it is running, completed (with the result), failed (with the reason) or interrupted (the server that ran it stopped). The same request sent again within a few minutes is the same job.
_Avoid_: Task (a different feature of the MCP protocol), request

### Audio

**Transcript**:
The text that transcription produces from speech, optionally with a timestamp before each segment.
_Avoid_: Caption, subtitle

**Segment**:
A short timed piece of a transcript as the model returns it, with its start time.
_Avoid_: Chunk, fragment

**Chunk**:
A piece cut from a longer recording so that each request stays within a vendor's limits.
_Avoid_: Segment, part, slice

### Video

**Frame**:
A still image taken from a video at one point in time.
_Avoid_: Screenshot, snapshot, thumbnail
