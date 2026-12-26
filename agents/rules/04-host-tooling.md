# 04 — Host tooling

Activate for host-authenticated, browser, localhost, or sandbox-sensitive tooling. These rules prevent tooling-context false negatives from being treated as real project state.

## Host-native first for known sandbox-hostile operations

Classify the operation before running it. For known host authentication, browser state, localhost reachability, writable browser state, restricted network access, or Git metadata writes, use the narrowest supported host-native, escalated, plugin-provided, or already-approved path first.

- Use this path for `gh`, live GitHub authentication, PR/workflow/issue reads, and GitHub APIs.
- Use it for Git metadata writes when `.git` is read-only in the sandbox or a narrow approval exists. Read-only Git commands may remain sandboxed when they work.
- Browser, Playwright and local preview work follows the browser reference below.
- Classify repository verification wrappers by their most sandbox-hostile child. Run the whole wrapper host-native when inspection shows it will start a localhost server, bind a local port, or launch a browser.

A first sandbox attempt is appropriate only when locality or permissions are genuinely unknown and the operation is otherwise expected to work. Inspect unfamiliar wrappers before execution. Escalate first only when host access is needed. If escalation is forbidden, use the available browser tools, MCP tools, connectors, plugins or configured writable roots first, then report the routing limitation.

## Sandbox false-negatives

For genuinely unexpected filesystem, sandbox, host authentication, writable-state or network failures:

- Treat the failure as a tooling-context signal. Retry through the narrowest escalated, host-native or previously approved path. Do not use a first failure to claim repository state or deliberately trigger a sacrificial sandbox attempt.
- Report a sandbox blocker only after that path fails, approval is denied, or proceeding requires explicit input. Request the narrow escalation immediately when an important command needs it.
- Prefer native/host `gh` for live authentication and GitHub operations. Report unavailable auth only after native verification fails too.
- RTK is an optional wrapper. If the Windows WinGet executable is inaccessible, run the original command. Elevate only when the underlying operation needs host access.

## Nimbalyst exceptions

If Nimbalyst is active, load [Nimbalyst host constraints](host-tooling/nimbalyst.md) before escalation decisions.

## Browser selection

Load [host browser and local verification](host-tooling/browser.md) before selecting, launching or inspecting a browser or local preview. It also governs Playwright channel and browser session lifecycle.

## Playwright browser channel

See [host browser and local verification](host-tooling/browser.md#playwright-browser-channel).

## Browser session lifecycle

See [host browser and local verification](host-tooling/browser.md#browser-session-lifecycle).

## Background processes

Load [background process ownership](host-tooling/processes.md) before starting or managing a task process.

## Generated report locations

Load [generated report locations](host-tooling/reports.md) when producing temporary review artifacts.

## Decision shape

Choose the applicable host path from the trigger, follow its behavior, and use its fallback if the native path fails.
