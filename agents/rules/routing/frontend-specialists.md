# Frontend specialists

Load for the specific frontend task below. Select one owner per phase; project
design authorities, package managers and runtime rules remain authoritative.

| Requested artifact | Owner | Boundary |
| --- | --- | --- |
| Focused stress testing of a UI with supplied or synthetic inputs | `break` | Explicitly requested test harness; report tested states and limits. Not a holistic review. |
| Responsive viewport audit across widths and breakpoints | `viewport-audit` | Explicitly requested responsive audit; use approved browser tooling and synthetic or redacted fixtures. Not a holistic review. |
| Measured website loading/interaction audit or performance optimization | `web-perf` | Works across frameworks, including Eleventy output. Discover browser trace capabilities first; report unavailable measurements. MCP setup requires authorized configuration scope. |
| Mobile web or PWA platform behavior | `mobile-native` | Mobile platform capabilities and browser behavior; visual design direction remains with the interface route. |
| Diagnose or fix layout shifts during loading or after interaction | `fix-layout-shift` | Scope to requested routes and flows. Use cold, throttled measurements and before/after evidence. Reuse authorized test sessions and project browser tooling. Keep saved session state out of tracked files; follow project and host rules for dependency and fixture changes. |
| Web UI implementation that depends on modern browser APIs, browser support/fallback decisions, or modernization of a legacy web pattern | `modern-web-guidance` | Search and retrieve in the implementation phase. This is platform guidance, not visual direction or a holistic UI review. Honor project runtime and browser policies; follow this narrower local trigger over the upstream skill's broader automatic trigger. |
| React component API/composition design or refactoring | `vercel-composition-patterns` | Compound components, state boundaries and boolean-prop growth; apply version-specific rules only to compatible React versions. |
| shadcn/ui component selection, composition, registry, preset or update work | `shadcn` | Use in shadcn projects or explicitly requested setup; preserve the project's component base, tokens and package runner. |
| Fluid Functionalism registry components or motion system | `fluid-functionalism` | Use for existing @fluid projects or explicit Fluid Functionalism requests. Generic React/shadcn motion follows [motion routing](motion.md). Verify library requirements before integration. |
| Requested Agentation toolbar setup | `agentation` | For authorized setup in a compatible project. Annotation review belongs to [interface review](interface/review.md). |

For a broad UI build/redesign, keep the existing interface owner and consult only
the relevant specialist references during its implementation phase. These skills
do not replace visual direction or holistic interface review. Generic module/API
architecture stays with system-design. Plain Nunjucks markup uses eleventy-nunjucks;
React and shadcn guidance applies only where those dependencies are present.

For React 19, ref-as-prop and use(context) are supported options. useContext
and forwardRef remain supported. Preserve APIs required by older React callers.
Tailwind v4 migration does not require a React 19 migration or blanket refactor.
Check installed versions and the [React API reference](https://react.dev/reference/react)
before applying version-dependent advice.

Installing these packages does not configure MCP servers, add application
components, enable hooks or authorize dependency changes. Preserve all supporting
rules, assets and scripts; load references on demand. vercel-react-best-practices
remains a future-review candidate, not an installed owner.
