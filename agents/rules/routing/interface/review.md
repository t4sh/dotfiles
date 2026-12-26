# Rendered interface review contract

Use [Frontend verification](../../24-frontend-verification.md). A complete review also loads the [shared quality contract](quality.md).

| Request | Primary owner |
| --- | --- |
| Review a screen, flow, feature, or product | `better-interface` |
| Review UI changes at a Git fixed point | `better-interface` |
| Stress-test extreme content or reachable states | Frontend verification; relevant domain owner |
| Named component stress harness | `break` |
| Named worst-case screen data toggle | `break-ui` |
| Named responsive audit | `viewport-audit`; [browser setup](../../../SKILL-INSTALLATION.md#browser-helpers) |
| Focus, keyboard, ARIA, forms, screen readers, hit areas, reduced motion | `better-accessibility` |
| Grouping, alignment, reading order, responsive layout, RTL, viewport sizing and safe areas | `better-layout` |
| Product labels, errors, settings, empty states, and microcopy | `better-writing` |
| Font choice, rendering, hierarchy, wrapping, truncation, bidi | `better-typography` |
| OKLCH, palettes, contrast, gamut, semantic color | `better-colors` |
| Surfaces, radius, shadows, icons, micro-interactions, touch feedback, UI finish | `better-ui` |
| Motion pass within a `better-interface` review | `better-motion` |
| Explicit Vercel compliance | `web-design-guidelines` |
| Requested Agentation annotations | `agentation-self-driving` |

Use `better-interface` for holistic coverage, including Git-fixed-point UI reviews. For changes, read [interface-review](../../../skills/interface-review/SKILL.md), [scope-resolution](../../../skills/interface-review/scope-resolution.md) and [removed-signals](../../../skills/interface-review/removed-signals.md) for scope, consumers, removed lines and Introduced/Regression/Pre-existing classification. Continue directly to consolidation with `better-interface`. Narrow work uses one domain. Use `code-review` for correctness, tests and security. Agentation needs an installed toolbar. Close only task-owned browser sessions.

WCAG 2.2 AA minimum target size is 24×24 CSS pixels, with exceptions.

Required artifact: prioritized, evidence-backed findings and remediation guidance for review, or an applied change with in-context verification when implementation is authorized.
