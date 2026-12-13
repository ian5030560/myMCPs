# mymcps-image

Generate and edit images. Part of [mymcps](../../../README.md): installation, configuration and
the other servers are described there.

Start it with `mymcps-image` (stdio), or `mymcps-image --http --port 8701`. Choose its models in the
`[image]` section (`gen_model`, `edit_model`) of your config file; there are no built-in defaults.

## Tools

| Tool | |
|---|---|
| `generate_image` | Text to image. Options: `n`, `size`, `quality`. Starts a background job and answers at once with a job id. |
| `edit_image` | Edit an image, optionally with a `mask` and extra `references`. Also a background job. |
| `check_generation_status` | Reports on a job: running, completed (paths and a preview of each image), failed (why) or interrupted. |
| `stability_edit` | Stability operations such as `remove_background`, `erase`, `outpaint` and upscaling. Shown only when a Stability key is set. |

- `generate_image` and `edit_image` run as background jobs, because a generation can outlast a
  client's wait for a tool; `check_generation_status` returns the result.
- Sending the same request again within 10 minutes (`duplicate_window_minutes` in `[image]`)
  returns the same job instead of paying twice.
- A mask is a black-and-white image: **white = change, black = keep**, for every provider.

## MCP Bundle

This server also comes as a bundle: see [MCP Bundles](../../../README.md#mcp-bundles) in the
README for the latest release.
