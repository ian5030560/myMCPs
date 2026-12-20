# Media questions share one template in the core

`listen_audio` and `watch_video` both ask a model one question about one whole file, and their two implementations ran the same steps: resolve the model and check what it reads, look up the vendor's limits, prepare the file, send it inline or upload it through the Files API, ask, then turn too-long errors into advice, reject an empty answer, and shift cited times by `start`. The copies had drifted. Only video waited for an uploaded file to become active (LiteLLM's Gemini upload returns before the file can be used), only video checked the Files API's largest file, and audio refused an oversized file for a vendor without a Files API while video sent it. Both now subclass one base class in the core, which owns the order of the steps; each server fills in four hooks: the message when a model cannot read the medium, its vendor limits, how its file is prepared, and how its file is put inline in a request. The core still names no server (ADR 0004): it defines the hooks and the servers implement them.

## Considered Options

- **A shared function for the inline-or-upload step only, called by each server** (composition): each tool's method would still read top to bottom, but every other step would stay duplicated and free to drift again, which is how the copies diverged in the first place. Rejected in favour of the template, accepting that the flow is read in the base class rather than in each server.
- **Refuse an oversized file before the call when the vendor has no Files API** (what audio did, following ADR 0005's "otherwise fails", which this decision overrides; ADR 0005 carries an update saying so): it fails before anything is sent, but it trusts the limits table over the vendor. Rejected: the file is sent, as the video spec already said.
- **Recognise a "request too large" error by its wording** and give it its own error class: LiteLLM 1.104.0 has no reliable marker for it (`BadRequestError` always reports status 400, only the OpenAI path keeps a 413, Gemini's payload-size check does not match the body Gemini returns, and "Request too large" is taken as a rate limit). Rejected.

## Consequences

- A file over the vendor's inline limit, for a vendor without a Files API, is sent anyway. Only on that path, a provider error gets the file's size, the table's limit, and the way forward appended, worded conditionally ("if the error is about size"), because the cause cannot be confirmed. A vendor not in the table, or a limit not set, still means nothing is refused and nothing is added.
- Audio now waits for an uploaded file to become active, with the same polling interval and timeout as video.
- A recording or video longer than the vendor's cap raises one core error; the base class adds the vendor and the subclass's advice, as it does for the provider's own too-long error.
- An exception to the flow in one server means a new hook or an override of the template; the base class should not grow switches for one server.

## Update (2026-12-18): checks and the call are split for jobs

ADR 0010 adds a plan step to the template: the checks run in the tool call and return the job's plan, and the rest of the steps run in the job. `ask()` still runs both in one go, which is what `watch_video` uses.

## Update (2026-12-20): `prepare` is replaced by `open` and `prepared`

The hook "how its file is prepared" is now two hooks, one for each half of the split above: `open` checks the file and the range (the tool call) and `prepared` cuts or compresses it to send (the job). Both are required; `video` was the last server to give the single `prepare`, and it now gives the two, so the template has one flow. A class that forgets a hook cannot be built. `ask()` still runs both halves in one go, which is what the tests and anything that wants the text directly use; both `listen_audio` and `watch_video` run as jobs through `plan()` (ADR 0010).
