---
status: accepted
---

# Model calls are a core template; servers pass a callback

The core provides the code for problems every server has; code only one server needs lives in that server. Where a shared problem has a per-server part, the core provides a template and the server fills it in, as it already does for media questions (ADR 0009) and jobs (ADR 0006). Calling a model is such a problem. The shared part is: LiteLLM loaded lazily with stdout redirected, `timeout=600` and `max_retries=0`, the provider's `api_key`, `api_base` and `extra`, and LiteLLM's errors translated into `ToolError`s. The per-server part is which LiteLLM function is called and how its answer is read. Until now `LLMClient` had one method per kind of call (`generate_image`, `edit_image`, `transcribe`) and `core/responses.py` had their result types (`GeneratedImage`, `Transcription`), although only one server uses each. A server that needs a new kind of call, text to speech say, would have to change the core, which ADR 0004 rules out.

`LLMClient.call(model, request)` takes a callback instead. The callback is given LiteLLM with the model already bound: every function called through it carries `model=`, the call defaults and the provider settings, so a server cannot leave them out. The core runs the callback inside its error translation and returns what the callback returns:

```python
raw = await ctx.llm.call(model, lambda llm: llm.aimage_generation(prompt=prompt, n=n))
```

The server turns the raw answer into its own types. The core keeps a small reader for LiteLLM's answers, which are objects or dicts depending on the vendor and the version, so a server reads fields by name and does not handle both shapes itself.

## Considered Options

- **Keep one method per kind of call in the core**: each method is typed and the core alone knows LiteLLM's functions and answers, but every new kind of call is a change to the core.
- **An `Operation` value that a server declares** (a LiteLLM function name and a converter) and passes to `call`: the same protections, but one more type per call, and a loop (Stability's one image per request) becomes several `call`s. Rejected for the callback, which is shorter and can hold the whole loop.
- **A callback given the LiteLLM module itself**: the simplest, but each server would have to add the call defaults and the provider settings, and one that forgets `max_retries=0` lets the vendor bill retries the agent does not know about. Rejected.

## Consequences

- Only `core/llm.py` imports `litellm` (ADR 0003): a server calls LiteLLM's functions by name through the bound object and never imports the package.
- Servers now know LiteLLM's function names, their parameters and the fields of their answers. Before, only `core/responses.py` did. A LiteLLM upgrade must therefore be checked against each server's calls as well. A misspelt function name fails when it is called, so a test checks that every function the servers call exists in the pinned LiteLLM.
- The calls whose arguments do not take `model=` (`upload_file`, `file_state`, `delete_file`) and `complete`, which removes Gemini's stray "thought" prefix and is used by both media questions, stay as `LLMClient` methods.
- `GeneratedImage` moves to `image/` and `Transcription`, `Segment` and `Word` move to `audio/`. `generate_image`, `edit_image` and `transcribe` leave `LLMClient`.
