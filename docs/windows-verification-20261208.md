# Windows verification — December 8, 2026

The latest native Windows regression gate passed 223 checks using the isolated
age 1.2.1 test runtime documented below. In the earlier live check, managed editor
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
| Vault fixtures | Native encryption, authentication/tamper rejection, wrong-key handling and protected-view fixtures passed with hash-verified official age 1.2.1 in an isolated process PATH. Installed age 1.4.0 was not replaced; its blocked key generator remains a production limitation. No live recovery key was read, generated or replaced. |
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
| age | Installed 1.4.0 retained; its version command launches | `age-keygen.exe` is blocked. The fixture-only 1.2.1 pass does not certify production encryption or real recovery. |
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

The recorded full fixture pass supplied the isolated age 1.2.1 directory at the
front of that process's PATH. A plain fixture rerun using the blocked installed
age key generator is expected to fail; do not relabel that as a production pass.
GUI activation, account authentication, paid features, reboot/startup behavior,
fresh-machine setup and independent real-key recovery remain separate checks.
