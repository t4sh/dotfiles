# Design system, typography, and writing routing contract

Load for reusable design authorities, design corrections, font research, or conversion copy.

## Select system or content mode

Reusable authorities, libraries, tokens, palettes and corrections use system mode. Font research and conversion copy use content mode. Applied screen copy or typography belongs to the interface design route. A one-off content change stays with its narrow consumer.

## Design systems and tokens

1. **Inspect.** Read authorities, tokens, components, and consumers. Identify drift and constraints.
2. **Select.** Choose one artifact with acceptance criteria.
3. **Execute.** Update the owning system within scope.
4. **Verify.** Check consumers. Use [Frontend verification](../24-frontend-verification.md) for rendered changes. Record evidence or an executable handoff.

| Request | Primary owner |
| --- | --- |
| Audit, document, or extend an entire component system | `design-system` |
| Measure hard-coded values, token adoption, duplicates, deprecations, or gaps | `design-token-audit` |
| Extract starter tokens from a public URL | `extract-design-system` |
| Reconstruct a standalone DESIGN.md from a product repository or public website | `create-design-md` |
| Generate portable CSS, JSON, or theme tokens | `design-tokens` |
| Implement Tailwind v4 tokens/component libraries or migrate v3 → v4 | `tailwind-design-system` |
| Explicit code↔Figma token synchronization/drift | `sync-figma-token` — dry-run and approval before writes |
| Generate or assess only palettes, contrast, gamut, or color semantics | `better-colors` |
| Capture session design corrections as project rules or checks | `learn-taste` — explicit invocation only |

Use `better-interface` for rendered audits. Preserve DESIGN.md schema and memory policy. Write learned rules only with approval. Sync an existing Impeccable sidecar through its owning workflow.

Tailwind v4 uses existing [@theme conventions](https://tailwindcss.com/docs/theme). The design-tokens tailwind.config guidance applies to compatible legacy configurations. Preserve project token formats and supported modes.

Required artifact: a system audit, token package, working library or migration, or palette specification with verification evidence.

In design-token-audit, resolve upstream design-token references to installed `design-tokens`; follow normal routing.

## Typography and writing

- Use `design-system` for reusable type/copy authorities.
- Use `web-typography` for typeface evaluation, pairing research, licensing, loading, subsetting, and payloads.
- Use `copywriting` when copy persuades someone to choose, buy, or convert.

Required artifact: a reusable type/copy authority, conversion copy, or an evidence-backed font recommendation with acceptance criteria.
