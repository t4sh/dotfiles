# Windows verification — December 2026

## LibreOffice post-reboot verification — December 24, 2026

The authorized Windows restart completed. LibreOffice reports `26.8.4.1` with
exit **0**. The three saved pending values for its regular Liberation Mono font
are gone, the staged temporary font file is gone, and the installed font's
SHA-256 matches the saved staged payload. Windows resolves `Liberation Mono`
with its regular style available. These checks close the deferred LibreOffice
restart and font-replacement requirement.

After the reboot, `make test-remediations` exited **0** with all **225 native
checks** passing. Online `bin\dot.cmd doctor -Strict` exited **0**, all **20
checks** passed, and `tests/test_windows_skill_integrity.ps1` exited **0**.
The integrity gate included the real skill CLI/audits, four installation cases
and three native staged-hook cases. All 191 hashed snapshots and four holds
verify. No additional implementation repair was needed.

This establishes the observed reboot, targeted installer cleanup, installed
payload and font registration. Document editing/rendering, other applications'
GUI/account/license behavior, fresh-machine setup and production-key recovery
remain separate acceptance checks.

## Permanent maintenance repairs and rerun — December 24, 2026

The complete `update-all` rerun exited **0** after the permanent Volta repair.
Installed Volta packages now update in their own stage after `.node-version`
is restored, with a short process-only toolchain PATH. The caller's PATH is
restored after success or failure; this stage does not rewrite persistent PATH.
Topgrade's duplicate Volta step is disabled. All three installed packages now
use the declared Node `26.14.0`.

`make test-remediations` passed all **225 native checks**. Online
`bin\dot.cmd doctor -Strict` passed all **20 checks**, and the complete native
skill-integrity wrapper exited **0**. The real-CMD regression reproduces lost
Node resolution with an oversized PATH and verifies the repair, preview and
failure cleanup. The refreshed skill content is unchanged from the preceding
checkpoint; all 191 hashed snapshots and four refresh holds verify.

This supersedes the earlier failed aggregate maintenance checkpoint below.
At this pre-restart checkpoint the LibreOffice restart was pending; the
subsequent verification above closes that requirement. Other GUI activation,
account/license, startup, fresh-machine and production-key acceptance remains
separate.

## Managed configuration apply — December 23, 2026

The managed Windows configuration was reapplied through the existing dispatcher.
`dot path`, `dot link`, `dot claude-settings -Apply`, `dot hooks`,
`dot skill-engine -Apply`, and `dot restore-apps -Apply` all exited **0**.
The locked skill-tree preflight passed. Impeccable engine `0.1.55` passed its
versioned handshake. The preference restore changed no editor files; all
47 extended preference surfaces already matched their saved values.

These results establish the managed on-disk configuration and engine readiness.
They do not establish GUI activation, account or license state, reboot behavior,
fresh-machine setup or production secret recovery.

## Native regression check — December 24, 2026

`make test-remediations` exited **0**, with all **225 Windows checks** passing.
The package-pin regressions verify that upgrades preserve an existing WinGet
pin and report `Held by WinGet pin`, while a pinned installation attempt still
fails. Disposable vault encryption, authentication, protected browsing and
cleanup fixtures also passed with synthetic data and temporary identities.
These results do not establish production-key recovery or GUI acceptance.

`pwsh -NoProfile -File tests/test_windows_skill_integrity.ps1` exited **0**
after the staged-export fixture correction. It passed the real skill CLI,
license/rule/inventory checks, four installation-integrity regressions and three
native staged-index hook cases using Git Bash and the installed scanner. The
full installation module separately ran 23 cases with seven platform skips.

The final online strict doctor
(`pwsh -NoProfile -File bin/dot.ps1 doctor -Strict`) exited **0**, with all
**20 checks** passing. Package readiness, links, hooks, managed preferences,
Sublime resources, all 37 VLC associations, 105 VS Code extension declarations
and 78 Grok Build declarations passed. Engine `0.1.55` verified. The skill
inventory contains 192 lock entries and 211 discovered folders; all 191 entries
with folder hashes verify. The legacy `code-review-nextjs` record has no folder
hash, so it does not provide content-integrity assurance.

