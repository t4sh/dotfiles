# Developer specialists

Choose by the requested deliverable. Preserve project conventions and the current runtime's authorization rules.

| Request | Primary owner |
| --- | --- |
| Write or review SDK, library, or framework documentation, tutorials, API references, and migration guides | `technical-writer` |
| General project documentation, README, runbook, or architecture documentation | `documentation` |
| Write, optimize, or translate analytical SQL across database dialects | `sql-queries` |
| Select statistical methods, investigate distributions, trends or anomalies, or interpret statistical results | `statistical-analysis` |
| Create analytical charts or publication-quality Python figures | `data-visualization` |
| Cloudflare Artifacts Git-compatible storage, repository bindings, or repository-scoped API tokens | `artifacts` |
| Cloudflare Flagship feature flag evaluation, targeting, rollouts, or local flag stores | `flagship` |
| Run Workers locally or debug runtime requests, bindings or traces | `workers-development` |

Use the existing design route for product dashboards and data-rich UI. Analytical charts use the data visualization skill. Application schema and service boundaries use system design.

Cloudflare product selection stays with `cloudflare`. Load a service skill only when that specific product is identified. Verify current docs and generated types before implementation. Access to a service or warehouse does not authorize writes, deployments, external feedback, or credential discovery.

Test Artifacts lifecycle behavior in a disposable namespace. Remote repository deletion and token revocation require authorization. Flagship replacement operations can erase existing rules or omitted fields. Read the live configuration first, preserve unrelated values, and verify the authorized change after propagation.
