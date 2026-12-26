---
name: elyx
description: Elyx is a design tool with local, AI-friendly `.elyx` files for screens, components, layouts, flows, and design systems. MANDATORY Use this skill before you read, reason about, or answer any question about Elyx or `.elyx` files. That includes authoring, editing, validating, inspecting, reviewing, refactoring, comparing, and recommending changes, and read-only analysis that produces no edit. Do not reason about `.elyx` files from source text alone. Imports, instances, overrides, and layout resolve only through the `elyx` CLI.
metadata:
  version: "1.0.3"
---

## How to work in Elyx

This workflow uses the `elyx` command from the public `@elyx-design/cli` npm
package. Before you work with Elyx files, run `elyx --version` to confirm that
`elyx` is on your `PATH`. If it is not, ask the user to install it. For
example:

```bash
npm install --global @elyx-design/cli
```

If a CLI error suggests the CLI is older than the project, such as an unknown
field in `elyx.json`, tell the user in one line: update the Elyx app if
`elyx` came with it, or update `@elyx-design/cli` if they installed it
from npm.

For the authoritative list of flags, run `elyx --help` or `elyx <subcommand> --help`.

### Use `find` and `tree` to see the resolved scene

Use `find` and `tree` to read the scene after imports, instances, overrides, layout, and geometry resolve:

- `find --ref`: get the final data and bounds of one layer by its exact ref.
  `elyx find path/to/file.elyx --ref ctaButton`

- `find --at`: get the topmost rendered layer at a board-space point.
  `elyx find path/to/file.elyx --at 420,180`

- `find --in`: get the layers that intersect a board-space rectangle, or that the rectangle contains.
  `elyx find path/to/file.elyx --in 0,0,800,600`
  `elyx find path/to/file.elyx --in 0,0,800,600 --contain --click-through`

- `tree`: get the semantic layer tree of a file, or of one internal source ref, with children, instance source references, layout, position, constraints, text, and style.
  `elyx tree path/to/file.elyx --ref OnboardingWelcome`
  `elyx tree path/to/file.elyx --ref OnboardingWelcome --depth full`

Pass each point or rectangle as one comma-separated argument, such as `--at "420,180"` or `--in "0,0,800,600"`. Quotes are optional for these values. Negative coordinates also work, for example `--at=-10,20`.

The results use these conventions:

- `localBounds` is geometry in the layer's own space. `absoluteBounds` is geometry in board space.
- In the tree, `position` is the resolved local placement. `constraints` are the stored values that drive layout.
- A value bound to a design token appears as `{"value": …, "token": "<file>#<group>.<member>"}`. The token is the same in every context.
- `instanceOf` gives an instance's source `file`, `symbol`, and `variant`.
- The tree depth accepts `shallow`, `full`, or a non-negative integer. An integer limits how many instance boundaries the tree crosses.

### Start code from `css`

When you implement a design in code, start from `elyx css` instead of recreating styles from `tree` output. It writes one class per rendered layer, with token references, stack layout, positioning, and clipping resolved. Add `--format json` to get each rule's declarations and the layer `target` it styles.

`elyx css path/to/file.elyx --ref OnboardingWelcome`

### Leave review comments with `comment`

`elyx comment` reads and leaves comments on a file's layers. Your organization's members see them in the Elyx app. Comments need an Elyx account and a Pro plan. If a command exits 4, the user is not signed in: ask them to run `elyx auth login`. If it exits 5, their organization's plan doesn't include comments: tell them in one line, and don't retry.

```bash
elyx comment list path/to/file.elyx --json
elyx comment add path/to/file.elyx --layer card.title "Title wraps at 320px"
elyx comment reply <thread-id> "Fixed: the title now truncates"
elyx comment resolve <thread-id>
```

`--layer` takes a ref that `find --ref` accepts. `add` prints the new thread's ID. Leave comments only when the user asks for review feedback as comments. Resolving can't be undone: leave threads open for the user to resolve, unless they ask you to or you're certain you fixed everything a thread raised and no one is still discussing it.

### Name things the way users do

When you describe or name Elyx objects, follow these rules:

- Say “layer”, “component”, or “screen” for visual design objects.
- The declaration symbol before `=` is the layer’s name, and the canvas labels the layer with it. The name must be valid Elyx syntax, so no spaces or punctuation other than `-` and `_`, and unique among its siblings. Pick names that are descriptive and semantic, not abstract or generated-looking. For an exported layer the name is its identity across the project, so don’t rename it just because you are passing through.
- `doc:` is a layer’s documentation, and the inspector labels it Documentation. On the canvas, docs draw as callouts beside their top-level layer: its own doc first, on its left and level with its top, in darker semi-bold text, then the docs of layers inside it.
- Say “symbol” for source identity, imports, references, arguments, and renames.
- Say “token” for design tokens. Say “variable” only for other reusable values that are not layers.

### 1. Orient

