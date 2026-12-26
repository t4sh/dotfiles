# Host browser and local verification

Load before browser selection, local preview checks, or browser automation. Apply the [host-tooling contract](../04-host-tooling.md).

## Host-native browser operations

Use host-native tooling for browser verification that depends on host localhost, Chrome/Canary state, Playwright or agent-browser processes, writable browser profiles, browser binaries, macOS browser services, networked installs or known localhost reachability. Sandbox probes of localhost, loopback addresses or file URLs can produce false negatives. When a preview is running, begin with the host/browser path. Start a replacement server only if that path fails. Ask the user to restore a missing preview only after the applicable host/browser path fails.

## Browser selection

For local UI verification, visual inspection, and localhost preview checks:

- Prefer Google Chrome through its connected browser integration, then Google Chrome directly, then Chrome Canary. The in-app browser may also be used without asking. Ask before using any other browser, even if the tool has already selected it.
- For local screenshots or visual comparisons at Portless `.test` URLs, use host browser tooling and the [local preview URL checks](../21-web-stack.md#local-preview-urls). The `localhost-screenshots` skill and its bundled helpers retain their loopback/`.localhost` allowlist. Use them for compatible origins.
- When opening that Google Chrome path, use a secondary screen if one is available and keep the window there for the rest of the task.
- Use the real browser before headless automation, dependency installs, or ad hoc browser scripts, unless the task specifically requires headless automation or the repo provides the applicable verification script.
- If browser tooling needs writable state or host access, request the narrow escalation instead of declaring the browser unavailable.
- For known localhost targets, start with the host/browser path. Use a sandboxed probe only when the target's locality is genuinely unknown.

## Playwright browser channel

Playwright's downloaded Chromium and Chrome for Testing builds lag Chrome security releases; system Google Chrome updates itself.

- Agent-launched Playwright uses the system Chrome channel: `channel: 'chrome'` for library launches and `--browser chrome` for Playwright MCP or CLI (their current default). Keep the Chromium sandbox enabled.
- This overrides installed-skill defaults that prescribe the bundled Chromium. When a skill script hard-codes the bundled browser, run an equivalent task-local launch with `channel: 'chrome'` instead; do not run `playwright install chromium` for agent work.
- Project-owned tests, scripts and CI keep their configured browser, such as visual baselines pinned to the bundled Chromium. Installing the browser a project requires is part of running that project's workflow.

## Browser session lifecycle

- Reuse one task-owned browser session for the full verification pass. Change routes and viewport sizes within that session instead of launching a new browser for each check.
- Before creating a replacement automation session, close the previous task-owned session when it is no longer useful.
- At completion, interruption, or handoff, close all automation browser sessions created by the current task unless continued monitoring was requested.
- Never close the user's existing browser windows or sessions owned by another task.
- Use the Chrome control integration when verification requires the user's existing Chrome profile, cookies, extensions, or authenticated state. Playwright may use a separate isolated profile and must not be assumed capable of attaching to an ordinary running Chrome instance.
