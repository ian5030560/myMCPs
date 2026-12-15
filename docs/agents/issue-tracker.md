# Issue tracker: GitHub Issues (new issues) and local Markdown (older ones)

Every **new** issue lives on GitHub Issues in `ian5030560/myMCPs`. Issues that already exist as files in `.scratch/<feature>/issues/` stay there, are still worked and closed as files, and are never moved. Specs and research stay in `.scratch/` as files. The repo is public, so never put keys, personal paths or private details in an issue.

## New issues (GitHub)

- **Publish**: `gh issue create` with two labels: one feature label and one triage label.
  - The feature label has the same name as the feature's `.scratch/<feature-slug>/` folder (`mcpb`, `audio`, `video`, and so on). Create it in the repo the first time a feature needs it. GitHub's built-in labels (`bug`, `enhancement`, ...) are not used.
  - The triage label is one of the five role strings in `triage-labels.md`.
  - Write the body in Traditional Chinese, same template as local tickets (what to build, acceptance criteria), no file paths or code snippets.
- **Blocking**: use GitHub's native dependencies (`gh api -X POST repos/ian5030560/myMCPs/issues/<N>/dependencies/blocked_by -F issue_id=<database id of the blocker>`), and also list the blockers under a "Blocked by" heading.
- **Fetch a ticket**: `gh issue view <N>`. The frontier of a feature is its open issues whose blockers are all closed, found with `gh issue list --label <feature>`.
- **Resolve**: close the issue (a commit footer `Resolves: #<N>` closes it when pushed).
- **Never** create a new file under `.scratch/<feature>/issues/`. The `mcpb` feature has always worked this way and has no such folder.

## Specs and research (local files)

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Research notes are in `.scratch/research/`.

## Issues that already exist as files

- They are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`.
- Triage state is the `Status:` line near the top of the file (see `triage-labels.md` for the role strings).
- Comments and conversation history append to the bottom of the file under a `## Comments` heading.
- Work found while doing one of them is a new issue, so it goes on GitHub. A commit footer for a file issue is `Resolves: .scratch/<feature>/issues/<NN>-<slug>.md`.

## When a skill says "publish to the issue tracker"

Create a GitHub issue as above. A spec or research document is not an issue: write it as a file under `.scratch/<feature-slug>/`.

## When a skill says "fetch the relevant ticket"

For a number (`#12`), run `gh issue view <N>`. For a path, read the file. The user will normally pass one of the two directly.

## Wayfinding operations

Used by `/wayfinder`. This is the one exception to "new issues go on GitHub": the **map** is a file with one **child** file per ticket, because `/wayfinder` has not been used yet. Decide again, and rewrite this section, the first time an effort really needs it.

- **Map**: `.scratch/<effort>/map.md` (the Notes / Decisions-so-far / Fog body).
- **Child ticket**: `.scratch/<effort>/issues/NN-<slug>.md`, numbered from `01`, with the question in the body. A `Type:` line records the ticket type (`research`/`prototype`/`grilling`/`task`); a `Status:` line records `claimed`/`resolved`.
- **Blocking**: a `Blocked by: NN, NN` line near the top. A ticket is unblocked when every file it lists is `resolved`.
- **Frontier**: scan `.scratch/<effort>/issues/` for files that are open, unblocked, and unclaimed; first by number wins.
- **Claim**: set `Status: claimed` and save before any work.
- **Resolve**: append the answer under an `## Answer` heading, set `Status: resolved`, then append a context pointer (gist + link) to the map's Decisions-so-far in `map.md`.
