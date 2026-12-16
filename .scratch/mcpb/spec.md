Status: ready-for-agent

# MCP Bundle (`.mcpb`) support, starting with the image server

Research behind this spec: `.scratch/research/mcpb.md` and `.scratch/research/mcpb-python-packaging.md`. Where a fact below is marked "unverified", no first-party source answers it and the prototype phase must measure it.

## Problem Statement

A user who wants the image tools in Claude Desktop has to install Python, create a virtual environment, run pip with a constraints file, find the full path of the command, and edit a JSON configuration file by hand. Anyone who does it the obvious way puts the API key in the client's configuration in plain text, registers the server for one project only, or writes a bare command name that the client cannot find because the package lives in a virtual environment. These steps are exactly what a person who does not live in a terminal will not do, so the tools never reach them.

## Solution

Ship the image server also as an MCP Bundle (`.mcpb`): one file the user double-clicks, or installs from the extensions settings of Claude Desktop. The client then shows a small form for the three API keys and an optional configuration file, stores the keys in the operating system's credential store, and starts the server. The client's own `uv` fetches Python and the dependencies the first time the server starts, so the user needs nothing installed beforehand. Models are still chosen in the user's `config.toml`, exactly as for pip users, so there is one configuration language, not two.

pip stays the primary way to install; the bundle is an additional route. The first bundle is `image`; `video` and `audio` follow the same pattern once the first one works. The work is split into a prototype phase that proves the approach on a real Claude Desktop, then a build phase that makes bundles reproducible.

## User Stories

1. As a Claude Desktop user without Python, I want to install the image server by opening one file, so that I do not need a terminal.
2. As a Claude Desktop user, I want a form that asks for my Gemini, OpenAI and Stability keys, so that I do not edit a JSON file.
3. As a Claude Desktop user, I want my API keys kept in the operating system's credential store, so that they are not stored in plain text in a client configuration file.
4. As a user with only a Gemini key, I want to leave the OpenAI and Stability fields empty, so that I am not forced to create accounts I do not need.
5. As a user who left the Stability key empty, I want `stability_edit` to be absent, so that I am not offered a tool that cannot work.
6. As a user who left a key empty, I want the server to treat it as "no key" and say so in `list_models`, so that I am not told a placeholder text is my key.
7. As a user, I want to choose my models in `~/.mymcps/config.toml`, so that the same file works for the bundle and for a pip install.
8. As a user who installed the bundle but has not written `config.toml` yet, I want the existing error that names the missing `gen_model` field, so that I know exactly what to add.
9. As a user, I want the README to show a three-line configuration example for the bundle, so that I can finish setup in a minute.
10. As a user who keeps my configuration somewhere else, I want a file picker in the form for the configuration file, so that I can point the server at it without environment variables.
11. As a user who leaves the configuration file field empty, I want the server to read the shared `~/.mymcps/config.toml`, so that the default just works.
12. As a user, I want the bundle to start in the same way on Windows and macOS, so that the instructions do not differ.
13. As a Windows user, I want the server to start without being blocked by Smart App Control, so that I do not have to turn a security feature off.
14. As a Windows user who installed Claude Desktop from the Microsoft Store, I want the server to work despite the store's file-system virtualisation, so that it does not fail on every launch.
15. As a user, I want the dependency versions inside the bundle to be exactly the ones the project pinned, so that a newly published (possibly malicious) release is never picked up.
16. As a maintainer, I want the bundle's lock file to be derived from the project's pinned requirements, so that there is one source of truth for versions (ADR 0003).
17. As a maintainer, I want a check at build time that every pinned dependency has a ready-made wheel on each supported platform, so that a missing wheel is found by me, not by a user at first launch.
18. As a maintainer, I want to measure how long a cold first launch takes, so that I know whether it fits the client's 60 second start-up limit before anyone depends on it.
19. As a maintainer, I want a bundle that fails its first launch to leave a clear trace, so that I can tell a slow install from a broken one.
20. As a maintainer, I want to record which uv command Claude Desktop really runs and which `litellm` version ends up installed, so that the supply-chain protection of ADR 0003 is known to hold (or known not to) inside a bundle.
21. As a maintainer, I want a build command that produces the bundle, so that releases do not depend on hand-edited files.
22. As a maintainer, I want the build to refuse to include secrets, virtual environments, tests or caches, so that nothing private ships in a public file.
23. As a maintainer, I want the bundle's version to be traceable to the package version it was built from, so that a bug report can name what the user runs.
24. As a maintainer, I want bundles published as release files on the project's GitHub page, so that there is a download link without any new infrastructure.
25. As a maintainer, I want the three servers to share one source tree and one lock, so that I do not maintain three forks.
26. As a maintainer, I want a bundle to install only the dependency group of its own server, so that the image bundle does not download ffmpeg and audio tooling it never uses.
27. As a maintainer, I want the bundle's start-up arguments to be tested without Claude Desktop, so that a typo in the manifest is caught by the test suite.
28. As a maintainer, I want the manual-testing checklist to cover the Claude Desktop steps that automation cannot, so that each release is verified on a real client.
29. As a pip user, I want nothing about my installation to change, so that bundle support costs me nothing.
30. As a user who starts the server with `python -m`, I want it to behave like the installed command, so that either way of starting it is equivalent.
31. As a user whose client passes only a small set of environment variables, I want the server to work with just those, so that I do not have to set system-wide variables.
32. As a user, I want the server's stdout to stay clean, so that the client's protocol is not corrupted.
33. As a user who upgrades, I want to install the new bundle over the old one and keep my keys and form values, so that updating is not a chore.
34. As a user reading the documentation, I want to be told the first start needs network access and may take a while, so that I am not surprised.
35. As a user whose first start timed out, I want a documented way to recover, so that I am not stuck with a half-installed environment.
36. As a maintainer, I want the unknowns about Claude Desktop recorded in one place with their measured answers, so that later bundles (`video`, `audio`) start from facts.
37. As a maintainer of `video` and `audio`, I want the first bundle's manifest and build to be reusable, so that adding the other two is a small change.

