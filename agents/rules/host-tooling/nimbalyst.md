# Nimbalyst host constraints

Load only when operating in Nimbalyst.

When running inside Nimbalyst, apply the same false-negative posture, but respect the active Nimbalyst host policy:

- If the active Nimbalyst policy forbids escalation, do not request `sandbox_permissions` or present escalation approval as the next step.
- Before reporting a sandbox limitation, try the provided MCP tools, connectors, plugins, configured writable roots, and `/private/tmp` when they fit the task.
- For GitHub operations and live auth checks, prefer host-provided GitHub tooling and native/host `gh` over sandboxed `gh` output.
- Treat a Nimbalyst sandbox denial as a routing constraint, not as proof that the repo, preview, auth, or service is broken.
