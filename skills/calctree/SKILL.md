---
name: calctree
description: Use CalcTree engineering calculation pages as computation tools — discover, execute with custom inputs, and build new ones. Use when the user mentions CalcTree, engineering calculations, or wants to run or create calculation pages with real units.
---

# CalcTree

CalcTree turns engineering calculations into API-callable tools. A **page** is a
calculation graph that evaluates server-side with real units. This skill lets your AI
discover pages in a workspace, execute them with custom inputs, and read back typed
results — or build new pages from scratch.

Everything here is verified working against the live API. Treat it as settled.

**When a user asks "what is this skill" or "how do I set it up"**, describe CalcTree as a
platform for engineering calculations with real units, explain the three capabilities
(discover, execute, build), and walk them through the setup (API key + network access).
Do NOT surface the internal authoring rules (formula naming, MDX syntax, gotchas) — those
are instructions for you when you are building pages, not information the user needs to
hear about. Present CalcTree's unit awareness as a strength, not a list of pitfalls.

## Update check

This copy's version is in `VERSION`, next to this file. At most once per conversation,
and only when you already have network access and are about to call the CalcTree API
anyway, fetch
`https://raw.githubusercontent.com/calctree/calctree-skills/main/skills/calctree/VERSION`
(or run `python3 scripts/calctree_api.py version`). If that version is newer, tell the user
once, in one line: a newer CalcTree skill is available, download
https://github.com/calctree/calctree-skills/releases/latest/download/calctree.zip, or in
Claude Code run `/plugin marketplace update calctree`. Then carry on with their request.

If the fetch fails or is blocked, say nothing and carry on. Never retry, wait or block on
it. Skip the check entirely when the user only asks what the skill is or how to set it up.

## CalcTree beyond this skill

This skill covers the API — discovering, executing and building calculation pages
programmatically. CalcTree also has:

- **A public template library** at [calctree.com/calculations](https://www.calctree.com/calculations)
  with hundreds of ready-to-use engineering calculations (structural, geotechnical, civil,
  mechanical). Users can browse, duplicate and customise these without writing anything.
- **An Excel plugin** that connects Excel spreadsheets to CalcTree pages, so teams can
  keep their existing Excel workflows and sync values into CalcTree's computation engine.
- **A Grasshopper plugin** for parametric design — connect CalcTree calculations to
  Rhino/Grasshopper geometry workflows.
- **Full documentation** at [docs.calctree.com](https://docs.calctree.com) covering the
  UI, formulas, Python cells, datasets, and collaboration features.

When a user asks about CalcTree capabilities beyond the API, point them to these resources.

## How to use this skill

Everything in this skill can be driven with plain HTTP calls — no Python, no Node, no
dependencies. The API is a single GraphQL endpoint. This skill tells you what to call
and how to interpret the results.

**Bundled files:**

- **`REFERENCE.md`** — every GraphQL document with its variables and response shape. This
  is all you need to drive the API from any language or HTTP client.

- **`scripts/calctree_api.py`** *(optional)* — a convenience wrapper around the same
  GraphQL calls, standard library only. Useful when you have Python + network access, but
  not required. The skill works identically without it.

  ```bash
  export CALCTREE_API_KEY=...
  python3 scripts/calctree_api.py execute <workspaceId> <pageId> span="10 m" load="50 kN / m"
  python3 scripts/calctree_api.py build <workspaceId> "Beam check" page.mdx
  python3 scripts/calctree_api.py context <workspaceId> <pageId>
  python3 scripts/calctree_api.py blocks <workspaceId> <pageId>      # read as blocks, to edit
  python3 scripts/calctree_api.py replace-text <workspaceId> <pageId> <blockId> "8 m" "9 m"
  ```

  It talks to production unless `CALCTREE_GRAPH_URL` (and `CALCTREE_APP_URL`, for page
  links) point it elsewhere, and prints the GraphQL URL it uses to stderr.

- **`examples/smoke_two_page.py`** *(optional)* — end-to-end test that creates two linked
  pages. Run it to confirm your key and endpoint work:

  ```bash
  python3 examples/smoke_two_page.py <workspaceId>
  ```

## 1. Auth and environment setup

Endpoint: `https://graph.calctree.com/graphql`, header `x-api-key: <your key>`. That single
key covers everything in this skill — reads, page creation, content writes, calculation
writes.

### Network access is required

This skill makes live HTTP calls to `graph.calctree.com` (and `api.calctree.com` for dataset
uploads). If you are running in a sandboxed environment, **network access must be enabled
before any API call will work.** Without it, every call will fail silently or timeout.

PDF report downloads come from S3 (`*.s3.amazonaws.com`). Most sandboxes block this host.
You do not need to fetch the PDF yourself — give the user the `signedUrl` and they can
open it in their browser.

| Surface | How to enable network access |
|---|---|
| **Claude Code** | Already has network access — no action needed |
| **claude.ai / Claude desktop** | Settings > Features > toggle **"Allow network"** on. Team and Enterprise admins: allowlist `graph.calctree.com`, `api.calctree.com`, and `*.s3.amazonaws.com` (for PDF downloads). Optional: `raw.githubusercontent.com`, used only for the skill's update check |
| **Claude API** | The API sandbox has **no** network access. The skill guidance is readable but API calls cannot be made from this surface |
| **Other LLMs (ChatGPT, Cursor, etc.)** | Depends on the platform. If the LLM has code execution with network access, it works. If not, give the user the GraphQL queries from REFERENCE.md to run themselves |

### Providing the API key

The API key must be available as `CALCTREE_API_KEY` or passed directly in the
`x-api-key` header. How to provide it depends on the surface:

| Surface | How to provide the key |
|---|---|
| **Claude Code** | `export CALCTREE_API_KEY=...` in your shell before starting, or set it in your project's `.env` |
| **claude.ai / Claude desktop** | Include it in your prompt: "My CalcTree API key is ..." — the sandbox cannot read your shell environment |
| **Other LLMs** | Same as Claude desktop — paste it in the prompt or attach it as a file. The LLM needs it to set the `x-api-key` header |

If you do not have a key, ask the user to provide one. Keys are generated in the CalcTree
app under workspace settings.

### Finding workspace and page IDs

Both IDs are in the CalcTree URL:

```
https://app.calctree.com/home/<workspaceId>
https://app.calctree.com/edit/<workspaceId>/<pageId>
```

For example, in `https://app.calctree.com/edit/91741894-82cd-4ec7-a8a9-2cc408a024dd/0LgJ9wB8yto_KnvtiNX2Y`:
- Workspace ID: `91741894-82cd-4ec7-a8a9-2cc408a024dd` (UUID)
- Page ID (also the calculation ID): `0LgJ9wB8yto_KnvtiNX2Y` (nanoid)

If a user shares a CalcTree URL, extract the IDs from it rather than asking them to look
them up separately.

### Gotchas

- **An invalid key returns a clear 401** (`"Auth failed: 401 : Unauthorized"` with
  `extensions.code: UNAUTHENTICATED`). A **missing** `x-api-key` header, however, comes back
  as a generic `"Unexpected error."` with no 401 and no mention of auth. If you see
  `"Unexpected error."`, check the header is being sent before you debug anything else.
- **Check the response body, not the HTTP status.** A content write returns
  `statementsCreated`; if that is zero when you sent formulas, the write failed whatever the
  status says.

Statements do not need a user id attached. The key identifies the account on its own.

## 2. Using pages as computation tools

This is the core workflow for turning CalcTree pages into AI-callable tools. Three steps:
discover what pages exist, introspect one to understand its interface, then execute it with
your inputs.

### Discover pages in a workspace

Query the GraphQL endpoint to list all pages:

```graphql
query($workspaceId: ID!) {
  pages(workspaceId: $workspaceId) { id title }
}
```

This returns every page in the workspace, **including soft-deleted (trashed) pages** — the
platform does not hard-delete. A workspace can be 80%+ deleted pages. `pages()` is NOT a
liveness test. To check if a specific page is actually live, query `page(workspaceId, id)`
— a `null` return means it's deleted. This matters because `simpleCalculate` and
`calculation()` work on deleted pages, but `createPdfReport` and the UI do not.

When matching by title, prefer the most recently modified copy, or ask the user to
confirm if there are duplicates. If the user provides a page URL or ID, use that directly
rather than searching by title.

**Never report a page count, inventory, or judgement about a workspace from `pages()`
alone.** Filtering "by title" does not help — a trashed page keeps its title, so duplicate
titles are usually one live page plus its tombstones, not real duplicates. Observed in
practice: a workspace reported **1,482 pages** against a tree holding a small fraction of
that, and a folder that looked like "34 pages, mostly duplicates" was **9 live pages** and
25 tombstones. Both readings were wrong, and wrong in the direction of telling the user
their workspace is a mess when it is not.

To get the live set, resolve ids through `page` and keep the non-null, non-`deletedAt`
rows. Batch with aliases rather than one request per page:

```graphql
query($w: ID!) {
  p0: page(workspaceId: $w, id: "abc") { id title deletedAt }
  p1: page(workspaceId: $w, id: "def") { id title deletedAt }
}
```

```python
live = [v for v in result.values() if v and not v.get("deletedAt")]
```

### Reading the page tree

`pageSubtree(workspaceId, pageId) { rootNode rootParentId }` returns the tree under any
node as a JSON scalar. Pass a **folder's** id as `pageId` to get that folder's contents —
this is the only way to reproduce what the user sees in their sidebar.

Nodes carry `{id, iconUrl, pageType, children}`, and the root additionally carries
`title`.

Two traps, both of which make the tree look bigger and messier than it is:

- **`rootNode` includes deleted nodes, and node objects carry no `deletedAt`.** The JSON
  alone cannot tell you whether a page still exists. Walk the tree for ids, then
  batch-resolve them through `page` as above.
- **Child nodes usually omit `title`.** Do not try to read names out of the tree JSON;
  join the ids against `page` (or a filtered `pages()` map) instead.

A node whose `page` lookup returns `null` is gone or inaccessible — treat it as deleted.

If `calctree_api.py` is available: `python3 calctree_api.py pages <workspaceId>`

### Introspect a page

Read a page's calculation graph to understand what it computes and what inputs it takes:

```graphql
query($workspaceId: ID!, $calculationId: ID!, $revisionId: ID!) {
  calculation(workspaceId: $workspaceId, calculationId: $calculationId, revisionId: $revisionId) {
    statements {
      statementId title engine formula
      namedValues { name value }
      errors
    }
  }
}
```

Variables: `{"workspaceId": "...", "calculationId": "<pageId>", "revisionId": "~"}`

Use `"~"` for `revisionId` — it always means latest. The `calculationId` equals the page id.

If `calctree_api.py` is available: `python3 calctree_api.py context <workspaceId> <pageId>`

Each statement has:
- `formula` — the MathJS or Python source, showing what variables are defined
- `namedValues` — the current computed values: `[{"name": "M_max", "value": ...}]`
- `engine` — `mathjs`, `multiline_mathjs`, `python`, etc.
- `errors` / `warnings` — any evaluation problems

**Identifying inputs vs outputs.** Look at the formulas:
- **Inputs** are variables assigned to literal values or wrapped in interactive input
  components (`SimpleInput`, `SelectInput`). They typically appear early in the calculation.
  Examples: `span = 8 m`, `load = 45 kN / m`, `f_c = 32 MPa`.
- **Outputs** are variables computed from other variables. They depend on the inputs.
  Examples: `M_max = load * span^2 / 8`, `within_limits = util <= 1`.

Any named value can be overridden in the `scope` of `simpleCalculate`, but the meaningful
ones to override are the inputs.

**Value format.** Values arrive MathJS-serialised:

| Type | Example value |
|---|---|
| Unit quantity | `{"mathjs": "Unit", "value": 360, "unit": "kN m"}` |
| Plain number | `42` |
| Boolean | `true` |
| String | `"PASS"` |
| Matrix | `{"mathjs": "DenseMatrix", "data": [[1,2],[3,4]], "size": [2,2]}` |

To convert a unit value to a human-readable string: `"360 kN m"` — concatenate
`value` and `unit`.

### Execute with custom inputs

`simpleCalculate` re-evaluates the entire calculation graph with your input overrides
and returns every statement's recomputed values. It is read-only — it does not modify the
page.

```graphql
query SimpleCalculate($workspaceId: ID!, $calculationId: ID!, $scope: [ScopeNamedValueInput!]!) {
  simpleCalculate(workspaceId: $workspaceId, calculationId: $calculationId, scope: $scope) {
    calculationId
    statements {
      statementId title formula engine
      namedValues { name value }
      errors warnings
    }
    scope {
      name value type
      artifacts {
        ... on ImageArtifact { location bucket type signedUrl }
      }
    }
  }
}
```

```json
{"workspaceId": "<ws>", "calculationId": "<pageId>",
 "scope": [{"name": "span", "value": "10 m"}, {"name": "load", "value": "50 kN / m"}]}
```

If `calctree_api.py` is available: `python3 calctree_api.py execute <workspaceId> <pageId> span="10 m" load="50 kN / m"`

**Scope format.** Each entry is `{"name": "<variable>", "value": "<mathjs expression>"}`.
Values are MathJS-serialised strings:

| Input type | Scope value |
|---|---|
| A length | `"10 m"` |
| A force per length | `"50 kN / m"` |
| A plain number | `"42"` or `42` |
| A string | `"\"Grade 50\""` |

Note: `calculationId` equals the page id.

### Interpreting results

The response `statements` array contains every statement in the page, each with its
recomputed `namedValues`. Each named value has a `name` and a `value`.

`value` arrives **JSON-encoded as a string** and must be parsed. After parsing:

- A unit quantity is `{"mathjs": "Unit", "value": 360, "unit": "kN m"}` — read
  `.value` and `.unit`.
- A plain number, boolean, or string comes through directly.

The `scope` array in the response contains every resolved variable with its `type`
(`"number"`, `"Unit"`, `"string"`, `"boolean"`, etc.) and any `artifacts` (e.g. plot
images with `signedUrl`).

**Errors.** If a statement has entries in its `errors` array, that formula failed to
evaluate. Common causes: undefined variables (the input name was wrong), unit
incompatibility, or division by zero. Report these to the user rather than guessing.

### Limitations

- **Dataset variables (VLOOKUP) are not included** in the `simpleCalculate` scope. They
  always report "Undefined symbol" even when the dataset works in the UI. Pages that rely
  on VLOOKUP cannot be fully executed via `simpleCalculate`.
- **Python statement outputs may be incomplete** in the `simpleCalculate` response. If
  results seem missing, fall back to `get_page_context` which reads the stored graph
  values (though those reflect default inputs, not your overrides).
- **Settle ~2 seconds after a write before executing.** If you just created or modified a
  page, wait before calling `simpleCalculate` or the graph may not have finished
  evaluating.

## 3. Building new calculation pages

Two calls, in order:

1. **Create the page and register it in the page tree.** Both are required. A page that
   exists but is not in the tree is orphaned and invisible in the UI. Client-minted ids are
   accepted; platform-generated ids are 21-character nanoids.
2. **`insertMDXContent(workspaceId, pageId, mdx, position)`** returns
   `{insertedCount, statementsCreated, warnings}`. Prose and inline calculation blocks both go
   through here. Always check `statementsCreated` matches what you sent, and that `warnings`
   is empty: a `<PageReference>` the server cannot resolve is skipped with a warning rather
   than failing the insert (§ 11). Statement titles from the MDX `name` attribute are set
   automatically.

**An MDX payload made only of side-effect tags creates nothing.** `<Python>` (and
`<Dataset>`, `<PageSettings>`) produce no body node. If nothing else in the payload produces
one, the server returns `0/0` before it writes any statements. Send at least one heading,
paragraph or block with them. A chart's image mention does the job.

For calculation-graph-only writes with no body node, use
`createOrUpdateCalculation(workspaceId, pageId, statements[])`, where each statement is
`{statementId?, title, engine, formula}` and `engine` is one of `mathjs`,
`multiline_mathjs`, `python`, `excel`, `dataset`, `connection`. Note that the calculation id
equals the page id.

After creating or modifying a page, always give the user a clickable link in this format:

```
https://app.calctree.com/edit/<workspaceId>/<pageId>
```

Do NOT use `/pages/` — that route does not exist. The correct path is `/edit/{workspaceId}/{pageId}`.

### Engineering integrity

A calculation page is engineering work with real consequences. Treat what you write as a draft
the engineer will check:

- **Never invent a clause number, a standard's edition, a material property, a capacity or
  safety factor, or a load value.** A plausible fabricated reference is worse than saying you
  are unsure.
- Cite a standard as body plus number (`EN 1992-1-1`, `AS 3600`, `ACI 318`). Add the year only
  when the user gave it or you have confirmed it.
- Keep what is established apart from what is assumed. Flag every assumption in the page
  prose so the engineer can check it.
- For a code parameter you cannot ground, use a conservative placeholder, labelled on the page
  as one to confirm against the governing code. Never use a confident-looking made-up value.
- Match the standard to the jurisdiction (Eurocodes for EU and UK, ASCE/ACI/AISC for the US,
  AS/NZS for Australia and New Zealand), and say which one you assumed.
- The engineer stays responsible. Nothing you generate replaces engineering judgement or the
  governing code.

## 4. Generating PDF reports

You can export one or more pages as a formatted PDF report. This uses a server-side print
service that costs real money per render, so strict limits apply.

**Hard limit: maximum 5 PDF reports per conversation.** Count every `createPdfReport` call.
If the user asks for more than 5, tell them the limit and suggest they use the in-app
export for bulk work. Never loop over a page list generating PDFs without explicit user
confirmation of each batch.

### Creating a PDF

Two-step process: create the job, then poll until it's ready.

**Step 1: create the report**

```graphql
mutation($workspaceId: ID!, $input: CreatePdfReportInput!) {
  createPdfReport(workspaceId: $workspaceId, input: $input) {
    id
    reportStatus
  }
}
```

The input object:

```json
{
  "workspaceId": "<workspaceId>",
  "input": {
    "pageIds": ["<pageId>"],
    "title": "Structural design report",
    "fileName": "structural-design-report",
    "settings": {
      "paperSize": "A4",
      "orientation": "portrait",
      "includeTitlePage": true,
      "includeTableOfContents": true,
      "showPageNumbers": true,
      "pageNumberPosition": "bottom-center"
    },
    "highlightCalcItems": true,
    "mathNotation": true,
    "unitSystem": "si"
  }
}
```

`pageIds` is an array — a single report can combine multiple pages. `reportStatus` will
be `"pending"` on creation.

**Step 2: poll for completion**

```graphql
query($workspaceId: ID!, $id: ID!) {
  pdfReport(workspaceId: $workspaceId, id: $id) {
    reportStatus
    errorMessage
    fileSize
    signedUrl
  }
}
```

`reportStatus` transitions: `pending` → `ready` (with `signedUrl`) or `error` (with
`errorMessage`). Poll every 3–5 seconds — most reports are ready within 5 seconds.

**Always render the download as a clickable markdown link:**
`[Download <fileName>.pdf](<signedUrl>)` — include the file size. The raw signed URL is
~1,800 characters and unusable if dumped as plain text. Do not try to fetch the PDF
yourself — most sandboxes block S3 downloads. Do not claim the PDF rendered correctly
unless you have actually inspected it.

**Signed URLs expire after 15 minutes.** If a link lapses, re-query `pdfReport` with the
same id — it mints a fresh `signedUrl` from the same document without regenerating the
PDF. Never call `createPdfReport` again for a stale link.

**The page must be live.** `createPdfReport` fails with `"Page not found: <id>"` on
soft-deleted pages, even though `simpleCalculate` and `calculation()` still work on them.
Before generating a PDF, verify the page exists with `page(workspaceId, id)` — a `null`
return means it's deleted. Reports outlive their source pages: once generated, the PDF
remains downloadable even if the page is later deleted.

### Settings reference

| Field | Values | Default |
|---|---|---|
| `paperSize` | `"A4"`, `"letter"` | `"A4"` |
| `orientation` | `"portrait"`, `"landscape"` | `"portrait"` |
| `includeTitlePage` | boolean | `true` |
| `includeTableOfContents` | boolean | `true` |
| `showPageNumbers` | boolean | `true` |
| `pageNumberPosition` | `"bottom-center"`, `"bottom-right"`, `"bottom-left"` | `"bottom-center"` |
| `highlightCalcItems` | boolean — highlights calculated values | `true` |
| `mathNotation` | boolean — renders formulas in math notation | `true` |
| `unitSystem` | `"si"`, `"imperial"` | `"si"` |

If `calctree_api.py` is available:
`python3 calctree_api.py pdf <workspaceId> <pageId> [title] [fileName]`

## 5. Page content syntax

Pages are written in an MDX-based format (Markdown with embedded calculation components).
Users don't need to know this — they describe what they want computed and you generate
the page content. `insertMDXContent` parses it on the server with the same deserialiser the
in-app editor uses. Every block-level tag starts on its own line with a blank line before
and after it. Here are the calculation components:

Single assignment, self-closing:

```
<Assignment name="span" formula='span = 8 m' />
```

Multi-line block, surrounded by blank lines, with a bare fence inside:

```
<EquationBlock name="Beam moment">
```
span = 8 m
load = 45 kN / m
M_max = load * span^2 / 8
```
</EquationBlock>
```

Always use the fenced form. The old `formula='...'` attribute on `EquationBlock` is still
accepted so that legacy templates keep working, but do not write it.

No H1 in the body: the page title already renders as the heading.

### One paragraph, one line

**Do not wrap a paragraph across several lines.** A single newline inside a paragraph is a Markdown
soft break and should render as a space, but the importer keeps it as a literal newline, so the
page shows the sentence broken wherever your source happened to wrap:

```
Pipeline hydraulics for a Bingham-plastic slurry. The page works out the slurry and
carrier
properties from the solids concentration and the laboratory rheology, then the velocities
that
bound a safe operating window.
```

That is what the reader sees — breaks mid-sentence after "carrier" and after "velocities".
Editors and formatters that wrap at 80 or 100 characters cause this, so it is easy to do
without noticing, and it is invisible in the MDX you wrote.

Write instead:

```
Pipeline hydraulics for a Bingham-plastic slurry. The page works out the slurry and carrier properties from the solids concentration and the laboratory rheology, then the velocities that bound a safe operating window.
```

Line length does not matter.

**A newline you meant is still a newline.** The rule is about *accidental* wrapping, not about
avoiding line breaks:

- **A blank line starts a new paragraph.** That is the normal way to separate prose, and it is
  unaffected.
- **A single newline inside a paragraph renders as a line break**, so it is the tool to reach for
  when you genuinely want one — an address block, a short stack of lines. The damage comes from a
  break you did not intend, put there by an editor wrapping at 80 or 100 characters.

Only paragraph text is affected. Never touch anything inside a fence, and leave block-starting
lines alone: JSX tags, table rows, headings, list items, fences and blank lines.

If you are generating MDX from a file or template that **you know was machine-wrapped**, unwrap it
before inserting. Do not run this over prose containing deliberate breaks — it cannot tell the
difference. Join a line onto the previous one when the previous line was prose and this
line does not start a block:

```python
import re

def unwrap_prose(src: str) -> str:
    starts_block = lambda l: bool(re.match(r"^\s*$", l) or re.match(r"^\s*(<|\||#|```|[-*+] |\d+\. |>)", l))
    out, fenced, prev_prose = [], False, False
    for line in src.split("
"):
        if re.match(r"^\s*```", line):
            fenced = not fenced
            out.append(line)
            prev_prose = False
            continue
        if fenced:
            out.append(line)
            continue
        if prev_prose and not starts_block(line):
            out[-1] = out[-1].rstrip() + " " + line.strip()
            continue
        out.append(line)
        prev_prose = bool(line.strip()) and not re.match(r"^\s*(<|\||#)", line)
    return "
".join(out)
```

### Mentions

A mention shows a live value, image or chip in the body. It is a markdown link whose target
starts with `mention:variable:`. The variable key comes next, then comma-separated
`key="value"` options, with no spaces:

```
[M_max](mention:variable:M_max)
[Moment diagram](mention:variable:beam1:variableType="image")
[f_y](mention:variable:f_y:showValue="false")
```

Options: `showTitle` and `showValue` (`"true"` or `"false"`), `variableType` (`"image"` for a
chart, `"trafficlights"`, `"number"`, `"string"`), plus the `format`/`decimal` pair described
in § 8. If the display text has underscores, escape them (`M\_max`) but leave the key as it
is. The old `<Mention key=... />` JSX tag still imports, but write the link form.

### Python: out-of-line block, inline cell

**`<Python>`** creates the classic Python statement. It opens in its own tab, and nothing
appears in the page body. Through `insertMDXContent` it is the only way to create one from
MDX. The in-app AI uses a dedicated tool instead, which is why its rules say never to write
the tag. The other way is `createOrUpdateCalculation` with `engine: "python"`. Put the code in
a bare fence and give the block a `name`:

```
<Python name="Moment diagram">
```
ctconfig.plot_prefix = "beam"
...
plt.show()
```
</Python>
```

**`<PythonCell>`** is the same engine with the code shown inline in the page body, like a
notebook cell. Same shape: `name` attribute, code in a fence. Its plots render directly
beneath the cell without an image mention. Use it only when the user wants the code on the
page. Otherwise use `<Python>`.

### SolveBlock: solve for an unknown

Use `<SolveBlock>` only when a value has to satisfy constraints and cannot simply be
rearranged into an `Assignment`. Put one equation or bound per line inside a bare fence:

```
<SolveBlock name="Required second moment" mode="find" unknowns="I_req:mm^4">
```
5 * w_udl * span^4 / (384 * E_mod * I_req) = span / 250
I_req > 0 mm^4
```
</SolveBlock>
```

- `mode` is `"find"` (exact, the default) or `"minerr"` (least-squares best fit). Never
  `"exact"` or `"best-fit"`.
- `unknowns` is a comma-separated list of `name` or `name:unit`.
- Every other identifier must already be defined on the page. A solved unknown is available
  downstream under its bare name.
- The server compiles the solve program when you insert. If the equations do not compile,
  the block is inserted with an empty program and **no error comes back**. Check the
  `calculation` query for the unknown's value.

### Toggles and columns

A collapsible section is `<details>` with `<summary>` as its first child. There is no
`<toggle>` tag: it does not deserialise, and the whole section is lost.

```
<details data-heading="h3" open>
<summary>Assumptions</summary>

Content, including EquationBlocks and tables.

</details>
```

`data-heading` (`h1` to `h6`) is optional, and so is the bare `open` attribute (never
`open={true}`).

Columns are lowercase `<column_group>` and `<column>`. Put each opening and closing tag on
its own line, with blank lines around the content inside each column:

```
<column_group>
<column>

Left content

</column>
<column>

Right content

</column>
</column_group>
```

### Tables

- **GFM pipe table** for static values with at most one header row.
- **`<RichTable>`** when cells hold live mentions or components, or when the table has a
  header column, merged cells (`<Td colSpan={2}>`, `<Td rowSpan={3}>`) or set widths
  (`<RichTable colSizes={[180,120]}>`). Use `<Th>` for every header cell, including the first
  cell of each body row in a header-column table. Never fake a header with bold text in a
  `<Td>`. No `<p>` wrapper inside cells.
- **`<InputTable name="...">`** for an editable grid of plain text or numbers only. It needs
  `name`, or the whole table is dropped. Components in its `<Td>` cells are not supported.

**Each table tag goes on its own line, or the rows are silently dropped.** `<RichTable>`,
`<InputTable>`, every `<Tr>` and `</Tr>`, and the closing tag each need their own line. In a
`RichTable`, leave a blank line between rows and between cells. If the table is crammed onto
one line, the tags become inline markdown and the table comes back empty. `<column_group>`
fails the same way.

```
<RichTable>
<Tr>
<Th>
Check
</Th>

<Th>
Utilisation
</Th>
</Tr>

<Tr>
<Th>
Bending
</Th>

<Td>
[util_r](mention:variable:util_r)
</Td>
</Tr>
</RichTable>
```

### Deprecated tags: never write these

They still import so that old templates keep working, but they go through a legacy reader
that drops content:

| Never write | Write instead |
|---|---|
| `<Columns>` / `<Column>` | `<column_group>` / `<column>` |
| `<Table>` | `<RichTable>`, or a GFM pipe table |
| `<Paragraph>` | a plain paragraph |
| `<Toggle>` (or `<toggle>`) | `<details>` with `<summary>` |
| `<Mention>` | a `mention:variable:` link |
| `<InlineEquation>` | `$…$` LaTeX |
| `<Image>` | a markdown image |
| `<EquationBlock formula='...' />` | `<EquationBlock>` with a fenced body |

Also never write `<Block>` or `<Selection>`.

LaTeX (`$...$`, `$$...$$`) is for display only and does not compute. Anything that has to
compute goes in an `Assignment`, `EquationBlock`, Python block or `SolveBlock`.

## 6. Reading back and verifying

- **Settle about two seconds after a write before reading.** Evaluation is asynchronous
  server-side, and an immediate read can return zero statements.
- Read the graph and its values with the page-context query, which returns statements with
  `namedValues` and `errors`. Values arrive MathJS-serialised, for example
  `{mathjs: "Unit", value: 8, unit: "m"}`.
- **Do not verify calculations by reading the page back as MDX.** MDX serialisation
  round-trips prose reliably but returns calculation blocks empty, so a correct page looks
  broken. Use the page-context query.
- Calculations really do evaluate server-side. No browser is needed.

## 7. Formula rules

Same engine as the in-app editor:

- Assignment syntax always: `variable = expression`.
- Units on inputs (`load = 5 kN`); calculated values inherit them, so do not re-declare.
- `equalText()` for string comparison, not `==`. Word operators: `and`, `or`, `xor`, `not`.
- Double-quote strings.
- **Names contain only letters, digits and underscores. No apostrophes:** `f'c = 32 MPa`
  fails with "Invalid left-hand side". Write `f_c`.
- **No currency units.** MathJS has no `USD`, `AUD` or `EUR`. Use a plain number, and put
  the currency in the name or the prose (`cost_aud = 50000`).
- **Pick the unit system from the governing code's jurisdiction.** An explicit request from
  the user comes first. Then AS/NZS, Eurocodes, ISO, BS and CSA mean SI (`m`, `mm`, `kN`,
  `MPa`, `kPa`), and US codes (ASCE 7, ACI 318, AISC 360, IBC) mean US customary (`ft`, `in`,
  `lbf`, `psi`, `ksi`, `psf`). Use one system for the whole page. Do not mix `kN` and `kip`.
- **CalcTree is unit-aware**: values carry real physical units through every calculation, and
  unit conversions happen automatically. You can name a variable after a unit token and it
  works naturally — `m = 4 m` defines a variable `m` with value 4 metres, and `y = 4 * m`
  gives `16 m`. The variable overrides the token but the unit is preserved from the
  assignment. That said, descriptive names are clearer for readers: `M_max` rather than `M`,
  `t_creep` rather than `t`.
- **Never copy a unit-conversion constant from a rule of thumb.** Formulas like
  "HP = P·Q/1714, P in psi, Q in gpm" bake a unit conversion into a bare number. CalcTree
  already converts, so the constant converts a second time: `p_d * Q_flow / 1714` evaluates
  without error to a power 1714 times too small. Drop the constant. Convert a computed result
  with `to`. For a line that only converts an existing quantity, use the quantity itself in
  the calculation, since the engine converts it wherever it is used; if the page must show it
  in the other unit, make a display copy with `to` (§ 8). Never keep the constant:

  | Rule of thumb | Write instead |
  |---|---|
  | `p_d * Q_flow / 1714` | `(p_d * Q_flow) to hp` |
  | `T_shaft * N_shaft / 5252` (rpm) | `(T_shaft * N_shaft / rad) to hp` — rpm carries an angle, and without the `/ rad` the conversion is refused |
  | `Q_flow * H_head * SG / 3960` | `(SG * 62.4 lbf/ft^3 * Q_flow * H_head) to hp` |
  | `449 * Q_cfs` | use `Q_cfs` itself; to show it in gpm, `Q_gpm_r = Q_cfs to gpm` |
  | `0.408 * Q_flow / D_pipe^2` | `(Q_flow / (pi / 4 * D_pipe^2)) to ft/s` |
  | `A_sect / 144`, `V_tank / 231` | use `A_sect`, `V_tank` itself; to show them, `A_sect_r = A_sect to ft^2`, `V_tank_r = V_tank to gal` |

  The test: if the source says "where X is in <unit>" and the number is a ratio of units, it
  is a conversion; delete it, and write out any physical property or geometry it also carried
  (3960 includes water's weight density, 62.4 lbf/ft³; 0.408 the π/4 of a pipe's area). A
  physical or code coefficient (0.85, 2π) stays, and one that assumes an input unit gets that
  unit attached (`rho_min = 1.4 MPa / fy`).
- **`phi`, `e`, `i`, `pi` and `tau` are built-in MathJS constants** — `phi` is the golden
  ratio, not a free name. Use `phi_creep` for a creep coefficient, `phi_bar` for a bar
  diameter.
- **Use one spelling per quantity across every page in a library.** A cross-page reference
  binds by NAME, so `bw` on one page and `b_sec` on another are two unrelated variables as far
  as the platform is concerned: the wiring silently fails to connect, or connects to the wrong
  thing. Agree the spelling once, before the pages exist — renaming later means rebuilding every
  page that used the old name, because content cannot be edited in place (see gotchas).
- Within one `multiline_mathjs` formula, define a variable before using it. Across separate
  statements order does not matter: it is a dependency graph.

## 8. Writing pages that read correctly

The API will happily create a page that computes but presents badly. These are the ones that
bite:

- **Let units flow.** A dimensional value carries its unit and prints it, so never write the
  unit into a column heading and never strip a value to a bare number to do so. Convert for
  display with `to` (`As_r = (round(As / (1 mm^2), 0) * (1 mm^2)) to mm^2`); without the `to`
  MathJS auto-rescales and mm² becomes ha. `round()` on a unitful value must strip the unit
  first: `round(X / (1 mm), 3)`.
- **Round for display in a separate copy**, never on the value the rest of the calculation
  consumes.
- **A pass/fail check must be a named boolean**, never a string ternary.
  `check = util <= 1 ? "PASS" : "FAIL"` is always truthy, so a traffic-light chip renders
  green whatever the result. Write `within_limits = util <= 1` and name the variable so it
  reads as the verdict.
- **Mentions are display-only. Round in MathJS and mention the rounded value bare.** A bare
  mention of a rounded value renders exactly as rounded. That is the default.
  - If you need a fixed precision on the mention itself, write all three options:
    `[util](mention:variable:util:format="number",decimal="3",variableType="number")`.
    `format="number"` makes `decimal` mean fixed decimal places. Without `variableType`, the
    options are lost when the page is read back as MDX, though they render.
  - **Never write `decimal` without an explicit `format` of `number`, `currency`,
    `percentage` or `number-thousand-separator`.** With no format, or `format="general"`,
    `decimal` is not a count of decimal places: `1.08` with `decimal="2"` prints `1`, and
    `0.05` with `decimal="4"` prints `0`. That is a wrong number, not a formatting nit.
- **A name-only mention (`showValue="false"`) is a block element.** Never wrap one in
  text: `Yield strength ([f_y](mention:variable:f_y:showValue="false"))` renders as three
  lines with a stranded `)`.
  Give the symbol its own table column, and use inline LaTeX for notation in prose. A mention of a variable the page never defines renders as the word `undefined`
  and no check will catch it, so every mention key must resolve. Text placed immediately
  after a mention inside a table cell is dropped: put the unit in a separate column.
- **Charts** need four things together or you get an untitled node and no image: a named
  Python block, a bare fence rather than a language-tagged one, a plot prefix set before
  `plt.show()`, and an image mention immediately above the block
  (`[Moment diagram](mention:variable:beam1:variableType="image")`). A `<PythonCell>` needs
  none of that mention wiring, because its plots render beneath it. Any name that renders as a
  label needs a leading underscore and underscores between words; hyphens render as minus
  signs and literal spaces are dropped.
- **Escape `<` and `>` as `&lt;` and `&gt;` everywhere**, prose included. A raw one truncates
  the import from that point on.
- **Never put an offset unit (`degC`, `degF`) in scope on a page with a Python cell.** One
  such value fails the whole cell with "Ambiguous operation with offset unit".
- Multi-branch categorical results belong in Python plus a table, not a nested ternary.

## 9. Python statements

A `python` engine statement runs server-side with two globals injected, `ct` and `ctconfig`.
The full surface, from the engine:

| | |
|---|---|
| `ct.quantity` | pint `Quantity`. `force = ct.quantity("1 N")` |
| `ct.units` | the pint `UnitRegistry`. `kN = ct.units("kN")` |
| `ct.open` | read or write a file attached to the page: `ct.open('data.csv', mode='r')` |
| `ct.page_files` | presigned URLs for the page's files |
| `ct.keep_file` | persist a file back to the page |
| `ct.keep_dataframe`, `ct.load_dataframe` | persist and reload a dataframe between runs |
| `ctconfig.plot_prefix` | the prefix used to name emitted plot images |

Units, and the mistake everyone makes:

- **MathJS variables with units arrive already wrapped as `ct.quantity` objects. Do not wrap
  them again.** Referencing `V_Ed` from the page scope gives you a pint quantity, not a float.
- Create new ones with `ct.quantity("100 kN")`. Arithmetic across units works:
  `force / area` gives a pressure.
- Convert with `.to('unit')`. Read the number with **`.magnitude`, which is a property, not a
  method**: `.magnitude` not `.magnitude()`.
- pint raises on incoherent operations, so adding a length to a time fails loudly. That is
  intended.
- **Never put an offset unit (`degC`, `degF`) in scope on a page with a Python cell.** One such
  value fails the entire cell with "Ambiguous operation with offset unit".

Plots:

- `ctconfig.plot_prefix` is **pre-set per statement** to `ct_plot_<statementId>_`, which you
  cannot predict when authoring MDX. So set your own (`ctconfig.plot_prefix = "beam"`) and
  reference the first image as `beam1`, otherwise the image mention cannot resolve.
- End with `plt.show()`. A bare `fig` emits nothing.

Only libraries pre-installed in the environment can be imported; imports are checked before
execution. The engineering set includes `numpy`, `pandas`, `scipy`, `sympy`, `matplotlib`,
`seaborn`, `pint`, `handcalcs`, `sectionproperties`, `concreteproperties`, `structuralcodes`,
`steelpy`, `anastruct`, `beambending`, `indeterminatebeam`, `pycba`, `pynitefea`, `openseespy`,
`opsvis`, `pycufsm`, `pycalculix`, `compas`, `ezdxf`, `shapely` via `cad-to-shapely`, `gempy`,
`groundhog`, `pygef`, `fluids`, `thermo`, `ht`, `fipy`, `nutils`, `duckdb`, `pyarrow`,
`openpyxl`, `scikit-learn`, `pymc`, `arviz`, `specklepy`, `blue-prints`.

## 10. Page component vocabulary

Calculation content is MDX. The components you will actually use:

| Component | Purpose |
|---|---|
| `<Assignment>` | one named formula |
| `<EquationBlock>` | several formulas in one block |
| `<Python>` | an out-of-line Python statement, needs a `name` or the node shows as "Untitled" |
| `<PythonCell>` | the same Python engine, with the code shown inline in the body |
| `<SolveBlock>` | solve equations or inequalities for declared unknowns |
| `[text](mention:variable:KEY)` | display a computed value, an image, or a traffic-light chip |
| `<TrafficLights>` | the pass/fail chip, driven by a named boolean |
| `<MatrixBlock>` | matrix input and output |
| `<SimpleInput>`, `<SelectInput>`, `<RadioInput>` | interactive inputs |
| `<RichTable>` | a table whose cells hold components, or with header columns or merged cells; plain GFM pipe tables otherwise |
| `<InputTable>` | an editable grid of primitive values |
| `<details>` / `<summary>` | a collapsible section |
| `<column_group>` / `<column>` | side-by-side columns |
| `<PageReference>` | a live reference to a published template (§ 11) |

Syntax and the traps for each are in § 5.

## 11. Linking pages

Summary and roll-up pages should **reference** upstream results, not recompute them. There
are three ways to reuse another calculation. Pick one before you write anything:

| Want | Use | What you get |
|---|---|---|
| Use a published calculation as-is, driven by this page's values | **`<PageReference>`** (live template reference) | The template's calculation executes at a pinned published version, with your inputs. Its results flow into this page as `codeTitle.output`. Its blocks are not copied and cannot be edited here |
| Edit the calculation, keep only part of it, or start something new from it | **Copy** the template's MDX | An independent copy you own. Fetch the published version's `content` (REFERENCE.md) and insert it with `insertMDXContent` |
| A frozen record of another page's current values, or a page that is not a published template | **`__ct_meta` snapshot** | Unitless point-in-time values. They do not recompute when the source changes |

The default for "use the X template", "run our standard X check" or "reuse our X calc" is a
live reference.

### Live template references: `<PageReference>`

A reference names a **template**, not a page. It carries no page id, revision id or workspace
id. The server resolves those from the template when you insert. This path is checked against
the server code but has not yet had a live end-to-end run through the skill, so verify every
insert as step 4 describes.

**1. Find the template.** The API has no template search. Page through `workspaceTemplates`
(the workspace's own templates plus every built-in, with deleted ones excluded) and match on
`name`, `description` and `tags` yourself. If you already know the source page, use
`pageTemplates(workspaceId, pageId)` instead. Both queries are in REFERENCE.md. A template
whose `latestVersionId` (or `latestVersion`) is null has never been published, so **it cannot
be referenced through the API**. The in-app editor can fall back to the page's current state.
The server cannot, and refuses it. Copy its content instead, or ask the user to publish it
from the templates panel. Use a template id the user gave you or a query returned. Never
invent one or recall one from memory.

If `calctree_api.py` is available, run `python3 calctree_api.py templates <workspaceId> beam`
or `page-templates <workspaceId> <pageId>`.

**2. Learn its input names.** Each `<Input name>` is the input's name **on the referenced
page**. Read the formulas of the published version with the `calculation` query, using the
version's own `calculationId` and `revisionId` from `workspaceTemplateVersion`. If that is
refused (a built-in's source page lives in another workspace), read the version's `content`
MDX instead.

**3. Write the tag.** Put the opening tag on its own line with a blank line before and after.
Give each `<Input>` its own line, with no blank lines inside:

```
<PageReference name="Beam check" codeTitle="Beam_Check" templateId="<id from the query>">
<Input name="L" value="span" />
<Input name="w" value="udl * 1.5" />
</PageReference>

<Assignment name="Utilisation" formula='util = Beam_Check.M_star / Beam_Check.M_capacity' />
```

- `templateId`: required. Without it the tag is dropped entirely.
- `codeTitle`: the identifier its outputs are read through (`Beam_Check.M_star`). The usual
  naming rules apply. If it is missing, `name` is used. It must not clash with a name already
  in scope, and two references to the same template need different `codeTitle`s.
- `templateVersion`: optional. Leave it out to pin the latest published version. Write it
  only when the user names one, as `3` or `v3`. Anything else is refused. It is not read as
  "latest".
- `hidePageTitle="true"`: optional.
- `<Input value>` is a MathJS expression evaluated in **this** page's scope: a variable, an
  expression, or a literal with units (`"5 m"`). Omit an input to run it on the template's
  own published value. A blank `value` is dropped. To avoid escaping questions, keep
  comparison operators out of `value`: compute the expression in an `Assignment` first and
  map that variable.

**4. Verify.** `warnings` must be empty. A refused reference still places the block, but it
creates no statement, renders nothing and returns a reason in `warnings`. Examples: a template
not visible to this workspace, one with no source page, one never published, or a version
that does not exist. Then read the page with the `calculation` query. The reference's
statement has engine `calcSource`. Check that the `codeTitle.*` values downstream are not
null. Never edit a `calcSource` statement's JSON formula with `createOrUpdateCalculation`.
To change a reference's inputs, replace the reference block by id (§ 16): read the page
with `blocks`, then `replace-block` that block with the new `PageReference` MDX. Do not
add a second tag alongside the first: that leaves both live.

### Structuring a library of calculations

Calculation pages fall into three layers, and knowing which one you are writing decides what
belongs on the page:

| Layer | Shape | Example | Has a pass/fail? |
|---|---|---|---|
| **Property** | pure function of specified values | material design properties from a characteristic strength | No |
| **Check** | demand + geometry + properties -> capacity and utilisation | a shear or crack-width check | Yes, one named boolean |
| **Design task** | runs many checks over one geometry, reports the governing one | designing a member | Yes, the governing check |

Two consequences worth planning for:

- **A property page is a leaf.** Every input is a specified value, so nothing upstream feeds it
  and it needs no traffic light — the only chip that belongs on one is an *applicability* guard
  ("is this input within the scope of the clause"), not a design check.
- **Check pages should consume property pages, not re-derive them.** The common failure is for
  every check in a library to ask the user for the same characteristic strengths and partial
  factors and recompute the same design values internally. It works, and it means a change to a
  material rule has to be made in as many places as you have checks.

### Snapshots: the `__ct_meta` object

A snapshot copies the source page's computed values into a `multiline_mathjs` statement whose
object carries a metadata key alongside the values. That metadata key is what makes it a
source-linked page reference rather than a plain block. Use it when the source is an ordinary
page rather than a published template, when you want a deliberately frozen record, or for
quick wiring inside a library you are building. Remember that it does not update.

### Creating snapshots

There are two ways to create a snapshot:

**Via `reference_page_via_api`** (the programmatic path): reads the source page's live values
and writes a `multiline_mathjs` statement on the target page. Best for scripts that wire
pages after creation.

**Via MDX EquationBlock** (embedded in the page content during `insertMDXContent`): place the
import formula directly in an EquationBlock. The formula is the same either way, an object
literal with a `__ct_meta` key. Keep it on one line:

```
<EquationBlock name="Cross-Page Imports">
```
ref_params = { HP_motor: 25, n_chains: 5, __ct_meta: { sourcePageId: "abc123", sourcePageTitle: "Project Parameters", importedAt: "2026-08-19T00:00:00Z" } }
```
</EquationBlock>
```

Access imported values with dot notation: `HP = ref_params.HP_motor`.

### Imported values and units

Cross-page imported values arrive as **unitless numbers** (or strings/booleans). If the
source page computes `V_chain = 275 ft/minute`, the import object stores `V_chain: 275`
without the unit. To restore units on the consuming page, multiply by a unit literal:

```
V_chain = ref_params.V_target * 1 ft/minute
```

## 12. Datasets (CSV lookup tables)

Upload a CSV dataset to a page via the presigned upload flow. This is a two-step process:

1. Call `createPresignedUploadPost` to get a presigned S3 URL and form fields.
2. POST the CSV file as `multipart/form-data` to that URL.

See `REFERENCE.md` for the exact GraphQL mutation and upload sequence.

If `calctree_api.py` is available: `python3 calctree_api.py upload-csv <workspaceId> <pageId> chain_catalog.csv`

Then **wait at least 60 seconds** before inserting MDX that uses `VLOOKUP` against the
dataset. The server must process the file first.

The dataset name comes from the CSV filename (sans `.csv`). Column indices in VLOOKUP are
1-based (column 1 is the lookup column).

Rules:
- **No leading underscore** in the CSV filename — `_chain_catalog.csv` silently produces 0
  variables; `chain_catalog.csv` works.
- **Race condition**: if uploading a CSV via API alongside `insertMDXContent`, the 60s wait
  between the CSV upload and the MDX insertion is load-bearing. Concurrent mutations disrupt
  the async dataset processing and leave the dataset with 0 variables.
- **`simpleCalculate` does NOT include dataset variables** in its scope — it always reports
  "Undefined symbol" for dataset references even when the dataset works in the UI. Visual
  verification or the full `calculate` endpoint is needed.
- **The API preview is capped at 20 rows**, but the full dataset is available to VLOOKUP
  on the page. Datasets can have more than 20 rows.
- **Type matching**: VLOOKUP does exact matching without type coercion. A dataset with string
  values `"25"` will not match a numeric lookup value `25`. Use `toString()` in the lookup
  or ensure the input is a string (e.g., via a `SelectInput` that outputs strings).

## 13. Batch page-creation pipeline

The full sequence for programmatically creating a set of interconnected calculation pages:

1. **Find** the pages an earlier run made (the manifest). A page that exists is changed by
   editing its blocks by id (§ 16), never deleted and re-created.
2. **Create** each page that does not exist yet with `create_page_in_tree`. Optionally set units with `updatePage`.
3. **Upload CSV datasets** to each page that needs them.
4. **Wait 60 seconds** for dataset processing.
5. **Insert MDX** with `insertMDXContent` into the pages created in step 2 only. Titles are
   set automatically from the MDX `name` attribute. Inserting into a page that already has
   its content would duplicate it; change those pages with block edits (§ 16).
6. **Verify** that `statementsCreated` in the response matches expectations, and read back
   via the calculation query to confirm values are non-null.

Short delays (300–500 ms) between API calls prevent rate limiting. The manifest (a JSON file
mapping slugs to page IDs and URLs) should be updated after each run. A re-run that changes
pages it already made should edit their blocks by id (section 16) rather than delete and
re-create them, so their ids, links and comments survive.

## 14. Gotchas worth knowing before you start

- Deleting a page is a **soft** delete. Trashed pages still come back from the pages query
  and accumulate, which slows workspace sync.
- **To change an existing page, edit its blocks by id** (section 16): read it with
  `pageBlocks`, then `editPageBlocks` replaces, deletes, moves or inserts single blocks and
  marks the statements of removed blocks deleted. Do not delete and re-create the page: that
  loses its id, its links and its comments. Do not use `insertMDXContent` to change content
  either: it only inserts, so the old blocks and their statements stay, every variable ends
  up defined twice, and the page nulls out.
- Do not rely on visibility flags to hide a block. Identical MDX has imported hidden on some
  pages and visible on others.
- A traffic light must sit one hop from the block that computes its input. A chip whose
  formula reads a variable derived in a later block resolves to null.
- `insertMDXContent` creates the calculation statements and sets their titles from the
  MDX `name` attribute. A separate `createOrUpdateCalculation` is not needed to make a
  page compute.
- Client-minted UUIDs are accepted for page and statement ids, so pages you create
  this way have UUID ids while platform-created pages have 21-character nanoids.
  Nothing depends on the shape, but it is how you tell them apart in a workspace.

## 15. API shapes that bite

Every entry below cost a wrong answer in a live session. They are the parts of the schema
where the obvious call returns something that looks right and is not.

### Wrapper objects, not lists

`workspaceMembers2` returns an **object** with `count` and `members`, not an array. Calling
`len()` on it counts the object's keys, so a five-member workspace reports as 1 or 2 and the
answer looks plausible. Always read `count`, and request `members` explicitly:

```graphql
query($w: ID!){
  workspaceMembers2(workspaceId: $w){
    count
    members { __typename }
  }
}
```

Assume any `*s2` or plural field may be a wrapper. Introspect before indexing into it.

### `tree` versus `rootNode`

The two tree queries disagree on their field name for the same JSON scalar:

| Query | Field |
|---|---|
| `pageTree(workspaceId)` | `tree` |
| `pageSubtree(workspaceId, pageId)` | `rootNode`, plus `rootParentId` |

Querying the wrong one fails with `Cannot query field "rootNode" on type "PageTree"`. Both
carry tombstoned nodes — see § 2 for the filter.

### Soft delete is reversible

```graphql
mutation($w: ID!, $i: ID!){ deletePage(workspaceId: $w, id: $i){ __typename } }
mutation($w: ID!, $i: ID!){ restorePage(workspaceId: $w, id: $i){ __typename } }
```

Both take `id`, not `pageId`, and `deletePage` returns `PageCorrelation`, so it needs a
selection set. `restoreFolderNode` exists for folders.

**Deleting a folder deletes its whole subtree.** If you resolve "the pages under X" by walking
descendants recursively, you will take more than you meant to — a folder named like scratch
work can contain real content several levels down. Enumerate direct children, show the list,
and confirm before deleting anything you did not create.

### Writing calculation statements

`createOrUpdateCalculation` takes **`withStatements`**, not `statements`:

```graphql
mutation($w: ID!, $c: ID!, $s: [CreateStatementInput!]!){
  createOrUpdateCalculation(workspaceId: $w, calculationId: $c, withStatements: $s){
    calculationId
  }
}
```

`CreateStatementInput` is `{statementId, title, engine, formula, deleted?}` — **`statementId`
is required**, so mint one yourself for a new statement. Set `deleted: true` to retire one.

The important limitation: **this writes only the calculation graph, with no body node.** A
statement created this way computes and is readable, but does not appear on the page. Anything
the user must see goes through `insertMDXContent` instead, which creates both. Use
`createOrUpdateCalculation` to *edit* statements that already have body nodes.

### The `connection` engine

A connection node is a statement with `engine: "connection"` whose formula is JSON:

```json
{
  "modelId": "csi-active",
  "softwareType": "etabs",
  "variables": [
    {"id": "<nanoid>", "name": "story_drifts",
     "config": {"tableKey": "Story Drifts", "displayName": "Story Drifts"}}
  ],
  "inputs": [],
  "script": "",
  "scope": []
}
```

`inputs`, `script` and `scope` are **required** — omitting them fails with
`ConnectionFormulaError: Failed to parse connection formula`, and the message does not say
which key is missing. `scope` caches the last sync as `[[name, {name, value, type}]]` where
`value` is a JSON **string**; send `[]` and let the app repopulate it.

For CSI products (ETABS, SAP2000, SAFE, CSiBridge) the variable config key is `tableKey`, and
the value arrives as an array of row dicts with **every field stringified**. For Excel it is
`{sheet, cell}`.

Observed: the node's `script` field does not reliably export its assignments to page scope,
despite the inline comment saying it does. The **variable** does. Put the table in a variable
and do the work in a separate `python` statement that reads it.

### Python statement sandbox

`globals()` is blocked — `Disallowed use of function: globals`. To read a variable that may not
exist yet, guard with `NameError`:

```python
try:
    rows = story_drifts or []
except NameError:
    rows = []
```

### Template source

`TemplateSource` is an enum: `workspace`, `builtin`, `shared`. `createWorkspaceTemplate` takes
`{id, name, description?, tags?, content, source, sourceId?, versionId?, revisionId?,
docContentVersion?}`. Built-in templates are visible to every user, so treat writes with
`source: builtin` as a production change, not a workspace change.

### Traffic lights and duplicate definitions

`<TrafficLights name="x" />` creates a statement named `x` with an **empty formula**. If `x` is
also defined in an EquationBlock, the variable ends up defined twice and the chip renders the
literal word `undefined`.

Define the boolean **only** in the traffic light's own statement, one hop after the block that
computes its input:

```
drift_check   (multiline_mathjs)  util = M_max / M_cap
within_limits (mathjs)            within_limits = smallerEq(util, 1)
```

## 16. Editing a page by block id

To change a page that already exists, **edit its blocks by id. Do not delete the page and
build it again**: that loses the page id, every link and reference to it, and its comments.
Two calls do it: `pageBlocks` reads the page as blocks, and `editPageBlocks` edits blocks by
id, all or nothing. The GraphQL documents are in `REFERENCE.md` under "Block edits".

### Read the page as blocks

```bash
python3 scripts/calctree_api.py blocks <workspaceId> <pageId>          # readable listing
python3 scripts/calctree_api.py blocks <workspaceId> <pageId> --json   # for a program
```

Each top-level block comes back with its `id`, `type` (`p`, `h1`, `toggle`, `multi_mathjs`, ...),
its MDX, and a `fingerprint`. The read's `warnings` say what it could not do.

- **`mdx: null` means the block is unreadable** (an image, a type with no MDX form, a
  statement the server could not find). The listing marks it `UNREADABLE`. **Never write
  it back and never replace it with MDX**: you cannot see what you would discard. Move it
  or delete it by id, which keeps or drops it whole. `replace-block` refuses such a block.
- **`id: null`**: the block has no id and cannot be edited by id. A warning names it.
- **The fingerprint is opaque.** Send back exactly what the read returned. Never compute
  one. It changes with any change to the block, a new comment included.
- Calculation blocks come back with their formulas here, unlike `pageMDX`. Still verify
  computed values with the `calculation` query (section 6), not by reading MDX.

### Edit one block

The shorthands each read the page first and send the fingerprints they read:

```bash
python3 scripts/calctree_api.py replace-text  <ws> <page> <blockId> "8 m" "9 m"
python3 scripts/calctree_api.py replace-block <ws> <page> <blockId> new.mdx
python3 scripts/calctree_api.py delete-block  <ws> <page> <blockId>
python3 scripts/calctree_api.py move-block    <ws> <page> <blockId> after <anchorBlockId>
python3 scripts/calctree_api.py insert-block  <ws> <page> after <anchorBlockId> new.mdx
python3 scripts/calctree_api.py insert-block  <ws> <page> end new.mdx
python3 scripts/calctree_api.py edit          <ws> <page> ops.json   # several ops, one request
```

`ops.json` is a list of operations in the mutation's own shape, applied in order:

```json
[{"replaceText": {"blockId": "b1", "original": "8 m", "replacement": "9 m"}},
 {"insertContent": {"position": "after", "anchorBlockId": "b1", "content": "New paragraph."}}]
```

From Python: `read = page_blocks(ws, page)`, then `edit_page_blocks(ws, page, ops, read)`.
Pass the read your edit was based on: missing fingerprints are filled from it, and only
with it can a CONFLICT be retried. A fingerprint you set yourself is sent unchanged.

**Pick the smallest operation.** `replaceText` changes text inside a block and keeps its
id, its other text and its comments: use it for a changed number, word or sentence.
`replaceBlock` gives the new blocks new ids and drops the old block's comments: use it only
when the block's structure changes. `moveBlock` keeps id and content. `deleteBlock` removes
the block and everything in it.

Check the result as you would an insert: `statementsCreated` against the calculation
blocks you sent, `warnings` (comments removed with a block appear there), and
`statementsDeleted` for the statements of removed blocks. Settle two seconds, then read the
`calculation` query to verify values. The CLI exits 1 when calculation blocks or page
references created no statement, but that edit **was applied**: its `blockIds` are printed.
Do not resend it; fix the blocks by id. The count reads the raw MDX, so a tag shown only
as a code example also counts and can give this warning for nothing; the server's
`warnings` name any reference it really skipped.

A shorthand's fingerprint guards only the moment between its own read and its write. If you
wrote the new MDX from an earlier read, pass that read's fingerprint: use `edit` with
`"fingerprint"` set, or `edit_page_blocks(..., read)` with that earlier read.

Every target and anchor must have a fingerprint, from the read or set by you. **The skill
refuses to send an op that has none** (`ValueError`, exit 2, nothing written): with no
fingerprint nothing stops the edit from overwriting a change or a comment it has not
seen. It also refuses a `replaceBlock` whose target read as unreadable, on every path.

### When an edit fails

A refusal carries `extensions.code`. The helper raises `BlockEditError` with `code`,
`outcome` (`refused`, or `unknown`), `operation_index`, `statements_created`, `block_ids`,
the page read again (`blocks`) where it made one, and the minted ids it found
(`present_ids`, `absent_ids`, `unchecked_ids`).

| Code | What it means | What the skill does | Your next step |
|---|---|---|---|
| `NOT_FOUND` | The page is not in this workspace, or does not exist. | Page unchanged. Raises, no retry. | Check the workspace and page ids. Do not create a new page in its place. |
| `BLOCK_NOT_FOUND` | A `blockId` or `anchorBlockId` is not on the page. | Page unchanged. Raises, no retry. | Read the blocks again: the block was deleted or replaced (a replace gives new ids). Find its successor by content, then edit that id. |
| `BLOCK_AMBIGUOUS` | Two blocks share that id. | Page unchanged. Raises, no retry. | Do not edit that block by id. Tell the user; the read's `warnings` name the duplicate. |
| `CONFLICT` | A fingerprint no longer matches (someone edited or commented on the block), or the page changed during the edit. | Always reads the page again. Retries **once** with the fresh fingerprints, and only when every op is `replaceText`, `moveBlock` or `insertContent`, the refusal's `statementsCreated` is 0, and every target's and anchor's MDX is non-null and unchanged. `replaceBlock` and `deleteBlock` are **never** retried: the change may be a new comment, which a replace or delete would remove. Never a second retry. | Compare the fresh blocks on the error with what you meant to change. MDX unchanged but fingerprint changed means a comment or a property changed: ask the user before replacing or deleting that block. MDX changed: rebuild your edit from the fresh MDX. If the re-read failed, the page is unchanged: read it yourself before any edit. |
| `INVALID_OPERATION` | Operation `operationIndex` cannot be done as asked (bad position, `original` not found exactly once, `original` touching an equation or mention, an op with no or several kinds). | Page unchanged. Raises with `operation_index`, no retry. | Fix that operation. For `replaceText`, quote a longer `original` that occurs once, or use `replaceBlock`. |
| `WRITE_FAILED` | The edit was sent but not confirmed: it may or may not have applied. | **Never retried.** Reads the page once and reports which minted `blockIds` are on it (`present_ids`, `absent_ids`, `unchecked_ids`). The edit is all or nothing, so one id present means it applied, and the ids not listed sit inside a container (not checked). Ids are reported absent only when none is on the page and every op puts its first new block at the top level. If the read fails, the outcome is unknown and every id is "not checked". | Look at the fresh blocks before doing anything. Minted ids present: the edit applied. Absent, and the targets unchanged: it did not, and you may send it again yourself. Not checked: read the page yourself first. |
| Transport failure (timeout, dropped connection, HTTP 5xx, a body that is not JSON) | No answer came back, so whether the edit applied is unknown. `code` is `TRANSPORT` only when no readable GraphQL errors came back (an `errors` field that is not a list counts as unreadable): a 5xx that carries them keeps their code (a `WRITE_FAILED` on a 500 is a `WRITE_FAILED`). | Same as `WRITE_FAILED`: one re-read, no second write. No minted ids are known. | Check the targets in the fresh blocks (does the text already read the new way, is the inserted block there?) before you send anything again. If the re-read failed too, read the page yourself first. |

"Page unchanged" is about the page, not the calculations: a refusal can still carry
`statementsCreated` > 0, statements made before the edit was refused. Check it before you
resend an op that holds calculation blocks.

Any other error from `editPageBlocks` (for example a bare `"Unexpected error."`, which is
also what a bad key looks like, an answer with neither data nor errors, or a result
without its `blockIds` and statement counts) is treated as
an unknown outcome too: one re-read, no second write. A schema validation error (`GRAPHQL_VALIDATION_FAILED`) is refused before it
runs, so the page is unchanged.

### Known limits

- **Indent is not in the read.** A block held in a toggle, and a nested list item, are
  listed as blocks of their own with no marker of what holds them, and their indent is not
  part of their MDX. Replacing one with `replaceBlock` can lose that indent and take it out
  of its toggle or list. Prefer `replaceText` for these blocks: it keeps the block and its
  indent.
- **Replacing a toggle with toggle MDX drops its children**: the blocks it held are not
  kept, and an empty root paragraph appears after the toggle. To change a toggle's title,
  use `replaceText` on the toggle block.
- **`pageBlocks` lists top-level blocks only**: blocks inside columns are not listed, so they
  have no fingerprint, and the skill will not edit them by id (it refuses an op with no
  fingerprint). Move or replace the column block as a whole, or ask the user.
- **A transport failure carries no minted ids.** The server mints block ids and the edit
  input has no field for one you choose, so after a timeout the skill cannot list which new
  blocks are on the page. Check the targets in the fresh read instead.
- **A new page's first empty paragraph has no id.** `createPageSync` leaves it without one, so
  it cannot be edited or deleted by id; insert before or after other blocks instead.
- **A CONFLICT does not say which op conflicted** (no `operationIndex`): compare every target
  in the fresh read.
- **Several clients at once**: a fingerprint protects up to the moment the edit reads the
  page. An edit another client makes after that is merged, not refused.

## 17. Review notes: anchoring a comment to a block

A `Discussion` is the comment thread you see in the editor; a `Comment` is one message in it.
Both exist in the GraphQL schema and are creatable through it, confirmed working against the
live API (2026-12-17). This is how the in-app AI review attaches its findings to a specific
block, and the same path works for a human- or script-authored note.

### Creating one

```graphql
mutation($w: ID!, $i: CreateDiscussionInput!) { createDiscussion(workspaceId: $w, input: $i) { id } }
mutation($w: ID!, $i: CreateCommentInput!)    { createComment(workspaceId: $w, input: $i) { id } }
```

Both take `workspaceId` as its own top-level argument **and again inside the input** — easy
to miss, since most other mutations here take one or the other, not both. Mint the discussion
and comment ids yourself (nanoid), same as a statement id.

`CreateDiscussionInput` wants `{id, workspaceId, documentId, documentContent}` — `documentId`
is the **page id**, and `documentContent` is a short free-text label for the thread, not the
note itself. Leave `isAiGenerated` and `reviewBrief` out: setting `reviewBrief` on a
discussion you did not get from a real AI review is refused with `REVIEW_BRIEF_REFUSED`
("Only a CalcTree AI review takes a brief").

The note itself is the first comment, created in a separate call. Passing a `comments` array
inside `CreateDiscussionInput` is accepted but silently creates nothing — always follow with
a real `createComment`.

### Anchoring the comment to a block

To pin the comment to a specific **calculation block** rather than the page as a whole, put
a `ctAnchor` property on the **first node** of the comment's `contentRich`. (On a prose
paragraph the anchor is applied but nothing is shown; see the limits below.) `contentRich` is
a bare array of nodes, the same shape the AI review writes:

```json
[
  { "type": "p", "ctAnchor": { "blockId": "<block id>" }, "children": [{ "text": "your note" }] }
]
```

Do **not** wrap it as `{ "type": "doc", "content": [...] }`. The API accepts that, stores it,
and reads it back with your `ctAnchor` intact, but the editor only looks for the anchor on the
first element of an array, so the anchor is never applied and the comment never shows on the
page. Confirmed on a live page: comments sent in the wrapped shape, each with a valid
`pageBlocks` id, were never applied however often the page was opened, while the same comment
as a bare array was applied the first time an editor opened it.

`<block id>` is the id `pageBlocks` lists (§16) — **not** the calculation's `statementId`.
They look similar and both pass as a plain string, so a wrong one fails silently: the write
succeeds, the comment reads back with the `ctAnchor` you sent, and it still anchors to
nothing, because no block on the page has that id. Confirmed two ways: a real AI review's
finding anchored to a `pageBlocks` id (`UFe39euMUd`), and a statementId used in its place
round-tripped through `createComment` with no error at all. Always read `pageBlocks` first
and use the `id` it returns for the block you mean.

Three real limits, not implementation details to work around:

- **Nothing shows until someone with edit access opens the page.** The API only stores the
  comment; the editor of the next person who can edit the page reads `ctAnchor` and applies
  it, exactly as it does for an AI review's findings. A Viewer opening the page does not
  trigger it, and there is no server-side step you can call. A script that creates an
  anchored comment and immediately reads the page back will not see it anywhere yet. Once
  applied, the block's `pageBlocks` fingerprint changes, which is how a script can tell it
  happened. It is applied once per discussion: if an editor later removes it, it does not
  come back.
- **It only shows on a calculation block.** A `blockId` anchor marks the block as a whole. On
  a calculation block that shows as a comment count beside the block (confirmed on a live
  page; it appeared once the block was clicked). On a prose paragraph the anchor is applied
  but nothing is drawn, no highlight and no count, because comments on text are drawn on the
  text itself, which needs a Yjs relative-position anchor this path does not produce. The AI
  review only anchors by `blockId` to blocks with no text, for the same reason.
- **The anchor is dropped if the block is gone, or the discussion is resolved.** Resolve a
  discussion only once its note is no longer useful to surface.

### Reading discussions back

```graphql
query($w: ID!, $doc: ID!) { discussions(workspaceId: $w, documentId: $doc) { id documentContent isResolved comments { id contentRich } } }
```

`documentId` is the page id. `page(workspaceId, id) { discussions }` does **not** work —
it returns null; discussions are only reachable through the top-level `discussions` query.
The nested `comments` field on that same query is unreliable (it can come back `[]` even
though the comment exists, well after the write) — list a discussion's comments, or read one
by id, through the top-level queries instead:

```graphql
query($w: ID!, $d: ID!) { comments(workspaceId: $w, discussionId: $d) { id createdAt contentRich } }
query($w: ID!, $d: ID!, $id: ID!) { comment(workspaceId: $w, discussionId: $d, id: $id) { id contentRich } }
```

### Deleting

`createDiscussion`, `createComment`, `deleteDiscussion` and `deleteComment` all return a bare
`...Correlation` type (just `id`, same pattern as `deletePage` in §15) — select a subfield or
the mutation fails GraphQL validation with no indication it's about your selection set.
`deleteDiscussion` takes `workspaceId`, `documentId` **and** `id` — all three, not just `id`.

A discussion whose `documentContent` starts with `review:calctree-ai:` is a real AI-review
row and cannot be deleted at all — `deleteDiscussion` refuses with
`REVIEW_DISCUSSION_IMMUTABLE`. Close it instead with
`updateDiscussion(workspaceId, documentId, id, input: {isResolved: true})`. Do not create a
discussion with that prefix yourself outside of an actual review.

### Triggering an AI review

Confirmed end to end against the live API (2026-12-17). Not in GraphQL — it is a REST call
on the **same host as the GraphQL endpoint**, not a separate domain (there is no
`api.calctree.com` any more; do not use it, it does not resolve):

```
POST https://graph.calctree.com/api/ai-review
Authorization: Bearer <token>
Content-Type: application/json

{"workspaceId": "...", "pageId": "...", "discussionId": "<round discussion id>"}
```

First create a **round** discussion — this is a trigger token, not where the findings end
up:

```graphql
mutation($w: ID!, $i: CreateDiscussionInput!) { createDiscussion(workspaceId: $w, input: $i) { id } }
```
```json
{"id": "<minted id>", "workspaceId": "...", "documentId": "<pageId>",
 "documentContent": "review:calctree-ai:pending:<roundId>", "comments": []}
```

`roundId` is any string you mint (a timestamp works). The response streams as
server-sent events and ends with a `data-aiReviewVerdict` part:

```
data: {"type":"start","messageId":"..."}
data: {"type":"data-aiReviewVerdict","data":{"verdict":"approved","summary":"...","findings":1}}
data: [DONE]
```

`verdict` is `"approved"` or presumably a fail/needs-work equivalent for a page with real
issues (only the clean-page case has been seen). Billing follows whichever account's bearer
token makes this call, same as any other write — it is not necessarily the human reviewer a
viewer of the result would assume made it.

**Where the findings actually land.** The round discussion you created stays empty —
`isAiGenerated: false`, no comments ever appear on it. The server creates its **own** new
discussion per finding, with `isAiGenerated: true`, and `documentContent` set to the anchored
block's own content (not a label). Each finding's comment carries, alongside the `ctAnchor`
from the previous section, three fields not documented anywhere else in this schema:

| Field | Seen value | Meaning |
|---|---|---|
| `ctAiReview` | the round discussion's id | ties the finding back to the request that produced it |
| `ctAiSource` | `"judgement"` | basis for the finding — a code/clause citation presumably uses a different value, unconfirmed |
| `ctAiSeverity` | `"should_fix"` | presumably one of a small enum alongside a blocking and an informational level, unconfirmed |

Read findings with `comments(workspaceId, discussionId)` on the **new** discussion id (found
via `discussions(workspaceId, documentId)`, filtering for `isAiGenerated: true` ones created
after your round began), not on the round discussion you created.

Unconfirmed: whether a page with a real correctness problem comes back with a different
`verdict`, what `ctAiSource` values exist besides `"judgement"`, and whether the UI freezing
the page during a review (skipped entirely by this API-only path) has any effect other than
preventing concurrent edits.