## Implementation Decisions

**Audience and scope**

- The audience is Claude Desktop users who do not want pip or JSON editing. pip remains the primary route; the bundle is an addition and changes nothing for pip users.
- Listing in Anthropic's extension directory (review, signing as a requirement) is not a goal.
- One manifest describes one server, so the project ships three bundles, one per server. The first is `image` (it needs no ffmpeg, the lightest dependency set); `video` and `audio` follow the same pattern afterwards.

**Bundle type and packaging**

- The bundle uses the `uv` server type. A plain Python bundle would have to carry compiled dependencies (pydantic-core, Pillow), which the format's own documentation says cannot be bundled portably; per-platform bundles would be needed.
- The manifest declares the newer manifest version that knows the `uv` type, and always includes the launch configuration even though the specification calls it optional, because the packaging tool rejects a `uv` manifest without it.
- The bundle contains the whole source tree of the package, its project file and a lock file. At launch only the dependency group of its own server is installed, so the three servers share one source tree and one lock (decided over cutting a separate package per server).
- Claude Desktop replaces the command with the `uv` it finds on the system, or downloads its own pinned `uv`, and passes the arguments through unchanged (shown by user logs in public issues of other projects). The arguments are therefore chosen deliberately: run with the lock frozen, an explicit Python version, the server's own dependency group, and the bundle directory as the project directory.
- Python is selected with an argument, not with a `.python-version` file: a pinned file breaks on machines that only have another Python or that forbid downloads. The baseline is Python 3.10, the version the project tests; `uv` downloads it on first start if absent.
- The server is started with the module runner rather than the generated console-script executable, because Windows Smart App Control blocks unsigned executables that `uv` generates. This needs one small change in each server: a main-guard so that running the module starts the server. The installed commands keep working unchanged.
- The launch environment sets a cache directory inside the bundle directory, to survive the file-system virtualisation of the Microsoft Store edition of Claude Desktop. The "no sync" switch is deliberately not set: another project that set it ended up with an empty environment.

**Version pinning (ADR 0003 must still hold)**

- The lock file is generated from the project's pinned requirements, so versions come from one place.
- Pinning relies on a frozen lock shipped inside the bundle. A second mechanism (constraint dependencies in the project file) was dropped because no project was found that uses it with bundles and its effect cannot be confirmed.
- At build time, the lock is checked against every supported platform to confirm that each pinned package can be installed from a prebuilt wheel, because a missing wheel otherwise shows up only on a user's machine at first start.
- Unverified: whether Claude Desktop runs the arguments as written during installation as well as at launch, and whether the lock is honoured in both. The prototype records the real command and the installed `litellm` version.

