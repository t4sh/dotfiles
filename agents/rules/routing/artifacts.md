# Brand and artifact skill routing

Load this reference for brand identity, UI concept images, reference boards, live component canvases, device frames, static visual art, or artifact theming.

| Request | Primary owner |
| --- | --- |
| Generate a brand identity board, logo system, identity deck, or brand-kit image | `brandkit` |
| Find cross-domain visual inspiration and build a source-linked moodboard | `find-references` |
| Explore existing production components and their variants in a pan-and-zoom canvas | `component-canvas` |
| Frame an actual screenshot, recording, or live mockup in measured device hardware | `device-frames` |
| Stage synthetic product UI, cursor walkthroughs, or hero/feature illustrations | `stageshow` |
| Create an interactive Hairline isometric illustration | `hairline-create` |
| Rebuild a supplied SVG into a Hairline figure | `hairline-adopt` |
| Make a typography-led poster preserving supplied copy | [typographic-poster-design](../../skills/creative/typographic-poster-design/SKILL.md) |
| Explicitly invoke imagegen-frontend-web for website section comps | `imagegen-frontend-web` — named only |
| Explicitly invoke imagegen-frontend-mobile for mobile screen/flow concepts | `imagegen-frontend-mobile` — named only |
| Create original static poster or artwork as PNG or PDF | `canvas-design` |
| Apply a preset or custom theme to a slide deck, document, report, or similar artifact | `theme-factory` |

Do not use these artifact skills as application design-system or product-interface implementation authorities.

Use `ui-research` for evidence-based product interaction recommendations. Keep `component-canvas` as a dev-only preview of real components, using existing public APIs and synthetic data. `variant` compares alternatives; `break` stress-tests a component. Restrict reference searches and file access to the requested material, and keep local preview servers within host policy.

Use staged demo code for requested synthetic visuals, isolated from production UI. Use device frames when the content is a real capture. Hairline owns its specific interactive illustration method.

The two imagegen frontend skills produce images through the existing imagegen
backend. Generic design or website requests retain their current owners. Honor
the requested image count; clarify an unspecified batch size before rendering.
Additional generations require scope for those renders. Preserve existing brand
and design authorities, and hand implementation to the normal interface owner.
