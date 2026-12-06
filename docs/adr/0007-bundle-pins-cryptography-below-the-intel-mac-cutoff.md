# The bundle pins cryptography to 48.0.1 so Intel Macs install from wheels

The MCP Bundle installs its dependencies on the user's machine with `uv run --frozen`, so every pinned package must come as a prebuilt wheel on each supported platform; building from source needs a compiler toolchain a user does not have. `cryptography` stopped publishing macOS Intel (x86_64) wheels with 49.0.0 (deprecated in 46.0.0; upstream closed the request to keep them as "not planned"). 48.0.1 (2026-06-09) is the last release that has one. `cryptography` reaches the bundle through `mcp` -> `pyjwt[crypto]`, not through LiteLLM (LiteLLM needs it only under its `proxy` extra). Anthropic's own pages still list Intel Macs as supported by Claude Desktop, so dropping them would shrink the audience for one transitive dependency.

So the bundle's lock is made with `cryptography` pinned to 48.0.1 (`BUNDLE_PIN_OVERRIDES` in `bundle/build.py`, written into the staged `pyproject.toml` as a uv constraint). Everything else in the bundle stays exactly as in `requirements.txt`. `requirements.txt` itself, and so every pip installation, keeps the current release (ADR 0003): the override applies to the bundle only. The build's wheel check (`check_wheels`) is what makes this visible: without the override it fails on `cryptography` for macOS x64.

## The known cost

48.0.1 is affected by three published advisories that later releases fix (GitHub Advisory Database, checked 2026-12-05):

- GHSA-m2h6-j472-rp4c / CVE-2026-69248 (medium): the X.509 verifier accepts a wildcard DNS name that escapes a sub-CA's permitted names. Fixed in 49.0.0.
- GHSA-jwv3-5hgf-82ww / CVE-2026-69249 (high): duplicate self-signed intermediates make X.509 path building exponentially slow (denial of service). Fixed in 49.0.0.
- GHSA-g6cj-pr64-35w5 / CVE-2026-69247 (high): PKCS#7 `EnvelopedData` decryption is a Bleichenbacher oracle. Fixed in 50.0.0.

All three are in code that the servers and their dependencies do not call. In the installed packages the only uses of `cryptography` are `jwt` (signing and verifying with RSA keys), `mcp.server.request_state` (AES-GCM), LiteLLM's `app_crypto` (AES-GCM) and OCI request signing (RSA), plus loading a PEM certificate in LiteLLM's proxy JWT handler, which the servers never import. None calls the X.509 chain verifier or the PKCS#7 decrypt functions. This is a reading of the installed code on 2026-12-05, not a guarantee: it holds only while that stays true.

The bundle will also not receive later `cryptography` fixes until this decision is revisited.

## Revisit when

- `cryptography` publishes macOS Intel wheels again, or Anthropic stops supporting Intel Macs in Claude Desktop (then drop the override, or drop macOS x64 from the platform list).
- `mcp`, LiteLLM or this project starts using X.509 verification or PKCS#7 decryption.
- A new advisory affects an API the bundle does use.
- The build's wheel check fails on another package: do not add it to the override table without the same analysis.

## Considered Options

- **Drop macOS Intel from the bundle's platforms** and keep `cryptography` current: no known vulnerable code is shipped, but Intel Mac users cannot install the bundle, and Anthropic still supports them. This is the fallback if the cost above stops being acceptable.
- **List `cryptography` as a known exception in the wheel check:** an Intel Mac would then compile it from source (Rust and OpenSSL needed) or fail at first start, which is what the check exists to prevent.
- **Override `pyjwt` so the `crypto` extra is not installed** (uv `override-dependencies`): removes the package, but `mcp.server.request_state` imports it directly, so the server could fail to start; riskier than pinning an older release.
- **Restrict the lock with uv `required-environments`:** documented for packages without an sdist; `cryptography` has one, so it would probably not make the lock fail. Not tested, and it does not make a wheel appear.

Sources and the version-by-version evidence: `.scratch/research/cryptography-macos-x64-wheels.md`.