**Configuration through the client's form**

- The form has four optional fields, all with an empty default: three secret fields (Gemini, OpenAI, Stability) and one file field for the configuration file. Without an empty default, a blank optional field reaches the server as the literal placeholder text, which would be sent as a key.
- The secret fields are passed as the vendors' standard key variables, which LiteLLM and the server already read; the file field is passed as the one environment variable the server reads for its configuration file. Claude Desktop passes a bundle only the variables the manifest declares, so variables set system-wide never arrive; the documentation must not tell users to set them.
- The server's existing rules already cover blanks: an empty key variable counts as "no key" (so the Stability tool is not registered and `list_models` shows the key as missing), and an empty configuration-file variable is ignored, so the shared file is read. No change to the configuration code is needed.
- Models are not part of the form. Models stay in the user's `config.toml`, which keeps "no built-in default models" and "settings come only from files". A bundle installed without a `config.toml` starts normally; the tool that needs a model reports the missing field (existing behaviour).
- Keys marked sensitive are stored by Claude Desktop in the operating system's credential store.
- Unverified: what the client stores when a user leaves an optional field empty (empty string versus missing). The server must treat both an empty string and the unreplaced placeholder text as "unset"; the prototype confirms which occurs.

**First start and the 60 second limit**

- Public reports show that the environment is built at the first launch, during the client's start-up handshake, which the client cancels after about 60 seconds, leaving a half-built environment that does not repair itself. The image dependency set is large, so the cold first launch time is the main risk of this whole approach and is measured first in the prototype. More than 60 seconds is a failure of the prototype; remedies (for example asking the user to restart the client once, or answering the handshake before the environment is complete) are decided afterwards and are not part of this spec.

**Phases**

- **Phase 1, prototype.** A throwaway bundle for the image server, kept outside the repository, tried on a real Claude Desktop on Windows by the maintainer. Success means all of: it installs; the form accepts a key; `list_models` lists the configured models; `generate_image` with Gemini returns an image. Always recorded (not part of success): cold first-launch time, the uv command the client really ran, and the installed `litellm` version. The only repository change in this phase is the main-guard in the three servers, because it is needed to try the approach and harmless without it.
- **Phase 2, build and release.** Only after phase 1 succeeds: a local build command that produces the bundle reproducibly (lock from the pinned requirements, wheel check across platforms, exclusion of secrets, environments, caches and tests, version taken from the package), a manual-testing checklist for bundles, the README section for Claude Desktop with the three-line configuration example and the note that the first start needs network access and time, and publishing the file as a release attachment by hand. No continuous integration is added.
- Signing of the bundle, the icon, how the bundle version maps to the package version, and exactly where the build command lives are decided in phase 2.

**Other decisions**

- The glossary gains a term for **Bundle** (the `.mcpb` file for one server) when phase 2 is written.
- Users are told plainly that the first start needs network access and can take minutes.

## Testing Decisions