Before you assume anything from source examples, use `elyx man` to learn Elyx syntax, concepts, properties, and component semantics. `elyx man` prints the overview manual. `elyx man <topic-or-schema-path>` prints one topic, such as `elyx man components`, `elyx man instance`, or `elyx man frame.width`. If you do not know the right path, run `elyx man --list`.

Before your first edit, run `elyx diagnostics` with no target to learn which warnings the project already has. Step 4 compares against them.

### 2. Author

The project usually already has a design system and its own file vocabulary.
Reuse and import its existing building blocks. Do not build a parallel system.

Prefer composition to recreation. Import and instantiate existing components
instead of rebuilding them from raw layers.

If the project has React components, you can preview them as images, with no
dev server or Storybook, so a design can start from what the codebase
already has, and a design can place instances of them. These are code
components. The `code` documentation covers the setup.

Some things are drawn from a value rather than laid out: an activity ring
filled to a progress, a sparkline of data, a waveform, a partial star
rating, signal bars, a QR code, a polygon with any number of sides. Layers
can only fake these, one fixed value at a time. When asked for one, suggest
a code component instead and say why: a small React component, whose props,
such as `progress`, the inspector sets. One that shows a set of values,
such as a chart or a waveform, makes them up from a `seed` rather than
taking or fixing the data, so a designer can get another plausible one by
changing a number. This holds whatever the product is built with, an iOS app
included. Make it when the user agrees, or when the request already says the
value must change. Keep everything else in layers: a card that holds a ring
is still a frame, with an instance of the ring inside it. It's a component
like the project's others, so put its file where the project keeps them and
name it as they're named. Never put it in `.elyx-untitled`, beside an
untitled file: that folder is temporary, and the component is lost once the
user saves the file. The `code` documentation's Write a code component
section covers how to write one and choose its props. 

To learn how Elyx projects are organized, run `elyx man project-structure`.
To learn component composition and override semantics, run `elyx man components`, `elyx man instance`, and `elyx man variants`.
To learn how a design uses a codebase's React components as code components, and how to set them up and preview them, run `elyx man code`.

When you add or change structure, follow these rules:

- Before you write a property you have not used yet, read its documentation. Elyx ignores a property it does not know.
- Import shared components, tokens, and blocks where you can.
- When you create or link a variant, use `@variant` on an instance of its base. It already behaves as a component; do not enable the inspector's Component option (add `export`) just to make it a variant. Export it only when it needs to be reusable outside its file, such as an external variant offered in another file's variant picker.
- Use stacks and `.auto` sizing for normal interface layout. The `frame.layout` documentation describes them.
- Keep overrides local and intentional.
- Add a `doc:` when a layer needs explaining and the design can’t show it: what a screen or example is for, the state it represents, how it behaves, or a constraint for whoever builds it. Don’t repeat the layer’s name or describe what is already visible. Most layers need none. Keep it short, and keep existing docs unless the task calls for changing them.
- A top-level layer’s `doc:` reads as its heading: a short line saying what the screen or example shows, such as the state it is in. The canvas folds one longer than five lines behind a button. Put explanations of how a part behaves in the `doc:` of the layer they are about, not in the top-level layer’s.
- The canvas labels each top-level screen or example with its name. Don’t add text layers around a screen or example for a heading or description; use its name and `doc:`. Text that belongs inside the interface still uses text layers.
- For icons and other vector artwork, write a small SVG file and import it as an asset. The `assets` documentation shows how, including tinting it with `fill`. Do not substitute arbitrary Unicode characters for icons. For SF Symbols with a text representation, use the verified character and explicitly select a compatible SF font. Verify that it contains the glyph.
- Rename symbols one source file at a time. Before you move on, repair the local references and all direct and transitive consumers.
- Before you reason about instances or overrides, read the resolved structure and geometry from the tree.

#### Leave space between canvas items

When you place separate screens, frames, or component examples on a board,
leave at least 48px between the edges of adjacent items. Aim for a gap of at
least 20% of the larger item’s size along the spacing direction. That is the
width for items side by side, and the height for items stacked vertically. For
example, two 1920px-wide screens side by side need about 384px or more between
them, not 48px.

The 20% target is a guideline, not a rigid rule. Keep spacing consistent
within groups. To measure gaps, use the resolved bounds of the items. This
guidance covers the space between distinct canvas items. It does not cover
padding or gaps inside a screen or component, or intentional overlaps. Do not
re-space unrelated content unless the user asks.

Leave room for what the canvas draws around each item: its name label just
above it, and its `doc:` and the docs of layers inside it as callouts about
220px wide beside it, its own first on the left. Keep these clear of neighbouring
items: when items sit side by side and the one on the right has a `doc:`, or
holds layers that do, leave at least 300px between it and the item to its left,
even where the 20% guideline asks for less. A render of the whole file or of a top-level layer shows them as the
canvas does, so render the arrangement to review it. When an annotation
overlaps another item, move the items apart; do not shorten or remove the
name or doc to make room.

