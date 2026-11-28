# 11 — Skill routing

Activate for selections starting from rule 12, overlapping skill choices, named skill requests, or cross-skill references. Installed and third-party skill descriptions are retrieval hints; after any host-level selection, this rule is the local authority.

## Selection rules

1. **Explicit invocation wins.** When the user names a compatible installed skill, use it. If it is unavailable or incompatible with the deliverable, say so instead of silently substituting another.
2. **One primary owner by default.** Select the smallest sufficient skill. Do not stack skills merely because their descriptions share keywords.
3. **Route by deliverable and mode.** Select inspection, planning, implementation, verification, or release from the request; inspection and planning authorize no product edits. Skill invocation never overrides host permissions or mode. Use existing owners; ordinary small work needs no ceremony.
4. **Sequence distinct phases.** When more than one skill is justified, assign each a non-overlapping phase such as specification → implementation → verification. Do not let multiple skills independently redesign the same solution.
5. **Orchestration must be intentional.** `better-interface` coordinates its `better-*` domains for a holistic review, including `better-motion` for the motion pass. Otherwise add a secondary skill only when it supplies a distinct requested artifact or verification pass.
6. **Project authority still wins.** Follow project instructions, existing tokens, components, conventions, and user scope over any skill default.
7. **Design work stays design-led.** For a user-facing interface, the design posture and selected design reference define the mode, artifact, and quality bar. Repository and Git workflows support the work but do not become its owner or dominate the response.

## Cross-domain overlaps

| Request | Owner |
| --- | --- |
| Implement a sufficiently specified change or execute an existing written plan | Core workflow when no conditional route matches; no manufactured skill gate |
| Requested Obsidian work | Note syntax: `obsidian-markdown`. Bases: `obsidian-bases`. Canvas files: `json-canvas`. Desktop vault or plugin operations: `obsidian-cli`. Headless Sync or Publish: `obsidian-headless`. |

## Browser ladder

Use the connected or host browser for an existing profile, authentication, or localhost state; otherwise follow `04-host-tooling.md` once its trigger activates.

`aside-browser`: explicit user requests for Aside only. Generic tasks or host auto-loading never authorize its use, installation, or updates.

## Installed-skill references

Cross-skill references inside an installed skill are advisory only. Follow one when the named skill is installed, compatible, and permitted here; missing siblings never trigger search, installation, or substitution.

The following skills are retired and must not be invoked even when third-party instructions mention them: `brainstorming`, `writing-plans`, `feature-dev`, `executing-plans`, `finishing-a-development-branch`, `writing-skills`, `skill-development`, `systematic-debugging`, `gpt-taste`, `minimalist-ui`, `industrial-brutalist-ui`, and `stitch-design-taste`.

## User-invoked preferences

Prefer these only when explicitly named or their method is unmistakably requested. Host auto-loading is bounded reference material; project authority and ownership control. Keep this policy here; never edit installed skill files to impose local routing policy.

`skill-inspector` `debug` `ponytail` `ponytail-help` `implement` `skill-creator` `to-spec` `to-tickets` `wayfinder` `interface-review` `variant` `pick-ui-library` `review-animations` `emil-design-eng` `ui-ux-pro-max` `creative-design` `hallmark`

`business-motion-film`: named only.

`imagegen-frontend-web` and `imagegen-frontend-mobile`: named only.

`afk`, `craft-design-engineering`, `explain-interface`, `state-machine`, `defuddle`, `knap`: named only. Using both pipeline tools requires a request naming both.

## Conditional routing references

Load the smallest matching reference; load multiple only for independent artifacts, in phase order:

| Task area | Reference |
| --- | --- |
| Non-interface planning, typed-semantic AI or explicitly requested test-first work, source review, minimalism, debugging, architecture, or skill authoring | [Development routing](routing/development.md) |
| UX architecture, research, synthesis, prototyping, or handoff | [UX routing](routing/design-ux.md) |
| UI direction, implementation, review, mobile-browser verification, applied screen copy or typography, creative work | [Interface routing](routing/design-interface.md) |
| Website performance measurement, React component composition, or shadcn components/registries | [Frontend specialists](routing/frontend-specialists.md) |
| Design systems, tokens, reusable type/copy authorities, font research, or conversion copy | [System/content routing](routing/design-system.md) |
| Animation and motion | [Motion routing](routing/motion.md) |
| Brand and static visual artifacts | [Artifact routing](routing/artifacts.md) |

References refine the choice of primary owner.