The maintenance pass preserved the four WinGet holds. Zoom's initial installer
cancellation was recovered by a successful single-package retry. Four rejected
uv tool environments were rebuilt with a verified managed interpreter, and uv's
upgrade step then passed. Volta's package update passed with a short process-only
toolchain PATH after npm's nested post-install command could not resolve `node`
with the longer inherited PATH. Persistent PATH and security policy were not
changed by that recovery; the declared Node `v26.14.0` was restored afterward.
The original aggregate failures remain in the maintenance log, and a later
unmodified run can still require that targeted Volta recovery.

LibreOffice `26.8.4.1` installed successfully but requires a restart to finish
replacing an in-use font. No restart was performed. Reboot/startup acceptance
therefore remains unverified.

The aggregate update command exited **1**: its original package and Topgrade
failures were recovered as described above, while a separate project mirror
remains inaccessible. The clone was preserved. The final command-path refresh
passed. This is a passing Windows verification result with a remaining mirror
access gap, rather than a passing aggregate maintenance run.

## Earlier verification — December 8–9, 2026

The December 9 native Windows regression gate passed all 223 checks using
installed age 1.4.0, without the earlier isolated age 1.2.1 PATH override.
Strict doctor also passed all 19 checks with exit **0**. The earlier key-generator
block did not recur; its cause is not established. In the earlier live check,
managed editor
preferences, 47 extended preference surfaces and all 37 VLC associations matched.
Both editor dependency inventories pass: 105 declarations for VS Code and 78 for
Grok Build. These are native fixture and on-disk dependency results, not GUI,
sign-in, license, reboot or fresh-machine acceptance.

The earlier final `dot doctor -Strict` exited **0** after the approved portable
GLab adoption. That run passed editor checks, configured Python, links, hooks,
skills/rules, saved preferences and VLC associations. The earlier aggregate run
exited 1 for the missing GLab WinGet identity. GLab now has an
explicit portable package owner and is checked by binary checksum, CLI version,
LICENSE and exact launcher; it is not reported as a WinGet installation.
The reference installation's 223-check gate is separate from the public
repository's own fixture suite and release verification.

## Native recheck — December 9, 2026

| Check | Exit code | Result |
| --- | --- | --- |
| `make test-remediations` | `0` | All 223 Windows checks passed, including native vault encryption/authentication and protected-view fixtures using disposable identities and synthetic data. |
| `bin\dot.cmd doctor -Strict` | `0` | All 19 checks passed: runtimes, package coverage and native/portable readiness, links, attribution settings, Git overlay, hooks, skills/rules, engine readiness, managed preferences, Sublime readiness, VLC associations and both editor extension inventories. |
| Git for Windows Bash syntax and platform guards | `0` for syntax; `1` for each platform rejection | Both Memwatch and Portless scripts parsed and rejected Windows with the expected macOS-only messages. |
| `git diff --check` | `0` | No whitespace errors; the checkout remained clean after verification. |

Both `age.exe` and `age-keygen.exe` resolved to the installed WinGet
`FiloSottile.age` package directory and reported `v1.4.0`. No isolated runtime
override, package replacement or security-policy change was made for this run.
The disposable vault fixtures passed encryption, authentication/tamper rejection,
wrong-key handling, protected browsing and cleanup. No live recovery key was read,
generated or replaced. This supersedes the earlier age limitation for these tested
workflows; independent real-key recovery remains unverified.

This was a native Windows maintenance check. Mac-native launchd and POSIX
permission behavior, GUI activation, account sign-in, licenses, reboot/startup,
fresh-machine bootstrap and independent real-key recovery were not rerun.
Package inventory establishes readiness under its declared checks, not acceptance
of newer held versions. Public candidate/release verification remains separate.

## Historical recheck after the network interruption

On December 8, 2026, the host-native WinGet catalog still showed 15 entries:
10 known-version unpinned updates, the three pinned updates below, and two
packages with unknown installed versions. No package updates were applied.
`winget pin list` still shows the exact Deskflow, Topgrade and QPDF gating pins.
`dot glab -Check` passed for the portable GLab 1.135.0 owner.

