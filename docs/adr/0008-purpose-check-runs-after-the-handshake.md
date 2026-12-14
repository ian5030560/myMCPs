# The purpose check runs after the handshake

Each server warns when a configured purpose's model is known to be the wrong kind (for example `gpt-4o` as `gen_model`). The check reads LiteLLM's model table, and reading it imports all of `litellm`. The check used to run before the server answered the handshake, so with any model configured the client waited for that import. Measured on Windows in a fresh environment installed by uv (no `.pyc` files yet): 34.8 seconds to the `initialize` reply on the first start and 12 seconds on the next, against about 3 to 6 seconds for importing the server without `litellm`. Claude Desktop logged about 30 seconds after installing the bundle (issue #16). Some clients give up on a server that takes about 60 seconds to start.

The check now runs in a background thread that starts when the server starts serving. The handshake no longer waits for it; the warnings, their wording and their rules are unchanged and still go to stderr, a few seconds later than before.

## Considered Options

- **Check the first time a purpose is used** (in `list_models` or a tool call): startup would not load `litellm` at all, but a warning would appear only when the purpose is used, possibly never, and the first model call would wait for the whole import instead. Rejected.
- **Compile bytecode at install** (`UV_COMPILE_BYTECODE`): shortens only the first start, the import itself stays in the handshake, and whether the client passes the variable to its install step is not known.
- **Read the model table without importing `litellm`**: the table is a JSON file inside the package, but reading it ourselves would tie us to a file layout LiteLLM does not promise (ADR 0003 keeps LiteLLM behind one module).

## Consequences

- A warning can appear after the client has already listed the tools. In Claude Desktop stderr goes to a log file either way.
- `litellm` is still loaded at startup when a model is configured, only off the handshake's path; a tool call that arrives before the import finishes waits for it (no longer than before). A server with no models configured loads nothing, as before.
- The thread is a daemon thread, so a server that is closed while the import runs exits at once.
