# Changelog

Each `## <version>` section becomes the notes for release `v<version>`. The version is
the one in `.claude-plugin/plugin.json`, and `skills/calctree/VERSION` must match it.

Get the latest zip from
[releases/latest/download/calctree.zip](https://github.com/calctree/calctree-skills/releases/latest/download/calctree.zip).
In Claude Code, run `/plugin marketplace update calctree`.

## 1.4.1

Fixes the anchored-comment example shipped in 1.4.0, which never showed on the page.

- **`contentRich` is a bare array of nodes.** 1.4.0 showed it wrapped as
  `{ "type": "doc", "content": [...] }`. The API accepts and stores that shape, but the editor
  only reads `ctAnchor` from the first element of an array, so a comment sent that way is never
  shown. Send `[{ "type": "p", "ctAnchor": {...}, "children": [...] }]`,
  the same shape the AI review writes.
- **A block anchor shows as a comment count beside the block, not a highlight.** 1.4.0 said the
  highlight covers the whole block; the text is not highlighted at all. The count can stay
  hidden after the anchor is first applied, until the page is reloaded or the block clicked.
- **The anchor is applied by the next person with edit access who opens the page**, for your
  comments exactly as for the AI review's. A Viewer opening it does not apply it.
- **List a discussion's comments with the top-level `comments` query.** The nested `comments`
  field on `discussions` can return `[]` long after the write, not just immediately after it.

## 1.4.0

Attach a review-note comment to a specific block, and trigger CalcTree's AI review itself,
both via the API — confirmed end to end against the live service.

- **`ctAnchor` pins a comment to a block.** Put `{blockId: "<id>"}` on the first node of a
  `createComment`'s `contentRich` to anchor it. The id must come from `pageBlocks` — a
  calculation `statementId` looks similar and passes silently, but anchors to nothing. The
  highlight only renders once an editor next opens the page, covers the whole block, and is
  dropped if the block is gone or the discussion is resolved.
- **`createDiscussion`/`createComment` gotchas**: `workspaceId` is required both as its own
  argument and again inside the input; `page(){discussions}` returns null, use the
  top-level `discussions(workspaceId, documentId)` query; a discussion's `documentContent`
  starting with `review:calctree-ai:` marks a real AI-review row that `deleteDiscussion`
  refuses to remove (`REVIEW_DISCUSSION_IMMUTABLE`) — close it with
  `updateDiscussion(isResolved: true)` instead.
- **Triggering a review**: `POST https://graph.calctree.com/api/ai-review` (same host as
  GraphQL, not `api.calctree.com` — that domain no longer resolves) with
  `{workspaceId, pageId, discussionId}`, the `discussionId` a round token created with
  `documentContent: "review:calctree-ai:pending:<roundId>"`. Streams back SSE ending in a
  `data-aiReviewVerdict` part. Findings land on a **separate**, server-created discussion,
  not the round token — each finding comment carries `ctAiReview`, `ctAiSource` and
  `ctAiSeverity` alongside its `ctAnchor`, none previously documented.

## 1.3.0

Edit a page by block id instead of rebuilding it. Needs the pages API's `pageBlocks` and
`editPageBlocks` on the endpoint you use.

- **Read a page as blocks.** `blocks <ws> <page>` lists every top-level block with its id,
  type, fingerprint and MDX, plus the read's warnings. A block whose MDX the server cannot
  write is marked unreadable, and the skill never writes it back.
- **Edit one block by id.** `replace-text`, `replace-block`, `delete-block`, `move-block`
  and `insert-block` each read the page and send back the fingerprint they read; `edit`
  takes several operations as JSON. From Python: `page_blocks()` and `edit_page_blocks()`.
  The docs no longer tell you to delete and re-create a page to change it.
- **Safe failures.** A refusal raises `BlockEditError` with its code. A CONFLICT always
  re-reads the page, and retries once only for `replaceText`, `moveBlock` and
  `insertContent` whose blocks are unchanged; `replaceBlock` and `deleteBlock` are never
  retried, because the change may be a new comment. `WRITE_FAILED` and timeouts are never
  resent: the skill reads the page once and reports which new blocks are on it. An op
  with no fingerprint, and a replace of an unreadable block, are refused before anything
  is sent. A malformed answer (a result without its counts, a read without fingerprints)
  counts as an unknown outcome, never as success. The CLI exits 1 when an edit's
  calculation blocks or page references create no statement. SKILL.md has a table of
  every code and what to do next.
- **Other stacks.** `CALCTREE_APP_URL` sets the base of page links, next to
  `CALCTREE_GRAPH_URL`, and the CLI prints the GraphQL URL it uses.
- GraphQL errors now keep their `extensions`, also when they arrive with an HTTP error
  status.

## 1.2.0

Three additions to the authoring guidance, each from a mistake made in a live session.

- **API shapes that bite.** A new section on eight schema details that each cost a wrong
  answer and that introspection does not warn you about: `workspaceMembers2` returns
  `{count, members}` rather than a list, `pageTree` exposes `tree` while `pageSubtree`
  exposes `rootNode`, `deletePage` and `restorePage` take `id` not `pageId`,
  `createOrUpdateCalculation` writes no body node so statements made that way are
  invisible, the connection engine formula needs `inputs`, `script` and `scope`, the
  Python sandbox blocks `globals()`, `TemplateSource` includes `builtin` which writes to
  every user's library, and TrafficLights creates an empty-formula statement that
  collides with the same name defined in a block.
- **Never hard-wrap prose in MDX.** A single newline inside a paragraph survives import as
  a literal break, so source wrapped at 80 or 100 characters reaches the page broken
  mid-sentence. Section 5 now carries the rule, its scope, and an unwrap helper for MDX
  generated from files that may already be wrapped.
- **Reading the page tree.** `pageSubtree`'s `rootNode` returns soft-deleted pages just as
  `pages()` does, with no `deletedAt` on nodes and no `title` on children, so neither
  liveness nor names can be read from the tree JSON. Adds the batched `page` plus
  `deletedAt` filter recipe.

## 1.1.0

Brings the skill's authoring rules in line with the CalcTree in-app AI, and adds live
template references.

- **Modern MDX syntax.** Mentions use the `mention:` link form instead of `<Mention>`,
  and EquationBlocks use a fenced body instead of `formula=`. `PythonCell` and
  `SolveBlock` are now documented, and `<Python>` is documented as the MDX path to a
  classic Python statement.
- **More authoring rules from the in-app AI:** engineering integrity, unit system by
  jurisdiction, no apostrophes or currency units in formulas, `<details>`/`<summary>`,
  column groups, RichTable and InputTable rules, and a table of deprecated tags.
- **Mention formatting.** `format` survives import. Use `decimal` only with
  `format="number"` and a `variableType`.
- **Live template references.** A new section covers when to reference a template, copy
  it, or snapshot it, plus how to find templates (the API has no search) and how to
  write and verify a `<PageReference>`. Only published templates can be referenced.
- **`calctree_api.py`:** `insertMDXContent` now returns `warnings`, and `build` fails on
  them. New `templates`, `page-templates` and `version` commands.
- **Update check.** The skill now carries a `VERSION` file. When it is already calling
  the CalcTree API, it checks once per conversation for a newer version and mentions it
  in one line.
- **Numbered releases.** Each version is published as release `v<version>`, replacing the
  single `latest` release that was recreated on every push.

## 1.0.0

First release: discover, execute and build CalcTree calculation pages through the
GraphQL API, with a standard-library Python CLI.