The native `make test-remediations` suite passed all 223 checks when the
hash-verified official age 1.2.1 test directory was added to that process's PATH.
A plain rerun without that fixture override stopped at the known Application
Control block on the installed age 1.4.0 key generator. This does not certify
production key generation or recovery.

Before the restores below, `dot doctor -Strict` exited 1 for managed PowerToys
Awake and Tower preferences. `dot restore-apps -Check` found the same two differences.
Both applications were running, so the restore deferred both. Editor
preferences, package inventory, links, skills and rules, hooks, GLab, extensions,
and VLC associations passed.

The public projection is on public `main`. Its hosted Windows, macOS, and
Gitleaks workflows all passed. The public report records this checkpoint.

## Tower and PowerToys Awake restore — December 8, 2026

Tower's saved preferences were restored with standard MSI PowerShell 7 after
Tower closed. A targeted check matched both managed Tower surfaces. After
PowerToys and Awake were stopped at the user's request, the same restore
workflow updated `powertoys/Awake/settings.json` and found 46 surfaces already
matching. A recovery copy of the previous settings was saved outside Git.

Both checks were rerun in native PowerShell after the restores.

| Check | Exit code | Result |
| --- | --- | --- |
| `dot restore-apps -Check` | `0` | All 47 extended preference surfaces matched, including Tower and PowerToys Awake. Managed editor preferences and extensions, Sublime resources, and all 37 VLC associations also matched. |
| `dot doctor -Strict` | `0` | All strict checks passed, including extended app preferences. |

A separate Tower check confirmed that `main.settings` and
`commit_templates.settings` both match. The Awake snapshot and live settings file
were present during verification. Its managed values matched in the aggregate
preference check.

## Repairs and evidence

| Surface | Result |
| --- | --- |
| Editor command discovery | Fixed selecting two application paths as one command. A fixture with both a CMD launcher and an extensionless sibling failed before the fix and passed afterward. |
| Python-backed shell audits | Honor the configured `PYTHON_BIN`, preserving `python3` as the ordinary fallback. Zed's audit fixture explicitly passes its interpreter. No temporary shell-startup override is needed. |
| Retirement fixtures | Hermes discovery checks now expect the retirement guard; Sublime orchestration expects the current Grok Build alias. Historical frozen-runtime fixtures remain. |
| npm subprocesses | The same skills CLI probe failed with a 7,853-character inherited PATH and passed after removing eight nonexistent directories from that process, reducing it to 6,866 characters. Duplicate removal alone did not help. Persistent user PATH is preserved. |
| Node selection | Restored declared Node 22.23.4 from a drifted 26.14.0 default. The updater reapplies `.node-version` after Topgrade. This version correction alone did not resolve the npm failure. |
| Pi CLI | The original Volta install succeeded after the process PATH repair; `pi --version` reports 1.8.0. No lifecycle-script bypass was required. |
| Grok Build Pi extension | Installed publisher release 1.1.37 through its checksum-pinned AGPL-3.0-only VSIX. The catalog lacked the extension; no installed VS Code assets were copied. Inventory and engine compatibility passed; extension-host activation is separate. |
| Vault fixtures | December 8 passed with isolated, hash-verified age 1.2.1. December 9 passed with installed age 1.4.0 and no PATH override, including encryption, authentication/tamper rejection, wrong-key handling and protected views. The earlier key-generator block did not recur. No live recovery key was read, generated or replaced; independent real-key recovery remains unverified. |
| Skills | The repaired updater completed source refresh and its inventory/license checks, retaining declared holds. Third-party snapshots were refreshed through their existing installer rather than locally patched. |

