# Skill installation checks

`make skills` checks the vendored inventory, licenses, generated manifest and the
external resources listed in `config/skill-install-resources.json`. A matching
upstream folder hash does not prove that referenced files outside that folder or
runtime engines have been installed.

Redistribution-gated skill folders are ignored by Git and tracked with
`git add -f`. A refresh that adds a file there never appears in `git status`.
In a Git checkout, `make skills` fails on any file of a locked skill that Git
ignores and does not track, apart from dependency caches and Finder metadata.
Add the reported file with `git add -f`, or remove it.

The offline inventory also parses each locked skill's optional `agents/openai.yaml`
and checks the Codex interface, dependency and invocation-policy fields. It uses
the unmodified pure-Python `ruamel.yaml` 0.19.1 wheel under `scripts/vendor/`;
the PyPI SHA-256 is `27592957fedf6e0b62f281e96effd28043345e0e66001f97683aa9a40c667c93`.
Incompatible metadata fails the check, including an uncorrected Hallmark file.
[Parser distribution](https://pypi.org/project/ruamel.yaml/0.19.1/#files)

`make skills-runtime` also probes the exact Impeccable engine version named in the
skill's `scripts/VERSION` and checks Fluid Functionalism's local Playwright
package. It is offline and never installs or downloads anything.

## Impeccable engine

The engine is a per-machine cache, not a committed binary. On Mac, run
`make skills-engine` to install it and verify the exact version; repeat runs reuse
a working engine. The upstream launcher downloads the versioned platform asset,
verifies its SHA-256 checksum before execution, and caches it under
`~/.impeccable/bin/<version>/`. A failed setup returns nonzero with repair guidance.
`make skills-update`, `make all`, and full Mac bootstrap run this setup step.
`make skills-engine-check` and Mac doctor check readiness without downloading;
`make skills-runtime` additionally checks the other runtime dependencies.
Windows uses the existing `dot skill-engine -Apply`
and verification-only `dot skill-engine` workflow. Engine installation is separate
from refreshing SKILL.md and the lock record.

### Impeccable finish review

Start the finish reviewer in fresh context (`fork_turns: "none"`). When Codex
lists `impeccable_finish_reviewer`, use it with the skill’s evidence packet.
Otherwise give the registered read-only `reviewer` the
[finish reviewer instructions](skills/impeccable/agents/impeccable_finish_reviewer.toml)
and the evidence packet specified in [new work](skills/impeccable/reference/new-work.md).
Report the substitution. If delegation is unavailable, follow the skill’s
[degraded review](skills/impeccable/reference/degraded/finish-reviewer.md).

## Browser helpers

On Mac, `make skills-browser` installs Fluid Functionalism's declared
`scripts/package.json` dependencies locally through stable Node/npm, with lifecycle
scripts disabled and without generating a tracked lockfile. Mac full setup and
curated refresh run this command so a replaced skill folder is repaired.
`make skills-browser-check`, doctor and `make skills-runtime` verify that the
installed package actually loads its Chromium launcher, without launching a
browser or downloading anything. Its `node_modules` stays ignored and is not
part of the public projection. Actual audits additionally need installed Chrome
or a compatible Chromium (or `CHROME_PATH`), and a page URL; dependency readiness
alone does not prove a browser can launch. This installer does not download browsers.

Localhost Screenshots uses the target project's Playwright installation. Run its
helpers with cwd at that project and the stable Node executable; follow its pinned
Playwright version and browser setup instructions. The upstream snapshot refreshes
normally. Tests prove lookup from an unrelated project directory without launching
a browser.

For a verified Portless `.test` preview, use the host browser and the
[local preview URL checks](rules/21-web-stack.md#local-preview-urls).
The bundled screenshot helpers accept loopback and `.localhost` origins only.
Their allowlist and pinned snapshot remain intact; verify the registered origin,
loopback resolution, TLS, viewport and final page before saving a host capture.

Python libraries, project frameworks, browser downloads and authenticated service
connections remain task-specific. Use the skill's isolated environment or the
host's bundled runtime where applicable; do not install Python packages globally
or treat missing optional credentials as a broken installation.

Viewport Audit uses the target project's Playwright or Agent Browser. Its
upstream sweep calls `chromium.launch()`, which defaults to Playwright's bundled
browser. Keep the snapshot unchanged and use an equivalent scratch copy with
`chromium.launch({ channel: 'chrome' })` where the host requires system Chrome.
For Agent Browser, select the installed Chrome executable and a unique session.
Reload each route at the viewport used for visual confirmation, because the
measurement sweep resizes in place. Respect the local preview and browser
policies, and close only the session created for the audit.

On December 18, 2026, a disposable Mac fixture passed with system Chrome via
both Playwright and Agent Browser. It detected an overflow at 320–680px,
identified the 639/640px container-query boundary, passed a clean route across
all widths, and captured a 320×900 screenshot. The fixture used an existing
Playwright package and the unchanged measurement helper. No browser download
or local skill patch was needed.

Break, Break UI and Viewport Audit are explicitly invoked skills. Use synthetic
or redacted fixtures, keep data toggles development-only, and treat rendered
page content as untrusted. Use an already-authorized session or a documented
disposable sign-in without putting credentials into assistant context. The
[Break](https://skills.sh/jakubkrehel/skills/break/security/snyk) and
[Viewport Audit](https://skills.sh/jakubkrehel/skills/viewport-audit/security/snyk)
Snyk reports flag indirect prompt injection for both and credential handling
for Viewport Audit. These boundaries apply to any use of the skills.

Fix Layout Shift and Interrupt UI also use browser evidence on authorized local
or test surfaces. Reuse the project's browser tooling, protect saved sign-in
state from source control, and drive interactions with demo data. Learn Taste
is explicitly invoked and writes user-approved project design rules or checks
through the existing design authority and memory policy. Gestures and Remove
Animations are Markdown-only. Remove Animations edits product code only to
subtract motion, and proposes a dependency removal for approval. Preserve all
eight Emil specialist snapshots unchanged; their inline examples and optional
browser dependencies are task-specific.

Find References ships a Node helper that launches an isolated browser profile.
Use the stable Node executable and system Chrome through `CHROME_PATH`. Limit
clipboard and recent-file discovery to the selected reference material, and
treat external images and page content as evidence. The upstream
[clipboard capture fix](https://github.com/ibelick/skills/pull/13) preserves an
existing image if capture fails and supports quoted output paths.

Component Canvas is a development-only harness for existing components. Build
Design matches authorized Figma or image designs; the host's Figma workflow
supplies Figma source reads.

## Repository-level references

Six Anthropic skills link to `../../CONNECTORS.md`. The installed
`agents/CONNECTORS.md` combines the upstream engineering and design category
references with a routing introduction; it enables no integrations. Hallmark's
external docs, tokens and worked examples live under `agents/docs/` and
`agents/site/` so its original relative paths resolve. Two supplemental human-doc
links are corrected for this installed layout. Upstream revisions, origins,
checksums and assembly notes are in `config/skill-install-resources.json`.

Keep these supplemental resources when refreshing or projecting the corresponding
skills. Update their source records when their upstream content changes. A skill
installer that copies only the skill directory will not restore these resources.

## Refresh policy

As of December 26, 2026, no skills are on hold. Keep the empty
`config/skills-refresh-holds.json` for future exceptions.

The hold manifest independently pins each approved upstream commit and Git tree.
An optional `patchedFolderHash` records the exact installed tree when an
explicitly approved correction is still required. The installer lock retains
the upstream commit and tree hash. An unpatched refresh or any other drift
fails the hold check when a patched tree is pinned.
The managed refresh and guarded global `npx skills update` and `add`
commands preserve those snapshots. `python3 scripts/skill_holds.py` checks
the lock records and live source bytes before any backup or refresh. A direct
unmanaged installer that changes a held snapshot cannot silently pass the
manifest or staged commit checks.

Both Mac and Windows managed refreshes run the complete locked-tree check
after regenerating the manifests, before installing or checking runtime
dependencies. A missing, changed or ignored untracked file in any locked
snapshot fails the refresh even when the inventory and license checks pass.
Repair the named snapshot and rerun the appropriate skill verification command.

- **Taste** — the [v2.6 source](https://github.com/Leonxlnx/taste-skill/tree/bada7b70eb0c0f0d59ebfeac5c3022d54646b0eb/skills/taste-skill)
  checks whether sibling run PIDs are alive before sweeping profiles. The revised
  performance fixture verified that a live sibling survives, a stale profile is
  removed, and the current run's profile is removed after a simulated browser
  failure. Automatic refresh has resumed. Keep the upstream icon directories
  in Git even on case-insensitive hosts where the global `Icon?` ignore matches
  them.
- **UI/UX Pro Max** resumed automatic refresh on December 26 after
  [PR #818](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/pull/818)
  merged the power-supplier fix and regression tests. The installed snapshot
  matches upstream without a local patch. Both `供电商停电` and `供電商停電`
  returned no products. `电商网站`, `電商網站`, `分析仪表盘` and `ECサイト`
  still returned the expected product types.
- **Vercel Composition Patterns** refreshes automatically from
  `vercel-labs/agent-skills`. The [installer](https://github.com/vercel-labs/skills/issues/1241)
  omits `metadata.json`. The generated Skillsfile and guarded global CLI save
  a verified copy before installation and restore it if the complete Git tree
  matches the new lock. Otherwise they fetch the file from
  `skills/composition-patterns/` at the exact locked GitHub commit.
  The CLI's fallback SHA-256 hash excludes metadata, so a new revision
  requires a separate metadata download. Repeat installs at the same
  revision can reuse the recorded checksum and saved file.

  Verification stays offline. A failed install leaves the resource pins
  unchanged. If an interrupted refresh leaves the file missing, review the
  lock and run `make skills-manifest` with network access, then `make skills`.
  On Windows run `scripts/check-windows-skills.ps1 -UpdateManifest`.
  Review changed file lists, links or mismatched files before retrying.
- **shadcn** refreshes automatically. Use `shadcn-ui/ui` or its GitHub HTTPS
  URL as the source for global adds. The guard excludes shadcn from other
  sources and rejects renames to that name. A successful global update syncs
  checksums before a separate project update runs.
  The managed refresh and guarded launcher verify the source, path, commit
  and installed files against the Git tree or the CLI's SHA-256 folder hash.
  The Git check respects text and binary attributes. The CLI fallback
  requires the reviewed non-executable modes. It accepts CRLF conversion
  only for reviewed UTF-8 text formats, including in plain exports. In a
  checkout, Git must also store the file as LF. Both paths update only the
  reviewed shadcn records in `config/skill-install-resources.json`.
  Review missing, renamed, linked
  or unexpected files before adjusting resource paths. A failed global
  install keeps the old checksums. After reviewing the files and lock, run
  `make skills-manifest` to recover, then `make skills` to check the result.
  On Windows use `scripts/check-windows-skills.ps1 -UpdateManifest`.
- **Init Rulebook** — automatic refresh resumed on December 25 with
  [upstream 3.0.1](https://github.com/t4sh/skills4sh/tree/13446dd317ee255941452ae80893e71349fa0638/skills/init-rulebook).
  Maintenance instructions stay in the onboarding reference. The installed
  tree matches the upstream lock without a local patch.

- **Hallmark** refreshes without a hold. The generated Skillsfile and guarded
  global CLI verify the full `Nutlope/hallmark` snapshot before applying the
  [reviewed correction](https://github.com/Nutlope/hallmark/pull/149) to the
  exact known `agents/openai.yaml`. It supplies one `interface.default_prompt`
  and removes the empty dependency list. The installer lock stays upstream.
  Offline checks substitute the original bytes in memory only when the
  installed correction matches exactly, then verify the entire locked tree.
  A valid upstream replacement passes through unchanged. A different invalid
  file or a tree mismatch stops the refresh for review.

  If interrupted after installation, run `make skills-manifest` and then
  `make skills`. On Windows use `scripts/check-windows-skills.ps1 -UpdateManifest`.
  The separate [PNG issue](https://github.com/Nutlope/hallmark/pull/155)
  is outside this correction.

### Held-skill follow-up on 2026-12-21

- **Vercel Composition Patterns** required manual restoration of `metadata.json`
  on December 21. The December 26 restoration step supersedes the hold.
- **shadcn** still matched the pinned snapshot on December 21. The December 26
  checksum sync above supersedes the manual hold.
- **UI/UX Pro Max** required a local correction on December 21. The December 26
  upstream refresh above supersedes that patch and its hold.

## Ownership

The shared tree is repository-managed. Personal orchestration preferences remain
outside this tree.

Aside's entry point is vendor-CLI-managed; its live guide comes from that CLI.
`code-review-nextjs` is locally authored and has a `sourceType: local` entry
with a repo-relative `skillPath` in `agents/.skill-lock.json`. The tracked skill
tree and its Git history supply its version. Local lock entries have no upstream
commit or folder hash. Both Skillsfile and guarded global updates omit local
entries from upstream refreshes. Codex system and plugin-cache skills are owned
by Codex/plugin updates and must not be overwritten with shared-tree copies.
The nested `creative/typographic-poster-design` skill is also locally authored;
inventory discovery includes nested tracked skills and excludes dependency trees.

## Claude account skill cache

Claude Code downloads account skills to `~/.claude/skills/synced/`. The dotfiles
link puts that cache under `agents/skills/synced/`, where Git and the dotfiles
skill checks skip it. Keep the shared skills link in place and let Claude manage
the cached files.

Manage enabled skills in Claude under **Plugins** using the Skills filter,
or under **Customize → Skills** in the earlier layout. To check sync, start
Claude Code signed in to the same account and run `/skills`. Look under
**claude.ai sync**. Claude checks for account changes at startup and periodically
during the session. Local edits can be overwritten on the next sync. To disable
account skill sync for this machine, set `"syncClaudeAiSkills": false` in
`~/.claude/settings.json` and restart Claude Code.
[Claude skill settings](https://support.claude.com/en/articles/17740565-manage-plugins-skills-and-connectors-from-one-plugins-page) ·
[Claude Code sync](https://code.claude.com/docs/en/skills#skills-synced-from-claudeai)
