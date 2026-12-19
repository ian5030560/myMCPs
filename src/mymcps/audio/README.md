# mymcps-audio

Transcribe and listen to audio. Part of [mymcps](../../../README.md): installation, configuration
and the other servers are described there.

Start it with `mymcps-audio` (stdio), or `mymcps-audio --http --port 8703`. Choose its models in the
`[audio]` section (`transcribe_model`, `listen_model`) of your config file; there are no built-in
defaults.

## Tools

| Tool | |
|---|---|
| `transcribe_audio` | Speech to text, with optional `language` and `timestamps`. |
| `listen_audio` | Answers a question about a recording: who speaks, tone, music, summary, translation. |

- Both tools take a local file or URL and an optional `start`/`end`.
- Long recordings are handled for you: `transcribe_audio` splits at silences, while `listen_audio`
  always sends the whole recording.
- If the provider says a recording is too long, you get its message plus two ways forward: work
  through it with `start`/`end`, or transcribe first.
- With `timestamps`, moments are cited as `[hh:mm:ss]`, counted from the start of the original file
  (the same goes for `watch_video` in [mymcps-video](../video/README.md)).

## MCP Bundle

This server also comes as a bundle: see [MCP Bundles](../../../README.md#mcp-bundles) in the
README for the latest release.
