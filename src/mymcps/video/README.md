# mymcps-video

Watch videos and look at their frames. Part of [mymcps](../../../README.md): installation,
configuration and the other servers are described there.

Start it with `mymcps-video` (stdio), or `mymcps-video --http --port 8702`. Choose its model in the
`[video]` section (`watch_model`) of your config file; there is no built-in default.
`extract_frames` and `video_info` call no model and need no `watch_model`.

## Tools

| Tool | |
|---|---|
| `watch_video` | Answers a question about a video, sound included, as a background job. Needs a model that reads video (Gemini). |
| `check_video_status` | Reports on a `watch_video` job: running, completed (the full answer and the `.txt` file it was saved to), failed (why), interrupted, or unknown. |
| `extract_frames` | Gives you frames to look at yourself, by `times` or `count`, or as contact sheets with `grid`. Calls no model. |
| `video_info` | Duration, size, resolution, frame rate, codecs. Calls no model. |

- `watch_video` runs as a background job, because a question about a long video can outlast a
  client's wait for a tool; `check_video_status` returns the answer. Problems with the request
  itself (no model set, a model that cannot read video, a bad range, an unreadable file, a failed
  download, an output folder that cannot be written, a video over a provider's fixed length limit)
  are still reported by the call. Answers are saved as `answer-*.txt` in the output folder.
- Sending the same request again while its job runs, or within 10 minutes after it completed
  (`duplicate_window_minutes` in `[video]`), returns the same job instead of paying twice; another
  `prompt` is another request. A failed job can be sent again. `extract_frames` and `video_info`
  still answer directly.
- `source` must be a video file or a link to one, not a web page such as YouTube.
- How long a video can be depends on the model. If the provider says it is too long, you get two
  ways forward, like [audio](../audio/README.md): work through it with `start`/`end`, or look at
  frames with `extract_frames`.
- `extract_frames` saves every frame but attaches at most 32 images (`max_returned_frames`), because
  images are re-sent on every turn of the conversation.
- With `timestamps`, `watch_video` cites moments as `[hh:mm:ss]`, counted from the start of the
  original file (the same goes for `listen_audio` in [mymcps-audio](../audio/README.md)).

## MCP Bundle

This server also comes as a bundle (ffmpeg and Pillow included, so `extract_frames` and `grid` work
without installing anything): see [MCP Bundles](../../../README.md#mcp-bundles) in the README for the
latest release.