Microsoft documents an 8,191-character CMD limit for inherited environment
variables. npm adds its executable directories before invoking CMD; the measured
short-PATH comparison establishes this machine's failure and repair, not a
universal guarantee for every long PATH. If all entries exist and the child still
exceeds the limit, further process-specific dependency selection is necessary.
[CMD environment limits](https://learn.microsoft.com/en-us/troubleshoot/windows-client/shell-experience/command-line-string-limitation)

## Version holds and package limitations

The read-only WinGet catalog recheck on 2026-12-08 found 13 known-version
updates, including the three pinned packages below, and two additional entries
whose installed versions are unknown. `winget pin list` confirmed all three
existing gating pins. No package update was applied during this recheck.
Installed versions were confirmed again: Deskflow 1.26.0.0, Topgrade 17.15.0,
QPDF 12.4.2 and ExifTool 13.64. The catalog candidates are not compatibility
acceptance.

| Component | Working state | Outstanding condition |
| --- | --- | --- |
| Deskflow | 1.26.0.0, pinned at 1.26.0; current | WinGet offers 1.27.0. Newer service/client acceptance has not been repeated. Portable distribution changes service/login-screen behavior. |
| Topgrade | 17.15.0, pinned; current | WinGet offers 18.0.0. Its launch under the current policy is untested. |
| QPDF | 12.4.2, pinned; `qpdf --version` passed | WinGet offers 12.4.3. The installer was denied by Code Integrity, including an elevated retry; exact ZIP/build acceptance is untested. |
| Python | uv global pin 3.14.9; version and socket/TLS imports passed | 3.14.10 was denied by Application Control. |
| ExifTool | 13.64; `exiftool -ver` passed | WinGet offers 13.66. Its official ZIP is a candidate, not a verified replacement. |
| age | Installed 1.4.0 passed the December 9 native vault/view fixtures; both version commands passed | The December 8 key-generator block did not recur; its cause is not established. Independent real-key recovery remains unverified. |
| GLab | Official portable 1.135.0 adopted with explicit release/checksum ownership; install, no-op rerun, dispatcher and readiness checks passed | WinGet installers remain blocked and are no longer its Windows update owner. GitLab authentication is separate. |

The catalog showed ten other unpinned known-version updates. Google Cloud SDK
and Sublime Text appeared only with unknown installed versions; their catalog
target versions are not treated as measured upgrades. The three pinned updates
remain held by the existing policy.

## Public projection verification

The public repository's native Windows fixture suite passed `make
test-remediations` and all nine public Windows workflow fixtures. Two optional
symbolic-link checks skipped because that Windows fixture did not provide the
link capability; junction/plain-file cases passed. The public rules audit,
skills lock, manifests, skill-license audit and shell syntax checks passed.
The redacted whole-tree Gitleaks scan examined 27.61 MB and found no leaks. The
Windows host lacks `plutil`, so Mac-native plist validation is delegated to the
hosted Mac release workflow.

Application Control was not disabled or weakened. See the
[alternatives research](windows-update-alternatives-20261208.md) for official
portable distributions, package-manager tradeoffs, signatures and acceptance
requirements. Changing a package manager does not make its payload trusted.

## Maintenance speed

The initial WinGet stage took 3,185.4 seconds and Topgrade took 627.2 seconds.
These are individual observed stages, not comparable benchmarks. Installer/UAC
waits, downloads, security denials and retries were included. The logs do not
justify attributing all elapsed time to WinGet's inventory overhead.

Keep one update owner per package. Evaluate a single available-update inventory
intersected with the declared allowlist, explicit vendor-silent switches, and
separate discovery/download/install timings before changing the whole package
manager. Preserve pin, retirement, source and failure-reporting behavior. No
before/after speedup is claimed for unimplemented alternatives.

## Reproduce the checks

Run from independent PowerShell 7.4 or newer:

```powershell
make test-remediations
dot doctor -Strict
dot restore-apps -Check
dot glab -Check
dot extensions -Editor code -Check
dot extensions -Editor grok-build -Check
dot upgrade -SkipApps -SkipProjects
```

The December 8 fixture pass supplied isolated age 1.2.1 at the front of that
process's PATH. The December 9 pass used installed age 1.4.0 without that override;
the earlier key-generator block did not recur. Revalidate the actual executable
paths and versions when reproducing these results.
GUI activation, account authentication, paid features, reboot/startup behavior,
fresh-machine setup and independent real-key recovery remain separate checks.