- A good test here checks only what the client or a user can observe: a server started the way the manifest says, with only the environment variables the manifest declares, answers the protocol correctly; and the built bundle contains exactly what it should. It never asserts on how the build command is implemented, and never imitates Claude Desktop's own variable substitution (that is the client's behaviour, not ours).
- **Seam 1: a real server process started over stdio by running the server module**, with the environment fully controlled by the test (simulating a client that passes only declared variables). It checks that `list_models` answers; that empty key variables mean "no key" and the Stability tool is absent; that an empty configuration-file variable falls back to the shared file; that a missing `gen_model` yields the existing error naming the field; and that stdout carries only protocol messages. Prior art: the existing smoke test that starts a real stdio subprocess, and the configuration tests that read the example configuration.
- **Seam 2: the built bundle's contents**, once the build command exists. It checks the manifest version, that the launch configuration is present with the frozen lock, the explicit Python and the server's own dependency group; that the four form fields have empty defaults and the keys are marked sensitive; that the environment declares only what it should; that the lock's `litellm` version equals the pinned requirement; and that no secrets, environments, caches or tests are inside. There is no prior art for this seam in the repository; it is new, and it is the only new seam.
- Not tested automatically (listed in a new manual-testing checklist, following the repository's convention): installing in a real Claude Desktop, the form, the credential store, cold first-launch time, the uv command the client really ran, the installed dependency versions, behaviour of the Microsoft Store edition, and the recovery after a timed-out first start.
- The seams were proposed in the conversation; the user re-ran the spec command without objecting, which this spec treats as agreement.

## Out of Scope

- A bundle for `video` (it follows the same pattern later). The `audio` bundle is specified in the section "Audio bundle" below.
- Listing in Anthropic's extension directory, and any review or signing required for it.
- Automating the build or the release (no continuous integration).
- Other clients that might read `.mcpb` (none are named by the first-party sources), and Claude Desktop on Linux (support unverified).
- Remedies for a first start that exceeds the client's limit; they are decided only if the prototype shows the problem.
- Choosing models in the form, endpoints for self-hosted providers, and the output folder in the form; these stay in `config.toml`.
- A second version-pinning mechanism beyond the frozen lock.
- Replacing or deprecating the pip installation.

## Further Notes

- Facts the maintainer did not choose: Claude Desktop is closed source, so how it installs dependencies and starts the server is known only from other projects' public logs and issues. The manifest specification is internally inconsistent about its version and about whether the launch configuration is optional; read the specification text itself, not a summary, before writing the manifest.
- Known problems reported by other `uv`-based bundles that this design already answers: Smart App Control blocking generated executables, the Microsoft Store edition's file-system virtualisation, half-built environments after the 60 second cancel, a pinned Python-version file breaking on other machines, and blank optional fields reaching the server as placeholder text.
- Known problems not yet answered: Windows editions where `uv` itself is blocked or its download checksum fails (reported on ARM64 Windows; a system `uv` is the workaround), several server instances starting at once and building the same environment, and the client's bundled `uv` changing version over time.
- No prior ADR conflicts. If the prototype shows that ADR 0003's protection does not hold inside a bundle, that outcome needs its own decision recorded.

# Audio bundle

The second bundle follows the image pattern (decided in a grilling session; the image decisions above hold unless changed here). The long-recording problem is not solved here: it is GitHub issue #18, an audio feature of its own.

## Problem Statement

A Claude Desktop user who wants the audio tools (`transcribe_audio`, `listen_audio`) faces the same manual setup the image bundle removed: Python, a virtual environment, pip with a constraints file, and a hand-edited JSON file with the keys in plain text.

## Solution

Ship the `audio` server also as a Bundle, built with the same command as `image`. The form asks for a Gemini key, an OpenAI key and an optional configuration file, all with empty defaults. The bundle installs only the dependency group of its own server, which adds one package over `image`: the one that carries the ffmpeg program inside its platform wheels, so nothing is downloaded when the server runs. Models are still chosen in `config.toml`.

## User Stories

1. As a Claude Desktop user without Python, I want to install the audio server by opening one file, so that I do not need a terminal.
2. As a Claude Desktop user, I want a form that asks for my Gemini and OpenAI keys, so that I do not edit a JSON file.
3. As a user who only has one of the two keys, I want to leave the other empty and have the server treat it as "no key", so that I am not told a placeholder is my key.
4. As a user who keeps my configuration somewhere else, I want a file picker for the configuration file, so that I can point the server at it.
5. As a user who leaves the configuration file empty, I want the server to read the shared `~/.mymcps/config.toml`, so that the default just works.
6. As a Windows or macOS user (Intel or Apple silicon), I want the audio bundle to install on my machine, so that I do not need another way in.
7. As a user, I want the first install of the audio bundle to work without any extra step, so that I do not need to know it downloads about 20 to 30 MB more than image for ffmpeg.
8. As a user who installs both bundles, I want them to be separate extensions, so that I can use one without the other.
9. As a maintainer, I want `python bundle/build.py audio --pack` to work like the image build (lock, wheel check, validate, pack), so that I maintain one build.
10. As a maintainer, I want the wheel check to run over the audio dependency group and fail before packing if a supported platform has no prebuilt wheel for it, so that a broken bundle is never shipped.
11. As a maintainer, I want one set of bundle tests that runs for every server that has a bundle, so that adding a bundle does not mean copying tests.
12. As a maintainer, I want a bundle section in the audio manual-testing checklist, so that real Claude Desktop checks are repeatable.
13. As a maintainer, I want the checklist to measure how long a Claude Desktop local chat call may run on a 91-minute recording, so that the wait limit is a measured fact and decides how urgent issue #18 is.
14. As a maintainer, I want the release to carry both `.mcpb` files at the same version, so that the two bundles can be traced to one commit.

## Implementation Decisions

- **One manifest per server**, in that server's own bundle folder, copied from the image one and changed in the name, description, dependency group, server module and key fields. No shared template: two copies are cheap and `mcpb validate` reads each directly. Revisit when `video` arrives and the shared parts still match.
- **Form fields**: Gemini key, OpenAI key (both secret, optional, empty default) and the configuration file (file picker, optional, empty default). No Stability field: the audio vendor limits table lists only `gemini` and `openai`; other vendors can still be reached through providers in `config.toml`. The fields are passed as the vendors' standard key variables and the one configuration-file variable, as for image.
- **Platforms** are those of `image`: Windows x64, macOS Apple silicon, macOS Intel; Windows ARM64 stays unsupported. The wheel check already covers the three, and the one extra package has a prebuilt wheel for each (about 21 to 31 MB).
- **The build command, lock and wheel check need no code change**; they take the server name. The version stays the package version. The next release is 0.1.2 and carries a rebuilt `image` bundle and the new `audio` one.
- **README**: no note about the extra 20 to 30 MB of ffmpeg that the audio bundle downloads on first install (decided after the first draft; the install-time item in the manual checklist records how much slower it is). A warning about long recordings is written only if the manual check of story 13 shows a timeout, and then says to use `start` and `end` in shorter pieces.
- **Glossary**: the Bundle entry says only `image` has one; it is updated when the audio bundle exists.
- **No new ADR**: the decisions are reversible or follow the image precedent.

## Testing Decisions

- A good test checks only what the client or a user can observe, as in the image part above.
- **Seam 2 (the built bundle's contents) is the one seam, run for every server that has a bundle** instead of copying audio tests. Expected values that differ per server (which key fields exist, the dependency group, the module) come from the server's own declaration and vendor list, not from a second hand-written table. Existing tests in the bundle test folder that name `image` are parametrized.
- Seam 1 (a real process started by running the server module) already covers all three servers; confirm that the audio case is included, and add it if it is not.
- Not tested automatically (new section in the audio manual-testing checklist, following the image bundle section): install in a real Claude Desktop, the form, the credential store, a transcription and a question through the bundle, and the measurement of the wait limit with the 91-minute recording.

## Out of Scope

- Making `transcribe_audio` and `listen_audio` return job ids or otherwise survive the clients' wait limits (issue #18).
- A `video` bundle.
- Changing the build command into a template generator.
- Windows ARM64 support.

## Further Notes

- Measured facts behind issue #18: transcribing 91 minutes took 176 seconds without times and about 430 seconds with them; a question about 8.6 hours took about 100 seconds. Reported client limits: remote device about 140 s, Claude Code over stdio about 60 s, Claude Desktop about 60 s (reported, not measured in the local chat tab).

# Change: no key fields in the form

Decided after the first real run of the audio bundle in Claude Desktop (the maintainer noticed their own configuration file already held the key). This replaces every earlier statement, in the image part and in the audio part above, about key fields in the form.

- **The form has one field**: the optional configuration file (file picker, empty default). There are no Gemini, OpenAI or Stability fields, for `image` and for `audio`.
- **Why**: the configuration file is required anyway, because models are chosen there and have no built-in default. Keys in the same file mean one place to manage, and no second route with an unclear winner. What is given up is storage of the keys in the operating system's credential store; the file is plain text, as it already is for pip users.
- **Keys come from the file only.** The manifest passes no vendor key variable, so `api_key = "${GEMINI_API_KEY}"` finds nothing in a bundle, because Claude Desktop passes only declared variables. The README says to write the key itself. This is checked by hand (audio#43 and image#50 record what really happens).
- **Tests**: the bundle tests assert that no form field is secret, that no vendor key variable is in the environment, and that only the configuration-file and cache variables are declared. The test that tied the audio form to the vendors in its limits table is gone with the fields.
- **Upgrade from 0.1.1**: the old image form's key values are no longer used. Users must write the key in `config.toml`; the 0.1.2 release note says so.
