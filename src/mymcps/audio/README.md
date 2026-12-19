# mymcps-audio

Transcribe and listen to audio. Part of [mymcps](../../../README.md): installation, configuration
and the other servers are described there.

Start it with `mymcps-audio` (stdio), or `mymcps-audio --http --port 8703`. Choose its models in the
`[audio]` section (`transcribe_model`, `listen_model`) of your config file; there are no built-in
defaults.

## Tools

| Tool | |
|---|---|
| `transcribe_audio` | Speech to text, with optional `language` and `timestamps`. Starts a background job and answers at once with a job id. |
| `listen_audio` | Answers a question about a recording: who speaks, tone, music, summary, translation. Also a background job. |
| `check_audio_status` | Reports on a job: running, completed (the full transcript or answer and the `.txt` file it was saved to), failed (why), interrupted, or unknown. |

- Both tools take a local file or URL and an optional `start`/`end`.
- `transcribe_audio` and `listen_audio` run as background jobs, because a long recording can
  outlast a client's wait for a tool; `check_audio_status` returns the result. Problems with the
  request itself (no model set, a bad range, an unreadable file, a recording over a provider's fixed
  length limit) are still reported by the call. Results are saved as `transcript-*.txt` and
  `answer-*.txt` in the output folder.
- Sending the same request again while its job runs, or within 10 minutes after it completed
  (`duplicate_window_minutes` in `[audio]`), returns the same job instead of paying twice; another
  `prompt` is another request. A failed job can be sent again.
- Long recordings are handled for you: `transcribe_audio` splits at silences, while `listen_audio`
  always sends the whole recording.
- If the provider says a recording is too long, you get its message plus two ways forward: work
  through it with `start`/`end`, or transcribe first.
- With `timestamps`, moments are cited as `[hh:mm:ss]`, counted from the start of the original file
  (the same goes for `watch_video` in [mymcps-video](../video/README.md)).

## MCP Bundle

This server also comes as a bundle: see [MCP Bundles](../../../README.md#mcp-bundles) in the
README for the latest release.
