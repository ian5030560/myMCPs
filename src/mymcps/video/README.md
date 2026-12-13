# mymcps-video

Watch videos and look at their frames. Part of [mymcps](../../../README.md): installation,
configuration and the other servers are described there.

Start it with `mymcps-video` (stdio), or `mymcps-video --http --port 8702`. Choose its model in the
`[video]` section (`watch_model`) of your config file; there is no built-in default.
`extract_frames` and `video_info` call no model and need no `watch_model`.

## Tools

| Tool | |
|---|---|
| `watch_video` | Answers a question about a video, sound included. Needs a model that reads video (Gemini). |
| `extract_frames` | Gives you frames to look at yourself, by `times` or `count`, or as contact sheets with `grid`. Calls no model. |
| `video_info` | Duration, size, resolution, frame rate, codecs. Calls no model. |

- `source` must be a video file or a link to one, not a web page such as YouTube.
- How long a video can be depends on the model. If the provider says it is too long, you get two
  ways forward, like [audio](../audio/README.md): work through it with `start`/`end`, or look at
  frames with `extract_frames`.
- `extract_frames` saves every frame but attaches at most 32 images (`max_returned_frames`), because
  images are re-sent on every turn of the conversation.
- With `timestamps`, `watch_video` cites moments as `[hh:mm:ss]`, counted from the start of the
  original file (the same goes for `listen_audio` in [mymcps-audio](../audio/README.md)).
