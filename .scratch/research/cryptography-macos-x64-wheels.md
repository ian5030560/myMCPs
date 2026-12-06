# cryptography has no macOS Intel wheel in the bundle lock

Research date: 2026-12-05. Read-only. Sources: PyPI JSON API, pyca/cryptography changelog and docs, uv docs, Anthropic help pages. Page content was treated as data. "Unverified" marks anything I did not confirm in a primary source.

## Summary

- Confirmed: `cryptography==50.0.2` publishes only `macosx_11_0_arm64` wheels for macOS (no x86_64, no universal2).
- This is deliberate upstream: the last release with Intel macOS wheels (universal2) is `48.0.1` (2026-06-09). `49.0.0` (2026-06-12) removed x86_64 macOS support.
- The dependency comes from `mcp` 2.3.0 (`pyjwt[crypto]>=2.10.1`), NOT from litellm 1.104.0. litellm only requires `cryptography` under its `proxy` extra.
- Options: constrain `cryptography<=48.0.1` (older, Intel-capable; one known CVE in a function this project does not appear to use), or restrict the bundle to platforms with wheels. uv `required-environments` will probably not make `uv lock` fail for cryptography, because it has an sdist.
- Anthropic's first-party page says the macOS Claude Desktop build supports Intel Macs; no end-of-support notice found. The other 18 compiled packages checked all have cp310 macOS Intel (or universal2) wheels.

## 1. Is the wheel gap real, and when did it start

- https://pypi.org/pypi/cryptography/50.0.2/json lists wheels plus an sdist. macOS files: `cp311-abi3-macosx_11_0_arm64`, `cp39-abi3-macosx_11_0_arm64`, `cp314-cp314t-macosx_11_0_arm64`, `cp315-abi3.abi3t-macosx_11_0_arm64`, `pp311-...-macosx_11_0_arm64`. No `x86_64` or `universal2`. An sdist (`cryptography-50.0.2.tar.gz`) exists. Upload dates 2026-09-30.
- I scanned every release in https://pypi.org/pypi/cryptography/json for `macosx...(x86_64|universal2)` files:
  - 48.0.1 (2026-06-09): `cryptography-48.0.1-cp39-abi3-macosx_10_9_universal2.whl` (also cp311-abi3 and cp314t).
  - 49.0.0 (2026-06-12), 50.0.0, 50.0.1, 50.0.2, 51.0.0, 51.0.1 (2026-12-04): arm64 macOS wheels only.
  - 45.0.0 (yanked) also shows 0, which is not relevant.