### 3. Render the result

```bash
rg -n --glob '*.elyx' '@context\s*\(' .    # find the context axes and values in the workspace
elyx render path/to/file.elyx -o <tmp>/out.png
elyx render path/to/file.elyx --context appearance=dark -o <tmp>/out-dark.png
elyx render path/to/file.elyx --ref <name> --context appearance=dark --context lang=pt -o <tmp>/out.png
```

Use `render` whenever the visual result matters. Do not assume that a `.elyx` change is correct from its source text alone.

A render is for you to look at, not part of your work. Write it to a temporary directory outside the repository, shown as `<tmp>` above, then view the PNG. Do not save renders in the project or commit them unless the user asked for the image files.

To render one layer, use `--ref <name>`. To render with custom contexts without changing the source file, repeat `--context axis=value`. Use the context choices registered by the document's imports and `@variants(...)`. Before you render, search the workspace's `@context` annotations to learn the available axes and values.

To preview a React module's components, run `elyx code preview path/to/Module.tsx -o <tmp>/preview`. It needs no dev server, Storybook, or custom harness. It writes one PNG per exported component and prints a JSON report: each component's status (rendered, threw, or empty), size, props schema, render diagnostics, and image path. To preview one export, pass `Module.tsx#Export`. To choose how it renders, repeat `--prop name=value` and set `--width`. A component that throws is a row in the report and doesn't fail the command.

To show a React component in a design as it ships, place an instance of it, as a code component: `import "components/Button.tsx" as button`, then `save = frame : button.Button { props: {label: "Save"} }`. Code imports follow Elyx's file-path rules (bare from the project root by default, `./`/`../` relative to the document, `@name/` for an Elyx dependency), except relative paths may reach outside the Elyx project. Always include the file extension; `#` imports, tsconfig aliases, and bare npm package names aren't supported in `.elyx` imports (re-export npm packages from a local `.ts`/`.tsx` file instead). The instance renders the component; edit it only through its props. Its `@media` queries and `window.innerWidth` answer for the screen it sits in, its outermost frame on the canvas, so place it in a phone-sized frame to see its phone layout; its `@container` queries answer for the size their container lays out at. See `elyx man code`.

To get a codebase's components ready to place as code components, follow "Set up code components" in `elyx man code`. When a preview's status is `threw`, the report gives the reason:

- **A missing provider or context.** Add a provider every component needs to the root that the report's `root` names. If `root` is null, make a root and name it with `elyx.root` in the package's `package.json`. For a value of one of the project's own types, as a prop or from a context, write an adapter. Both change the code project, so say so in your final message.
- **A missing parent, or a prop that `--prop` can't set.** Preview again with `--tsx`, and pass `Module.tsx#Tabs.Root` to say what the module shows. `--tsx` takes a module's text, and its default export renders as if the file sat beside the component. It checks a render and saves nothing, so it changes nothing for an instance in the app.

Converting a component to Elyx layers is something people start themselves in the app. Run `elyx code convert` only when the user asks for a conversion, and don't offer one as a next step. Read "Convert" in `elyx man code` first: it covers the command, its report, and the order to convert in. Render each source you write with `elyx render` before you describe it, because a conversion can succeed and still look wrong.

The app's Preview of a `.tsx` file shows that file's exports, filled the same way. If someone wants to see a component there that needs a parent or realistic data, write an ordinary module that assembles it and exports what to show, and have them preview that file. It can have any name, and no convention applies. It changes the code project, so write one only when they ask, and say so in your final message.

The `render` scale defaults to 1. Add `--scale 2` only for fine detail, because it produces four times the pixels.

### 4. Check the project

When your edits are done, normalize each changed file in place. Then check the
whole project for errors and warnings.

```bash
elyx normalize -w path/to/file.elyx
elyx diagnostics   # no target: checks every file in the project
```

A target, such as a file or a folder, checks only that target, and a folder
that is one member of a workspace leaves out the other members. Add
`--importers` to also check every file that imports a target, directly or
through other files, in any member:

```bash
elyx diagnostics --importers path/to/component.elyx
```

Other files may use what you change: a component, a layer inside one, a
variant, or a token. A reference that your change breaks is reported in the
file that uses it, not in the file you edited, so a clean check of the edited
file does not prove the change is safe.

So check the whole project, not only the files you changed. Check it once
before your first edit, to learn which warnings it already has, and again when
your edits are done. Resolve every warning that is new, or account for it
explicitly. Leave the warnings that were already there unless the task is
about them.

While you work, after you change one of those, check its file with importers,
as shown above, to see right away whether a file that uses it broke. That
check does not replace the whole-project check at the end.

If normalization reports that it fell back to syntax-only formatting, the file
loaded with problems, so it was only formatted. Fix the problems it lists,
then normalize the file again.