- Changelog (raw: https://raw.githubusercontent.com/pyca/cryptography/main/CHANGELOG.rst, also https://cryptography.io/en/latest/changelog/):
  - 46.0.0 (2025-09-16): "Support for `x86_64` macOS (including publishing wheels) is deprecated and will be removed in two releases. We will switch to publishing an `arm64` only wheel for macOS."
  - 47.0.0 (2026-04-24): same deprecation repeated, "will be removed in the next release".
  - 49.0.0 (2026-06-12): "**BACKWARDS INCOMPATIBLE:** Support for `x86_64` macOS has been removed. We now only publish `arm64` wheels for macOS."
  - So the drop was announced in the changelog about nine months before it happened. I did not find a separate blog post or discussion; the changelog is the announcement.
- https://github.com/pyca/cryptography/issues/15802 (closed not planned, 2026-10-12): a user asked for an upstream-endorsed Intel macOS wheel for 50.0.2. Maintainer reaperhulk: "We will not upload any wheels we don't produce ourselves." So no Intel wheels will come back for current releases.

## 2. Docs on installing on Intel macOS

- https://cryptography.io/en/latest/installation/: the page does not mention Intel Macs or macOS x86_64 at all. It says it "ships statically-linked wheels for macOS, Windows, and Linux", and the only macOS platform tested is "ARM64 macOS 26 Tahoe".
- Building from source on macOS: Xcode command line tools, Rust (minimum 1.85.0 at the time of reading), and OpenSSL from Homebrew or MacPorts. "Cryptography does not support the OpenSSL/LibreSSL libraries Apple ships."
- There is no stated support policy for x86_64 macOS beyond the changelog's "removed". Building from source is not an option for a bundle run by `uv run --frozen` on a user's machine (no Rust or OpenSSL expected there).

## 3. Is cryptography required on the installed path

- https://pypi.org/pypi/pyjwt/2.15.1/json `requires_dist`:
  - `typing_extensions>=4.0; python_version < "3.11"`
  - `cryptography>=3.4.0; extra == "crypto"`
  - So it is an extra, pulling in only `cryptography>=3.4.0`.
- https://pypi.org/pypi/mcp/json (version 2.3.0, the pinned one) `requires_dist` contains `pyjwt[crypto]>=2.10.1`, with no marker or extra. This is the unconditional path. `requirements.txt` agrees: `pyjwt==2.15.1  # via mcp`, `cryptography==50.0.2  # via pyjwt`.
- https://pypi.org/pypi/litellm/1.104.0/json: the base (non-extra) `requires_dist` has no pyjwt and no cryptography (it lists fastuuid, filelock, httpx, openai, python-dotenv, pyyaml, packaging, importlib-metadata, tiktoken, tokenizers, huggingface-hub, click, jinja2, aiohttp, pydantic, pydantic-settings, jsonschema, boto3). The only mentions are `pyjwt<3.0,>=2.13.0; extra == "proxy"` and `cryptography<51.0,>=49.0.0; extra == "proxy"`. These are not installed unless `litellm[proxy]` is requested. (So my brief's "litellm -> pyjwt[crypto]" path is wrong; mcp is the source.)
- Whether `mcp` uses the crypto features at runtime in this project (OAuth with RS256 and so on): unverified; I did not read mcp's source.

## 4. Options

### (a) Pin an older cryptography
- Newest release with an Intel macOS wheel: **48.0.1, 2026-06-09** (`cp39-abi3-macosx_10_9_universal2`, which covers cp310). It also has Windows and Linux wheels (50.0.2 has all of them, so no loss there; 48.0.1 Windows/Linux wheels not individually checked).
- Constraints: pyjwt needs `cryptography>=3.4.0`; mcp adds nothing; litellm's base metadata has no cryptography requirement (its `proxy` extra wants `>=49,<51`, not installed). So `cryptography<=48.0.1` (or `==48.0.1`) satisfies the whole path.
- Cost: the changelog lists one SECURITY ISSUE after 48.0.1 in 50.0.0 (2026-07-31): CVE-2026-69247, in `pkcs7_decrypt_der` and variants (Bleichenbacher oracle). JWT use does not call it. I read only the changelog, not the GitHub advisory database; other advisories are unverified. The project would also trail upstream, which conflicts a little with its stance of exact pinning for supply-chain reasons (it is still an exact pin, only older).
- Lock mechanics: add `cryptography<=48.0.1` (or `==48.0.1`) to uv `constraint-dependencies`, or pin it in `requirements.txt` via pip-compile. This applies to all platforms.

### (b) uv features
- `constraint-dependencies` (https://docs.astral.sh/uv/reference/settings/#constraint-dependencies): "Constraints to apply when resolving the project's dependencies." Per https://docs.astral.sh/uv/concepts/resolution/, constraints "narrow the set of acceptable versions" and "only take effect if a requested package is already pulled in". Right tool for capping cryptography.
- `override-dependencies` (settings reference): "Overrides are used to force selection of a specific version of a package". Resolution docs: uv "will ignore all declared requirements" on the overridden package and use the override instead. Could in theory replace `pyjwt[crypto]` with `pyjwt` and drop cryptography entirely; unverified whether mcp needs it at runtime, and it is more invasive than a constraint.
- `environments` (settings reference): "A list of supported environments against which to resolve dependencies." Docs example restricts the lock to macOS and excludes Windows/Linux. Entries must be disjoint. It narrows what is locked; Intel macOS could be left out of the lock. What `uv run --frozen` does on an excluded platform is unverified.
- `required-environments` (settings reference): "A list of required platforms, for packages that lack source distributions." Resolution docs: used "to ensure that the resulting resolution contains wheels for specific platforms" and "fails if no such wheels are available". The docs frame this for packages WITHOUT an sdist (PyTorch is the example). cryptography has an sdist, so I expect uv to accept the sdist and the lock to succeed instead of failing. That is an inference from the docs, not tested (nothing was installed or run). Listing `sys_platform == 'darwin' and platform_machine == 'x86_64'` is therefore not a reliable gap detector for this package. The project's own wheel check remains the gate.

### (c) Does Anthropic still support Claude Desktop on Intel Macs
- https://support.claude.com/en/articles/12611117-deploy-claude-desktop-for-macos: "The Universal build is compatible with both Intel and Apple Silicon machines and supports all Mac hardware." Download is listed as "Universal (x64 or arm64) Claude PKG".
- https://support.claude.com/en/articles/10065433-install-claude-desktop: macOS requirement "macOS 13 (Ventura) or higher". The page does not mention Intel or Apple silicon and has no end-of-support notice.
- A search summary (not read in full, unverified) mentions a third-party-docs page at https://claude.com/docs/third-party/claude-desktop/installation with separate Intel and Apple silicon installers and macOS 14 as the minimum. The two Anthropic pages disagree on macOS 13 vs 14 if that summary is right.
- Conclusion: as of today first-party pages still treat Intel Macs as supported; no announced end date found. Intel Mac users are therefore a real audience for the bundle.

### (d) Other
- Bundle manifest platform restriction (MCPB `compatibility.platforms`): not checked in this note; see `mcpb.md` if relevant.
- Downstream workarounds found in search results (third-party wheels built from the sdist, capping `cryptography<49` on Intel only) are community repos, not primary sources; not evaluated.

## 5. Other compiled packages (cp310, macOS Intel or universal2, at the pinned version)

Checked via `https://pypi.org/pypi/<name>/<version>/json` against `requirements.txt`; all have a matching wheel: pydantic-core 2.50.0, pillow 12.3.0, tiktoken 0.14.0, tokenizers 0.23.2 (cp310-abi3 x86_64), hf-xet 1.7.0 (cp38-abi3 x86_64), jiter 0.17.0, rpds-py 0.30.0, regex 2026.9.29, aiohttp 3.14.4, yarl 1.25.1, multidict 6.9.1, frozenlist 1.8.0, propcache 0.5.4, cffi 2.1.1, markupsafe 3.0.4, pyyaml 6.0.3, fastuuid 0.14.0, charset-normalizer 3.5.2. (orjson is not pinned.) This matches the project's own finding: only cryptography is missing.

## Which option the evidence favours

Capping `cryptography` at 48.0.1 through uv `constraint-dependencies` is the only option that keeps all three platforms installable from wheels while still pinning exactly. Its known cost is one CVE (2026-07-31 fix) in an API that JWT handling does not touch, plus not receiving later fixes; the project should record this trade-off in an ADR if chosen. Dropping Intel macOS from the bundle is the alternative if the project prefers current cryptography, but Anthropic's pages still list Intel as supported, so that would shrink the audience. Check before choosing: whether mcp 2.3.0 needs cryptography at runtime (would make an override viable), and what `uv run --frozen` does on a platform missing from the lock.
