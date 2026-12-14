#!/usr/bin/env python3
"""
CalcTree driving primitives: pages, MDX content, calculations, page-context reads
and cross-page references, over the public GraphQL endpoint with an API key.

Standard library only — no pip install, no virtualenv, no Node. Runs anywhere
python3 exists, which includes agent sandboxes that cannot install packages.

Usable two ways:

  import:  from calctree_api import create_page_in_tree, insert_mdx_content, ...
  shell:   python3 calctree_api.py build <workspaceId> "Page title" page.mdx

Env:
  CALCTREE_API_KEY   required
  CALCTREE_GRAPH_URL optional, defaults to production
  CALCTREE_APP_URL   optional, defaults to production; the base of printed page links

Run `python3 calctree_api.py --help` for the command list.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

GRAPH_URL = os.environ.get("CALCTREE_GRAPH_URL") or "https://graph.calctree.com/graphql"

# '~' is the platform's latest-revision sentinel (REVISION_INFINITE) and is correct
# because '~' sorts above every base62 character, so it always means "latest".
# Hex-looking values ('ffffffff') appear in older docs and answer today only because
# no revision id has yet sorted above them: a KSUID starting with a letter after 'f'
# silently stops matching. Do not go back to a hex value.
LATEST_REVISION_ID = "~"

APP_URL = (os.environ.get("CALCTREE_APP_URL") or "https://app.calctree.com").rstrip("/")


class CalcTreeError(RuntimeError):
    pass


class GraphQLError(CalcTreeError):
    """The endpoint answered with GraphQL errors. `errors` keeps each error whole,
    `extensions` included, so a caller can branch on `extensions.code`."""

    def __init__(self, message: str, errors: list[dict], http_status: int | None = None):
        super().__init__(message)
        self.errors = errors
        self.http_status = http_status

    @property
    def extensions(self) -> dict:
        """The first error's extensions: the one a refusal carries its code in."""
        for e in self.errors:
            ext = e.get("extensions")
            if isinstance(ext, dict):
                return ext
        return {}

    @property
    def code(self) -> str | None:
        return self.extensions.get("code")


class TransportError(CalcTreeError):
    """No usable answer came back: a timeout, a dropped connection, an HTTP 5xx with
    no GraphQL errors in it, or a body that is not JSON. For a write, whether it
    applied is unknown."""

    def __init__(self, message: str, http_status: int | None = None):
        super().__init__(message)
        self.http_status = http_status


def _auth_headers() -> dict[str, str]:
    """One API key covers reads, page creation and content/calculation writes."""
    key = os.environ.get("CALCTREE_API_KEY")
    if not key:
        raise CalcTreeError("Set CALCTREE_API_KEY")
    return {"x-api-key": key}


# 90s: a content write with many statements is the slowest call here and has been
# observed taking tens of seconds; anything past this is a hang, not slowness.
GQL_TIMEOUT_S = 90


def _graphql_error(errors: list, http_status: int | None = None) -> CalcTreeError:
    if not isinstance(errors, list):
        # Not the GraphQL shape: no code can be read from it, so the outcome is unknown.
        return TransportError(f"the GraphQL errors are not a list: {errors!r:.200}",
                              http_status)
    errors = [e if isinstance(e, dict) else {"message": str(e)} for e in errors]
    msg = "; ".join(str(e.get("message") if e.get("message") is not None else "?")
                    for e in errors)
    prefix = f"HTTP {http_status}, GraphQL" if http_status else "GraphQL"
    # An invalid or empty API key surfaces as a bare "Unexpected error." with no
    # 401 and no mention of auth, so name the likely cause instead of passing it on.
    if re.search(r"unexpected error", msg, re.I):
        return GraphQLError(
            f"{prefix}: {msg} — this is what an invalid or empty CALCTREE_API_KEY "
            "looks like; check the key before debugging anything else.",
            errors, http_status,
        )
    return GraphQLError(f"{prefix}: {msg}", errors, http_status)


def gql(query: str, variables: dict, timeout: int = GQL_TIMEOUT_S) -> dict:
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        GRAPH_URL, data=body, method="POST",
        headers={"Content-Type": "application/json", **_auth_headers()},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
    except urllib.error.HTTPError as e:
        # A refusal can arrive with a 4xx or 5xx status and still carry GraphQL
        # errors with their extensions; keep them rather than flattening to text.
        try:
            raw_err = e.read()
        except (socket.timeout, TimeoutError, http.client.HTTPException,
                ConnectionError, OSError) as read_err:
            raise TransportError(f"HTTP {e.code} from {GRAPH_URL}, and its body could "
                                 f"not be read: {read_err}", e.code) from None
        try:
            payload = json.loads(raw_err)
        except (ValueError, TypeError):
            payload = None
        if isinstance(payload, dict) and payload.get("errors"):
            raise _graphql_error(payload["errors"], e.code) from None
        detail = raw_err[:400].decode(errors="replace")
        msg = f"HTTP {e.code} from the GraphQL endpoint: {detail}"
        if e.code >= 500:
            raise TransportError(msg, e.code) from None
        raise CalcTreeError(msg) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError,
            http.client.HTTPException, OSError) as e:
        # OSError covers ConnectionError and ssl.SSLError mid-response.
        raise TransportError(f"no answer from {GRAPH_URL}: {e}") from None
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        raise TransportError(
            f"the answer from {GRAPH_URL} is not JSON: {raw[:200]!r}") from None
    if not isinstance(payload, dict):
        raise TransportError(
            f"the answer from {GRAPH_URL} is not a JSON object: {raw[:200]!r}")
    errors = payload.get("errors")
    if errors:
        raise _graphql_error(errors)
    if "data" not in payload:
        raise CalcTreeError("GraphQL response carried no data")
    return payload["data"]


def new_id() -> str:
    """Client-minted ids are accepted. Platform-generated ids are 21-char nanoids,
    so id shape is how you tell an API-created page from a UI-created one."""
    return str(uuid.uuid4())


def page_url(workspace_id: str, page_id: str) -> str:
    return f"{APP_URL}/edit/{workspace_id}/{page_id}"


# ---- READ ----

def list_workspace_pages(workspace_id: str) -> list[dict]:
    """Note: deleting a page is a SOFT delete, so trashed pages still come back here."""
    data = gql(
        "query($workspaceId: ID!){ pages(workspaceId: $workspaceId){ id title } }",
        {"workspaceId": workspace_id},
    )
    return data.get("pages") or []


def get_page_context(workspace_id: str, page_id: str) -> dict:
    """The way to verify a page: statements with namedValues and errors.

    Do NOT verify by reading the page back as MDX — MDX round-trips prose but
    returns calculation blocks empty, so a correct page looks broken.
    """
    page, content = None, None
    try:
        d = gql(
            """query($workspaceId: ID!, $pageId: ID!){
                 page(workspaceId: $workspaceId, id: $pageId){ id title }
                 pageContent(workspaceId: $workspaceId, pageId: $pageId){ content }
               }""",
            {"workspaceId": workspace_id, "pageId": page_id},
        )
        page = d.get("page")
        content = (d.get("pageContent") or {}).get("content")
    except CalcTreeError:
        pass

    statements = []
    try:
        d = gql(
            """query($workspaceId: ID!, $calculationId: ID!, $revisionId: ID!){
                 calculation(workspaceId: $workspaceId, calculationId: $calculationId, revisionId: $revisionId){
                   statements { statementId title engine formula namedValues { name value } errors }
                 }
               }""",
            {"workspaceId": workspace_id, "calculationId": page_id, "revisionId": LATEST_REVISION_ID},
        )
        statements = ((d.get("calculation") or {}).get("statements")) or []
    except CalcTreeError:
        pass

    return {"page": page, "content": content, "statements": statements}


def page_mdx(workspace_id: str, page_id: str) -> str | None:
    """Body back as MDX. Prose round-trips; calculation blocks come back EMPTY, so
    never use this to verify a calculation — use get_page_context."""
    d = gql(
        "query($workspaceId: ID!, $pageId: ID!){ pageMDX(workspaceId: $workspaceId, pageId: $pageId) }",
        {"workspaceId": workspace_id, "pageId": page_id},
    )
    return d.get("pageMDX")


# ---- CREATE ----

def create_page_sync(workspace_id: str, title: str, page_id: str | None = None,
                     parent_id: str | None = None) -> dict:
    pid = page_id or new_id()
    page_input = {"id": pid, "title": title, "workspaceId": workspace_id}
    if parent_id:
        page_input["parentId"] = parent_id
    d = gql(
        """mutation($workspaceId: ID!, $input: CreatePageInput!){
             createPageSync(workspaceId: $workspaceId, input: $input){ id title }
           }""",
        {"workspaceId": workspace_id, "input": page_input},
    )
    return d["createPageSync"]


def add_page_node(workspace_id: str, page_id: str, parent_id: str | None = None) -> dict:
    """REQUIRED after create_page_sync, or the page is orphaned and invisible."""
    node_input = {"pageId": page_id}
    if parent_id:
        node_input["parentId"] = parent_id
    d = gql(
        """mutation($workspaceId: ID!, $input: AddPageNodeInput!){
             addPageNode(workspaceId: $workspaceId, input: $input){ newPageId parentId }
           }""",
        {"workspaceId": workspace_id, "input": node_input},
    )
    return d["addPageNode"]


def create_page_in_tree(workspace_id: str, title: str, parent_id: str | None = None) -> dict:
    """Create a page AND register it in the page tree. Both steps are required."""
    page = create_page_sync(workspace_id, title, parent_id=parent_id)
    add_page_node(workspace_id, page["id"], parent_id=parent_id)
    return page


def create_pdf_report(
    workspace_id: str,
    page_ids: list[str],
    title: str = "Report",
    file_name: str = "report",
) -> dict:
    """Create a PDF report and poll until ready. Returns {id, signedUrl, fileSize}."""
    import time

    d = gql(
        """mutation($workspaceId: ID!, $input: CreatePdfReportInput!) {
          createPdfReport(workspaceId: $workspaceId, input: $input) {
            id reportStatus
          }
        }""",
        {
            "workspaceId": workspace_id,
            "input": {
                "pageIds": page_ids,
                "title": title,
                "fileName": file_name,
                "settings": {
                    "paperSize": "A4",
                    "orientation": "portrait",
                    "includeTitlePage": True,
                    "includeTableOfContents": True,
                    "showPageNumbers": True,
                    "pageNumberPosition": "bottom-center",
                },
                "highlightCalcItems": True,
                "mathNotation": True,
                "unitSystem": "si",
            },
        },
    )
    report_id = d["createPdfReport"]["id"]
    for _ in range(60):
        time.sleep(4)
        q = gql(
            """query($workspaceId: ID!, $id: ID!) {
              pdfReport(workspaceId: $workspaceId, id: $id) {
                reportStatus errorMessage fileSize signedUrl
              }
            }""",
            {"workspaceId": workspace_id, "id": report_id},
        )
        r = q["pdfReport"]
        if r["reportStatus"] == "ready":
            return {"id": report_id, "signedUrl": r["signedUrl"], "fileSize": r["fileSize"]}
        if r["reportStatus"] == "error":
            raise CalcTreeError(f"PDF generation failed: {r['errorMessage']}")
    raise CalcTreeError("PDF generation timed out after 4 minutes")


def delete_page(workspace_id: str, page_id: str) -> None:
    """Soft delete: the page still comes back from list_workspace_pages."""
    gql(
        "mutation($workspaceId: ID!, $id: ID!){ deletePage(workspaceId: $workspaceId, id: $id){ id } }",
        {"workspaceId": workspace_id, "id": page_id},
    )


# ---- CONTENT ----

def put_initial_page_content(workspace_id: str, page_id: str, mdx: str) -> None:
    gql(
        """mutation($workspaceId: ID!, $input: PutPageContentInput!){
             putInitialPageContent(workspaceId: $workspaceId, input: $input)
           }""",
        {"workspaceId": workspace_id, "input": {"pageId": page_id, "content": mdx}},
    )


def insert_mdx_content(workspace_id: str, page_id: str, mdx: str,
                       position: dict | None = None) -> dict:
    """Prose and calculation blocks both go through here, and the statements DO
    evaluate server-side — a separate create_or_update_calculation is not needed to
    make a page compute. Statement titles from the MDX `name` attribute are now set
    automatically (fixed on prod 2026-08-24).

    Returns {insertedCount, statementsCreated, warnings}. ALWAYS check
    statementsCreated against the number of blocks you sent: a write that
    persisted nothing is a failure whatever the HTTP status said. `warnings` lists
    what was skipped, currently <PageReference> tags the server refused (template
    not visible, never published, unknown version); it must be empty.

    `position` is a Slate location; the default prepends at [0]. To append, pass
    {"path": [<current top-level node count>]}.
    """
    d = gql(
        """mutation($workspaceId: ID!, $pageId: ID!, $content: String!, $position: LocationInput!){
             insertMDXContent(workspaceId: $workspaceId, pageId: $pageId, content: $content, position: $position){
               insertedCount statementsCreated warnings
             }
           }""",
        {"workspaceId": workspace_id, "pageId": page_id, "content": mdx,
         "position": position or {"path": [0]}},
    )
    return d["insertMDXContent"]


# ---- BLOCKS: read a page as blocks, edit one block by id ----

PAGE_BLOCKS_QUERY = """query($workspaceId: ID!, $pageId: ID!){
  pageBlocks(workspaceId: $workspaceId, pageId: $pageId){
    blocks { id type mdx fingerprint }
    warnings
  }
}"""

EDIT_PAGE_BLOCKS_MUTATION = """mutation($workspaceId: ID!, $pageId: ID!, $operations: [BlockEditOperationInput!]!){
  editPageBlocks(workspaceId: $workspaceId, pageId: $pageId, operations: $operations){
    blockIds statementsCreated statementsDeleted warnings
  }
}"""

EDIT_OPS = ("insertContent", "replaceBlock", "deleteBlock", "moveBlock", "replaceText")
# Only these may be retried once after a CONFLICT. replaceBlock and deleteBlock never
# are: the fingerprint covers comment marks, so a CONFLICT may mean someone just
# commented on the block, and replacing or deleting it again would drop the comment.
RETRYABLE_OPS = ("replaceText", "moveBlock", "insertContent")
# Refusals the server makes before anything is written (C-edit-api). Every other
# failure of the mutation leaves the outcome unknown.
REFUSED_BEFORE_WRITE = ("NOT_FOUND", "BLOCK_NOT_FOUND", "BLOCK_AMBIGUOUS", "CONFLICT",
                        "INVALID_OPERATION")
# Errors raised before the resolver runs at all: the request never executed.
NOT_EXECUTED = ("GRAPHQL_PARSE_FAILED", "GRAPHQL_VALIDATION_FAILED", "BAD_USER_INPUT")
TRANSPORT = "TRANSPORT"  # BlockEditError.code when no GraphQL answer came back


class BlockEditError(CalcTreeError):
    """editPageBlocks did not succeed.

    code              the refusal's extensions.code, or TRANSPORT
    outcome           "refused": nothing was written (statements may still have been
                      created; see statements_created). "unknown": the edit may or may
                      not have applied (WRITE_FAILED, a transport failure, or an error
                      with no C-edit-api code) and must not be replayed blindly.
    operation_index   which operation INVALID_OPERATION names, else None
    statements_created  extensions.statementsCreated, None if the refusal had none
    block_ids         the ids the edit minted (WRITE_FAILED only)
    blocks            the page read again after the failure ({"blocks", "warnings"}),
                      or None when no re-read was made or it failed
    reread_error      why that re-read failed, if it did
    present_ids, absent_ids, unchecked_ids
                      for an unknown outcome: the minted ids found among the page's
                      top-level blocks, not found there, and not checked (the re-read
                      failed, or the id may sit inside a container the read does not
                      list)
    retried           True when this failure came from the single automatic retry
    """

    def __init__(self, message: str, *, code: str | None, outcome: str,
                 operation_index: int | None = None,
                 statements_created: int | None = None,
                 block_ids: list[str] | None = None,
                 blocks: dict | None = None, reread_error: str | None = None,
                 present_ids: list[str] | None = None,
                 absent_ids: list[str] | None = None,
                 unchecked_ids: list[str] | None = None,
                 retried: bool = False, errors: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.outcome = outcome
        self.operation_index = operation_index
        self.statements_created = statements_created
        self.block_ids = block_ids or []
        self.blocks = blocks
        self.reread_error = reread_error
        self.present_ids = present_ids or []
        self.absent_ids = absent_ids or []
        self.unchecked_ids = unchecked_ids or []
        self.retried = retried
        self.errors = errors or []

    def as_dict(self) -> dict:
        return {
            "code": self.code, "outcome": self.outcome, "message": str(self),
            "operationIndex": self.operation_index,
            "statementsCreated": self.statements_created,
            "blockIds": self.block_ids, "retried": self.retried,
            "presentIds": self.present_ids, "absentIds": self.absent_ids,
            "uncheckedIds": self.unchecked_ids,
            "rereadError": self.reread_error, "blocks": self.blocks,
        }


def page_blocks(workspace_id: str, page_id: str) -> dict:
    """The page as its top-level blocks, in order: {"blocks": [{id, type, mdx,
    fingerprint}], "warnings": [...]}. What you read before editing by id.

    `mdx` is None when the server cannot write the block whole (an image, a type
    with no MDX form, a statement it cannot find, ...); a warning names it. Such a
    block is UNREADABLE: never write its MDX back, and never replace it with MDX you
    composed without seeing it. Move or delete it by id instead. `id` is None for a
    block that has none; it cannot be edited by id.

    Held toggle children and nested list items are listed as blocks of their own,
    with no marker of what holds them: their indent is not in the MDX.
    """
    d = gql(PAGE_BLOCKS_QUERY, {"workspaceId": workspace_id, "pageId": page_id})
    if not isinstance(d, dict):
        raise CalcTreeError(f"pageBlocks answered with no data: {d!r}")
    if "pageBlocks" not in d:
        raise CalcTreeError(f"the answer has no pageBlocks field: {d!r}")
    pb = d["pageBlocks"]
    if pb is None:
        raise CalcTreeError(f"page {page_id} is not in workspace {workspace_id}")
    # A malformed read must never count as proof that ids are absent.
    if not isinstance(pb, dict) or not isinstance(pb.get("blocks"), list):
        raise CalcTreeError(f"pageBlocks answered without a block list: {pb!r}")
    for b in pb["blocks"]:
        if (not isinstance(b, dict) or "id" not in b
                or not isinstance(b["id"], (str, type(None)))
                or not isinstance(b.get("type"), str)
                or "mdx" not in b or not isinstance(b["mdx"], (str, type(None)))
                or not isinstance(b.get("fingerprint"), str) or not b["fingerprint"]):
            raise CalcTreeError(f"pageBlocks answered with a malformed block: {b!r}")
    return {"blocks": pb["blocks"], "warnings": pb.get("warnings") or []}


def _op_kind(op: dict) -> str:
    keys = [k for k in op if op.get(k) is not None]
    if len(keys) != 1 or keys[0] not in EDIT_OPS:
        raise ValueError(f"an operation sets exactly one of {', '.join(EDIT_OPS)}: {op!r}")
    return keys[0]


def _validate_ops(operations: list[dict]) -> None:
    if not operations:
        raise ValueError("no operations")
    for i, op in enumerate(operations):
        kind = _op_kind(op)
        body = op[kind]
        # Never write back an unreadable block: its mdx is None, and so is anything
        # built from it.
        for field in ("content", "newMdx"):
            if field in body and not isinstance(body[field], str):
                raise ValueError(
                    f"operation {i} ({kind}): {field} must be MDX text, got "
                    f"{body[field]!r}. A block whose mdx read null is unreadable and "
                    "must never be written back; move or delete it by id instead.")
            if field in body and not body[field].strip():
                raise ValueError(f"operation {i} ({kind}): {field} is empty")


def _op_refs(op: dict) -> list[tuple[str, str]]:
    """(block id, fingerprint field) for the target and the anchor of one op."""
    kind = _op_kind(op)
    body = op[kind]
    refs = []
    if body.get("blockId"):
        refs.append((body["blockId"], "fingerprint"))
    if body.get("anchorBlockId"):
        refs.append((body["anchorBlockId"], "anchorFingerprint"))
    return refs


def _by_id(read: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for b in read.get("blocks") or []:
        if b.get("id"):
            out.setdefault(b["id"], []).append(b)
    return out


def _with_fingerprints(operations: list[dict], read: dict) -> list[dict]:
    """Copy of the ops with every missing fingerprint filled from `read`. A
    fingerprint the caller gave is kept: it is the one their edit was based on."""
    index = _by_id(read)
    out = []
    for op in operations:
        kind = _op_kind(op)
        body = dict(op[kind])
        for block_id, field in _op_refs(op):
            found = index.get(block_id) or []
            if not body.get(field) and len(found) == 1:
                body[field] = found[0]["fingerprint"]
        out.append({kind: body})
    return out


def _check_guarded(operations: list[dict], read: dict | None) -> None:
    """Refuse an op whose target or anchor has no fingerprint, and a replaceBlock
    whose target read as unreadable. An edit with no fingerprint has nothing to stop
    it overwriting a change or a comment it has not seen, so it is never sent."""
    index = _by_id(read or {"blocks": []})
    for i, op in enumerate(operations):
        kind = _op_kind(op)
        body = op[kind]
        for block_id, field in _op_refs(op):
            if not body.get(field):
                n = len(index.get(block_id) or [])
                where = ("not among the top-level blocks of the read" if n == 0 else
                         "more than once in the read") if read else "no read was passed"
                raise ValueError(
                    f"operation {i} ({kind}): no {field} for block {block_id} ({where}). "
                    "The skill does not send an edit without a fingerprint. pageBlocks "
                    "lists top-level blocks only, so a block inside columns cannot be "
                    "edited by id yet.")
        if kind == "replaceBlock":
            if read is None:
                raise ValueError(
                    f"operation {i} (replaceBlock): pass the read the edit is based on. "
                    "Without it the skill cannot tell whether the target is unreadable "
                    "(mdx null), and a replace would discard content you have not seen.")
            found = index.get(body["blockId"]) or []
            if len(found) == 1 and found[0].get("mdx") is None:
                raise ValueError(
                    f"operation {i} (replaceBlock): block {body['blockId']} is unreadable "
                    "(mdx null): replacing it would discard content you have not seen. "
                    "Delete it by id if you mean to remove it.")


def _retry_ops(operations: list[dict], read: dict | None, fresh: dict,
               statements_created) -> tuple[list[dict] | None, str]:
    """The ops to retry once after a CONFLICT, with fresh fingerprints, or None and
    the reason there is no retry."""
    if read is None:
        return None, "no earlier read to compare with, so no automatic retry"
    kinds = [_op_kind(op) for op in operations]
    if any(k not in RETRYABLE_OPS for k in kinds):
        bad = sorted({k for k in kinds if k not in RETRYABLE_OPS})
        return None, (f"{', '.join(bad)} is never retried automatically: the fingerprint "
                      "covers comments, and a new comment would be lost")
    if statements_created != 0:
        return None, (f"the refusal reports statementsCreated={statements_created!r}; "
                      "a retry could create them twice")
    before, after = _by_id(read), _by_id(fresh)
    retry = []
    for op in operations:
        kind = _op_kind(op)
        body = dict(op[kind])
        for block_id, field in _op_refs(op):
            old, new = before.get(block_id) or [], after.get(block_id) or []
            if len(old) != 1 or len(new) != 1:
                return None, f"block {block_id} is not exactly once in both reads"
            old, new = old[0], new[0]
            if body.get(field) and body[field] != old["fingerprint"]:
                return None, (f"the {field} sent for {block_id} is not from the read "
                              "passed in, so its MDX cannot be compared")
            if old.get("mdx") is None or new.get("mdx") is None:
                return None, f"block {block_id} is unreadable (mdx null)"
            if old["mdx"] != new["mdx"]:
                return None, f"block {block_id} changed since it was read"
            if body.get(field):
                body[field] = new["fingerprint"]
        retry.append({kind: body})
    return retry, ""


def _unknown_outcome(workspace_id: str, page_id: str, operations: list[dict],
                     read: dict | None, message: str, code: str, block_ids: list[str],
                     statements_created, retried: bool,
                     errors: list[dict] | None = None) -> BlockEditError:
    """Read the page once and say which minted ids are on it. Never writes."""
    try:
        fresh = page_blocks(workspace_id, page_id)
    except CalcTreeError as e:
        return BlockEditError(
            f"{message}. Outcome unknown: the page could not be read again ({e}), so "
            "the minted ids are not checked. Read the page before doing anything else.",
            code=code, outcome="unknown", statements_created=statements_created,
            block_ids=block_ids, blocks=None, reread_error=str(e),
            unchecked_ids=list(block_ids), retried=retried, errors=errors)
    top = {b["id"] for b in fresh["blocks"] if b.get("id")}
    known_top = top | set(_by_id(read or {"blocks": []}))
    present = [i for i in block_ids if i in top]
    missing = [i for i in block_ids if i not in top]
    # pageBlocks lists top-level blocks only, so a minted id that is not listed may
    # sit inside a container. The edit is all or nothing: if any minted id is on the
    # page it applied, and the rest are nested. With none present, "absent" is proof
    # only when every op puts its first new block at the top level.
    # A move inside a container nests its block, and so anything placed beside it.
    could_nest = any(
        (_op_kind(op) in ("insertContent", "moveBlock")
         and str(op[_op_kind(op)].get("position", "")).startswith("inside"))
        or any(ref not in known_top for ref, _ in _op_refs(op))
        for op in operations)
    absent, unchecked = ([], missing) if (present or could_nest) else (missing, [])
    return BlockEditError(
        f"{message}. Outcome unknown; the page was read again: minted ids present "
        f"{present}, absent {absent}, not checked {unchecked}. Nothing was resent.",
        code=code, outcome="unknown", statements_created=statements_created,
        block_ids=block_ids, blocks=fresh, present_ids=present, absent_ids=absent,
        unchecked_ids=unchecked, retried=retried, errors=errors)


def _send_edit(workspace_id: str, page_id: str, operations: list[dict]) -> dict:
    d = gql(EDIT_PAGE_BLOCKS_MUTATION,
            {"workspaceId": workspace_id, "pageId": page_id, "operations": operations})
    result = d.get("editPageBlocks") if isinstance(d, dict) else None
    if (not isinstance(result, dict) or not isinstance(result.get("blockIds"), list)
            or not isinstance(result.get("statementsCreated"), int)
            or not isinstance(result.get("statementsDeleted"), int)):
        raise CalcTreeError(f"editPageBlocks returned {result!r} with no error")
    return result


def edit_page_blocks(workspace_id: str, page_id: str, operations: list[dict],
                     read: dict | None = None) -> dict:
    """Edit a page's blocks by id with editPageBlocks, all or nothing.

    `operations` is a list of one-key dicts in the mutation's own shape, e.g.
      {"replaceText": {"blockId": b, "original": "8 m", "replacement": "9 m"}}
    `read` is the page_blocks() result your edit is based on. Pass it: missing
    fingerprints are filled from it (the skill never computes one), and only with it
    can a CONFLICT be retried. A fingerprint you set yourself is sent unchanged. An
    op whose target or anchor has no fingerprint is refused (ValueError) before
    anything is sent, as is a replaceBlock whose target read as unreadable.

    Returns {blockIds, statementsCreated, statementsDeleted, warnings, retried}.
    Raises BlockEditError. What it does per failure:
      CONFLICT: always reads the page again. Retries once, with the fresh
        fingerprints, only when every op is replaceText, moveBlock or insertContent,
        the refusal's statementsCreated is 0, and every target's and anchor's mdx is
        non-null and the same in both reads. Never a second retry. Otherwise the
        fresh read is on the error.
      WRITE_FAILED, a transport failure (timeout, dropped connection, HTTP 5xx), an
        error with no C-edit-api code, or an answer with neither data nor errors: the
        outcome is unknown. Reads the page once,
        reports which minted ids are on it, and never writes again.
      NOT_FOUND, BLOCK_NOT_FOUND, BLOCK_AMBIGUOUS, INVALID_OPERATION: nothing was
        written; raised as is.
    """
    _validate_ops(operations)
    ops = _with_fingerprints(operations, read) if read else [dict(o) for o in operations]
    _check_guarded(ops, read)
    retried = False
    while True:
        try:
            result = _send_edit(workspace_id, page_id, ops)
            return {**result, "retried": retried}
        except TransportError as e:
            raise _unknown_outcome(workspace_id, page_id, ops, read, str(e), TRANSPORT,
                                   [], None, retried) from None
        except GraphQLError as e:
            ext = e.extensions
            code = ext.get("code")
            created = ext.get("statementsCreated")
            block_ids = list(ext.get("blockIds") or [])
            if code in NOT_EXECUTED and not (e.http_status or 0) >= 500:
                raise BlockEditError(str(e), code=code, outcome="refused",
                                     retried=retried, errors=e.errors) from None
            if code not in REFUSED_BEFORE_WRITE:
                raise _unknown_outcome(workspace_id, page_id, ops, read, str(e),
                                       code or "UNKNOWN", block_ids, created, retried,
                                       e.errors) from None
            if code != "CONFLICT":
                raise BlockEditError(str(e), code=code, outcome="refused",
                                     operation_index=ext.get("operationIndex"),
                                     statements_created=created, retried=retried,
                                     errors=e.errors) from None
            # CONFLICT: always read again.
            try:
                fresh = page_blocks(workspace_id, page_id)
            except CalcTreeError as re_err:
                raise BlockEditError(
                    f"{e}. The page could not be read again ({re_err}); read it before "
                    "editing.", code=code, outcome="refused", statements_created=created,
                    reread_error=str(re_err), retried=retried, errors=e.errors) from None
            if retried:
                raise BlockEditError(
                    f"{e}. Second CONFLICT after the one automatic retry; the fresh "
                    "blocks are on this error.", code=code, outcome="refused",
                    statements_created=created, blocks=fresh, retried=True,
                    errors=e.errors) from None
            retry, why = _retry_ops(ops, read, fresh, created)
            if retry is None:
                raise BlockEditError(
                    f"{e}. Not retried: {why}. The fresh blocks are on this error.",
                    code=code, outcome="refused", statements_created=created,
                    blocks=fresh, errors=e.errors) from None
            ops, read, retried = retry, fresh, True
        except CalcTreeError as e:
            # No answer the skill recognises (a null result, a body with no errors
            # and no data): the write may have applied.
            raise _unknown_outcome(workspace_id, page_id, ops, read, str(e), "UNKNOWN",
                                   [], None, retried) from None


def replace_block(workspace_id: str, page_id: str, block_id: str, new_mdx: str,
                  read: dict | None = None) -> dict:
    """Replace one block with the blocks `new_mdx` describes (new ids). Reads the page
    first unless `read` is given. Refuses an unreadable (mdx null) target: you cannot
    know what replacing it would discard. Never retried after a CONFLICT."""
    read = read or page_blocks(workspace_id, page_id)
    return edit_page_blocks(workspace_id, page_id,
                            [{"replaceBlock": {"blockId": block_id, "newMdx": new_mdx}}],
                            read)


def replace_text(workspace_id: str, page_id: str, block_id: str, original: str,
                 replacement: str, read: dict | None = None) -> dict:
    """Replace `original` (exactly once in the block's text) with `replacement`. The
    block keeps its id, its other text and its comments."""
    read = read or page_blocks(workspace_id, page_id)
    return edit_page_blocks(workspace_id, page_id, [{"replaceText": {
        "blockId": block_id, "original": original, "replacement": replacement}}], read)


def delete_block(workspace_id: str, page_id: str, block_id: str,
                 read: dict | None = None) -> dict:
    read = read or page_blocks(workspace_id, page_id)
    return edit_page_blocks(workspace_id, page_id,
                            [{"deleteBlock": {"blockId": block_id}}], read)


def move_block(workspace_id: str, page_id: str, block_id: str, position: str,
               anchor_block_id: str, read: dict | None = None) -> dict:
    """position: before, after, inside-start, inside-end (relative to the anchor)."""
    read = read or page_blocks(workspace_id, page_id)
    return edit_page_blocks(workspace_id, page_id, [{"moveBlock": {
        "blockId": block_id, "position": position, "anchorBlockId": anchor_block_id}}],
        read)


def insert_block(workspace_id: str, page_id: str, mdx: str, position: str,
                 anchor_block_id: str | None = None, read: dict | None = None) -> dict:
    """position: start or end (no anchor), or before, after, inside-start, inside-end
    (with an anchor). Returns the new blocks' ids in blockIds."""
    read = read or page_blocks(workspace_id, page_id)
    body = {"position": position, "content": mdx}
    if anchor_block_id:
        body["anchorBlockId"] = anchor_block_id
    return edit_page_blocks(workspace_id, page_id, [{"insertContent": body}], read)


# ---- TEMPLATES ----

def list_templates(workspace_id: str, keywords: list[str] | None = None) -> list[dict]:
    """Every template this workspace can see (its own plus built-ins, deleted ones
    excluded), optionally filtered client-side: a template matches when every
    keyword appears in its name, description or tags. There is no server-side
    search. Pages until an EMPTY page comes back: `first` is capped at 100
    server-side, so a short page is not the end.

    A template with latestVersionId None has never been published and cannot be
    referenced with <PageReference> through the API.
    """
    out: list[dict] = []
    after = None
    while True:
        d = gql(
            """query($workspaceId: ID!, $first: Int, $after: ID){
                 workspaceTemplates(workspaceId: $workspaceId, first: $first, after: $after){
                   id name description tags source sourceId latestVersionId
                   workspace { id }
                 }
               }""",
            {"workspaceId": workspace_id, "first": 100, "after": after},
        )
        rows = d["workspaceTemplates"] or []
        if not rows:
            break
        out.extend(rows)
        after = rows[-1]["id"]
    if keywords:
        kws = [k.lower() for k in keywords]

        def hay(t: dict) -> str:
            return " ".join([t.get("name") or "", t.get("description") or "",
                             " ".join(t.get("tags") or [])]).lower()
        out = [t for t in out if all(k in hay(t) for k in kws)]
    return out


def page_templates(workspace_id: str, page_id: str) -> list[dict]:
    """Templates saved from a page, each with its latest published version number.
    How a caller that knows only a page id finds the templateId a <PageReference>
    needs. latestVersion None means never published: not referenceable via API."""
    d = gql(
        """query($workspaceId: ID!, $pageId: ID!){
             pageTemplates(workspaceId: $workspaceId, pageId: $pageId){
               templateId name latestVersion latestVersionId workspace { id }
             }
           }""",
        {"workspaceId": workspace_id, "pageId": page_id},
    )
    return d["pageTemplates"] or []


def get_template_version(workspace_id: str, version_id: str) -> dict | None:
    """One published version: its MDX `content` (what you copy) and the
    calculationId/revisionId a reference pins (read them with the calculation
    query to learn the template's input names)."""
    d = gql(
        """query($workspaceId: ID!, $id: ID!){
             workspaceTemplateVersion(workspaceId: $workspaceId, id: $id){
               id templateId version nameAtPublish calculationId revisionId content
             }
           }""",
        {"workspaceId": workspace_id, "id": version_id},
    )
    return d["workspaceTemplateVersion"]


# ---- CALCULATIONS ----

def create_or_update_calculation(workspace_id: str, page_id: str,
                                 statements: list[dict]) -> dict:
    """Write the calculation graph only, with no page body. The calculation id
    equals the page id. Each statement is {statementId?, title, engine, formula};
    engine is one of mathjs, multiline_mathjs, python, excel, dataset, connection.

    Unlike insert_mdx_content, this DOES set titles.
    """
    with_statements = [
        {
            "statementId": s.get("statementId") or new_id(),
            "formula": s["formula"],
            "title": s["title"],
            "engine": s["engine"],
        }
        for s in statements
    ]
    d = gql(
        """mutation($workspaceId: ID!, $calculationId: ID!, $withStatements: [CreateStatementInput!]!){
             createOrUpdateCalculation(workspaceId: $workspaceId, calculationId: $calculationId, withStatements: $withStatements){
               calculationId revisionId
             }
           }""",
        {"workspaceId": workspace_id, "calculationId": page_id, "withStatements": with_statements},
    )
    return d["createOrUpdateCalculation"]


def _js_number(n) -> str:
    """Match JS String(n): 8 not 8.0."""
    if isinstance(n, bool):
        return "true" if n else "false"
    if isinstance(n, float) and n.is_integer():
        return str(int(n))
    return str(n)


def value_to_mathjs_source(raw) -> str:
    """A namedValue from get_page_context arrives JSON-encoded; turn it back into
    mathjs source so downstream formulas can consume it (Unit -> "8 m")."""
    v = raw
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except (ValueError, TypeError):
            return json.dumps(raw)
    if isinstance(v, dict) and v.get("mathjs") == "Unit":
        return f"{_js_number(v.get('value'))} {v.get('unit')}"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _js_number(v)
    return json.dumps(v, separators=(",", ":"))


def _iso_now() -> str:
    now = datetime.now(timezone.utc)
    return f"{now.strftime('%Y-%m-%dT%H:%M:%S')}.{now.microsecond // 1000:03d}Z"


def reference_page_via_api(workspace_id: str, target_page_id: str,
                           source_page_id: str, alias: str | None = None) -> dict:
    """Cross-page reference: a point-in-time snapshot of the source page's computed
    values, written onto the target as a multiline_mathjs object.

    The "__ct_meta" key is what promotes it into a real source-linked page
    reference rather than a plain block. Summary and roll-up pages should
    reference upstream results this way, not recompute them.
    """
    src = get_page_context(workspace_id, source_page_id)
    title = (src.get("page") or {}).get("title") or "page"
    # alias derivation matches the frontend: every non-word char becomes '_'
    a = alias or re.sub(r"\W", "_", title)
    entries = [
        f"  {json.dumps(nv['name'])}: {value_to_mathjs_source(nv.get('value'))}"
        for s in src["statements"] for nv in (s.get("namedValues") or []) if nv.get("name")
    ]
    meta = {
        "sourcePageId": source_page_id,
        "sourcePageTitle": title,
        "sourceWorkspaceId": workspace_id,
        "importedAt": _iso_now(),
    }
    count = len(entries)
    entries.append(f'  "__ct_meta": {json.dumps(meta, separators=(",", ":"))}')
    formula = "%s = {\n%s\n}" % (a, ",\n".join(entries))
    statement_id = new_id()
    create_or_update_calculation(workspace_id, target_page_id, [
        {"statementId": statement_id, "title": f"Page: {a}",
         "formula": formula, "engine": "multiline_mathjs"},
    ])
    return {"alias": a, "statementId": statement_id, "count": count}


# ---- EXECUTE (run a page's calc graph with custom inputs) ----

def simple_calculate(workspace_id: str, calculation_id: str,
                     scope: list[dict] | None = None) -> dict:
    """Execute a page's calculation graph with optional input overrides. This is the
    read-only "use a page as a tool" call: it evaluates the full graph, substituting
    any named values you pass in ``scope``, and returns every statement's recomputed
    ``namedValues`` plus errors/warnings.

    ``calculation_id`` equals the page id. ``scope`` entries are MathJS-serialised:
    ``[{"name": "span", "value": "10 m"}, {"name": "load", "value": "45 kN / m"}]``.

    NOTE: dataset variables (VLOOKUP) are NOT included in the simpleCalculate scope —
    they always report "Undefined symbol" even when the dataset works in the UI.
    """
    d = gql(
        """query SimpleCalculate($workspaceId: ID!, $calculationId: ID!, $scope: [ScopeNamedValueInput!]!) {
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
           }""",
        {"workspaceId": workspace_id, "calculationId": calculation_id,
         "scope": scope or []},
    )
    return d["simpleCalculate"]


# ---- CSV DATASET UPLOAD ----

def upload_csv_dataset(workspace_id: str, page_id: str, file_name: str,
                       csv_content: str) -> str | None:
    """Upload a CSV dataset to a page via the presigned S3 flow.

    After uploading, wait at least 60 seconds before inserting MDX that uses VLOOKUP
    against this dataset — the server must process the file first.

    The dataset name comes from the CSV filename (sans ``.csv``). **No leading
    underscore** in the filename — ``_chain_catalog.csv`` silently produces 0
    variables; ``chain_catalog.csv`` works.

    Returns the file id on success, or None if the presigned URL could not be obtained.
    """
    d = gql(
        """mutation($w: ID!, $p: ID!, $f: String!, $t: String!){
             createPresignedUploadPost(workspaceId: $w, pageId: $p, fileName: $f, fileType: $t){
               presignedPost { url fields } file { id }
             }
           }""",
        {"w": workspace_id, "p": page_id, "f": file_name, "t": "text/csv"},
    )
    pp = d.get("createPresignedUploadPost")
    if not pp:
        return None
    presigned = pp["presignedPost"]
    # Build multipart/form-data manually (stdlib only, no requests)
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for k, v in presigned["fields"].items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{v}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'
        f"Content-Type: text/csv\r\n\r\n".encode()
        + csv_content.encode("utf-8")
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        presigned["url"], data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=GQL_TIMEOUT_S) as res:
            pass  # 200 or 204 is success
    except urllib.error.HTTPError as e:
        if e.code not in (200, 204):
            raise CalcTreeError(f"CSV upload failed: HTTP {e.code}") from None
    return pp["file"]["id"]


# ---- STATEMENT TITLES ----

TITLED_COMPONENTS = (
    "Assignment|EquationBlock|Python|SelectInput|RadioInput|SimpleInput|"
    "MatrixBlock|TrafficLights|InputTable"
)
_BLOCK_RE = re.compile(
    rf"<({TITLED_COMPONENTS})\b([\s\S]*?)(?:/>|>([\s\S]*?)</\1>)"
)
_NAME_RE = re.compile(r'\bname\s*=\s*"([^"]*)"')
_PAGE_REFERENCE_RE = re.compile(r"<PageReference\b")
_FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})")
_BACKTICKS_RE = re.compile(r"`+")


def _strip_code(mdx: str) -> str:
    """The MDX with its code shown as text removed, so a tag inside code (prose, not a
    block) is not counted. Fences follow CommonMark: a line opening with three or more
    ` or ~ runs to a closing fence of the same character at least as long (or to the
    end). Code spans are matched within one line only: a backtick run closes at the
    next run of the same length on that line, and a run with no closer there, or one
    escaped with a backslash, is literal. Where this differs from CommonMark (a span
    that wraps a line) it keeps more text, so a real block is never hidden; at worst
    a tag in a wrapped span is counted. The fenced source inside a calculation block
    goes too; its tag stays, so it still counts."""
    kept, fence = [], ""
    for line in mdx.splitlines(keepends=True):
        m = _FENCE_RE.match(line)
        if fence:
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                    and not line[m.end():].strip()):
                fence = ""
            continue
        if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
            fence = m.group(1)
            continue
        kept.append(_strip_code_spans(line))
    return "".join(kept)


def _strip_code_spans(line: str) -> str:
    runs = list(_BACKTICKS_RE.finditer(line))
    out, pos, i = [], 0, 0
    while i < len(runs):
        opener = runs[i]
        escaped = opener.start() > 0 and line[opener.start() - 1] == "\\"
        closer = None if escaped else next(
            (j for j in range(i + 1, len(runs))
             if len(runs[j].group()) == len(opener.group())), None)
        if closer is None:
            i += 1
            continue
        out.append(line[pos:opener.start()])
        pos, i = runs[closer].end(), closer + 1
    out.append(line[pos:])
    return "".join(out)


_ATTR_FORMULA_RE = re.compile(r"""\bformula\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_FENCED_RE = re.compile(r"```[a-z]*\n([\s\S]*?)```")
_ASSIGN_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*=(?!=)")


def parse_mdx_blocks(mdx: str) -> list[dict]:
    """Pull `name` plus the variables each block assigns, in document order."""
    out = []
    for m in _BLOCK_RE.finditer(mdx):
        component, attrs, inner = m.group(1), m.group(2) or "", m.group(3) or ""
        name_m = _NAME_RE.search(attrs)
        if not name_m:
            continue
        name = name_m.group(1)
        attr_formula = _ATTR_FORMULA_RE.search(attrs)
        fenced = _FENCED_RE.search(inner)
        src = ""
        if attr_formula:
            src = attr_formula.group(1) or attr_formula.group(2) or ""
        elif fenced:
            src = fenced.group(1)
        src = (src.replace("&#10;", "\n").replace("&lt;", "<")
                  .replace("&gt;", ">").replace("&amp;", "&"))
        assigns = [m2.group(1) for m2 in
                   (_ASSIGN_RE.match(line) for line in src.split("\n")) if m2]
        # <InputTable name="_x"> carries no formula: it imports as `_x = cttable(...)`,
        # so the name IS the variable it defines. Without this it has no assigns, gets
        # filtered out, and stays "Untitled Statement".
        if component == "InputTable" and not assigns:
            assigns.append(name)
        out.append({"component": component, "name": name, "assigns": assigns})
    return out


# 30s: server-side evaluation of a page of formulas settles well inside this; past it
# the graph is not going to evaluate and waiting longer will not help.
# 3 attempts: each retry re-reads the statement ids, and in observed runs a single
# retry was always enough. The third exists only so one unlucky run is not fatal.
TITLE_SETTLE_TIMEOUT_S = 30.0
TITLE_ATTEMPTS = 3
# 1.5s between polls: fast enough that the common case adds no noticeable delay,
# slow enough not to hammer the endpoint through a 30s wait.
POLL_INTERVAL_S = 1.5


def apply_mdx_statement_titles(workspace_id: str, page_id: str, mdx: str,
                               settle_timeout_s: float = TITLE_SETTLE_TIMEOUT_S,
                               attempts: int = TITLE_ATTEMPTS) -> dict:
    """LEGACY: set statement titles from the `name` attributes in the MDX.

    As of 2026-08-24, insertMDXContent sets titles automatically and this function
    is no longer needed for new pages. It remains available for repairing pages
    created before the fix, where statements may still be titled "Untitled Statement".
    """
    blocks = [b for b in parse_mdx_blocks(mdx) if b["assigns"]]
    if not blocks:
        return {"titled": 0, "unmatched": [], "untitledLeft": 0, "verified": True, "attempts": 0}

    def evaluated(c) -> bool:
        return bool(c["statements"]) and any(
            nv.get("name") for st in c["statements"] for nv in (st.get("namedValues") or [])
        )

    def wait_evaluated(timeout_s: float) -> dict:
        deadline = time.monotonic() + timeout_s
        c = get_page_context(workspace_id, page_id)
        while time.monotonic() < deadline and not evaluated(c):
            time.sleep(POLL_INTERVAL_S)
            c = get_page_context(workspace_id, page_id)
        return c

    last = {"titled": 0, "unmatched": [b["name"] for b in blocks],
            "untitledLeft": 0, "verified": False, "attempts": 0}

    for attempt in range(1, attempts + 1):
        ctx = wait_evaluated(settle_timeout_s)

        used: set[str] = set()
        updates: list[dict] = []
        for st in ctx["statements"]:
            names = {nv["name"] for nv in (st.get("namedValues") or []) if nv.get("name")}
            best, best_score = None, 0
            for block in blocks:
                if block["name"] in used:
                    continue
                score = sum(1 for a in block["assigns"] if a in names)
                if score > 0 and score > best_score:
                    best, best_score = block, score
            if not best:
                continue
            used.add(best["name"])
            updates.append({
                "statementId": st["statementId"], "title": best["name"],
                "formula": st["formula"], "engine": st["engine"],
            })

        unmatched = [b["name"] for b in blocks if b["name"] not in used]
        if not updates:
            return {"titled": 0, "unmatched": unmatched,
                    "untitledLeft": len(ctx["statements"]), "verified": True,
                    "attempts": attempt}

        create_or_update_calculation(workspace_id, page_id, updates)

        # Confirm rather than trust: poll until the intended titles are visible.
        intended = {u["statementId"]: u["title"] for u in updates}
        deadline = time.monotonic() + settle_timeout_s
        pending = list(intended)
        while True:
            after = get_page_context(workspace_id, page_id)
            by_id = {st["statementId"]: st for st in after["statements"]}
            pending = [sid for sid, want in intended.items()
                       if (by_id.get(sid) or {}).get("title") != want]
            if not pending or time.monotonic() >= deadline:
                break
            time.sleep(POLL_INTERVAL_S)

        untitled_left = sum(
            1 for st in after["statements"]
            if not st.get("title") or st["title"] == "Untitled Statement"
        )
        last = {"titled": len(updates) - len(pending), "unmatched": unmatched,
                "untitledLeft": untitled_left, "verified": not pending,
                "attempts": attempt}
        if not pending:
            return last
        # Stale ids: fall through and re-read them.

    return last


# ---- the whole write path in one call ----

def build_page(workspace_id: str, title: str, mdx: str,
               parent_id: str | None = None) -> dict:
    """create page + register in tree -> insert MDX -> read back. Returns the page,
    the insert counts and the settled statements.

    insertMDXContent now sets statement titles from the MDX name attribute
    automatically (fixed on prod 2026-08-24), so a separate title pass is no
    longer needed.
    """
    page = create_page_in_tree(workspace_id, title, parent_id=parent_id)
    inserted = insert_mdx_content(workspace_id, page["id"], mdx)
    if inserted["statementsCreated"] == 0 and inserted["insertedCount"] > 0:
        raise CalcTreeError(
            f"insertMDXContent inserted {inserted['insertedCount']} node(s) but created 0 "
            "statements: the page will look correct and not compute"
        )
    if inserted.get("warnings"):
        raise CalcTreeError(
            "insertMDXContent skipped part of the content: " + "; ".join(inserted["warnings"])
        )
    time.sleep(2)  # settle before reading back
    ctx = get_page_context(workspace_id, page["id"])
    return {"page": page, "inserted": inserted,
            "statements": ctx["statements"], "url": page_url(workspace_id, page["id"])}


def audit_untitled(workspace_id: str, page_ids: list[str]) -> dict:
    """Find pages carrying statements still titled "Untitled Statement".

    LEGACY: useful for pages created before 2026-08-24, when insertMDXContent did
    not set titles. New pages should not need this.
    """
    findings = []
    for pid in page_ids:
        ctx = get_page_context(workspace_id, pid)
        untitled = [st for st in ctx["statements"]
                    if not st.get("title") or st["title"] == "Untitled Statement"]
        if untitled:
            findings.append({
                "pageId": pid,
                "title": (ctx.get("page") or {}).get("title"),
                "untitled": len(untitled),
                "total": len(ctx["statements"]),
                "url": page_url(workspace_id, pid),
            })
    return {"checked": len(page_ids), "affected": findings}


# ---- CLI ----

def _fmt_value(raw) -> str:
    v = raw
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except (ValueError, TypeError):
            return str(raw)
    if isinstance(v, dict) and v.get("mathjs") == "Unit":
        return f"{_js_number(v.get('value'))} {v.get('unit')}"
    return json.dumps(v, separators=(",", ":"))


def _print_statements(statements: list[dict]) -> None:
    for s in statements:
        print(f"  [{s['engine']}] {s.get('title')!r}")
        for nv in s.get("namedValues") or []:
            if nv.get("name"):
                print(f"      {nv['name']} = {_fmt_value(nv.get('value'))}")
        if s.get("errors"):
            print(f"      ERRORS: {s['errors']}")


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE_VERSION_URL = ("https://raw.githubusercontent.com/calctree/calctree-skills/"
                      "main/skills/calctree/VERSION")
DOWNLOAD_URL = ("https://github.com/calctree/calctree-skills/releases/latest/"
                "download/calctree.zip")


def local_version() -> str | None:
    try:
        with open(os.path.join(SKILL_DIR, "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def remote_version(timeout: float = 5) -> str | None:
    """The version on main, or None if the fetch fails. Many sandboxes allowlist only
    calctree.com hosts, so a failure here is normal and never worth retrying."""
    try:
        with urllib.request.urlopen(REMOTE_VERSION_URL, timeout=timeout) as res:
            return res.read(64).decode("utf-8", "replace").strip() or None
    except Exception:
        return None


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


USAGE = """usage: python3 calctree_api.py <command> [args]

  pages       <workspaceId>
  context     <workspaceId> <pageId>
  execute     <workspaceId> <pageId> [name=value ...]   run a page with custom inputs
  create      <workspaceId> <title> [parentId]
  insert      <workspaceId> <pageId> <file.mdx|->
  titles      <workspaceId> <pageId> <file.mdx|->
  build       <workspaceId> <title> <file.mdx|->     create + insert + read back
  upload-csv  <workspaceId> <pageId> <file.csv>      upload a CSV dataset
  reference   <workspaceId> <targetPageId> <sourcePageId> [alias]
  audit       <workspaceId> <pageId>... | -   report statements left "Untitled Statement"
  templates   <workspaceId> [keyword ...]            list templates (own + built-in)
  page-templates <workspaceId> <pageId>             templates saved from a page
  pdf         <workspaceId> <pageId> [title] [fileName]  generate PDF report
  delete      <workspaceId> <pageId>                 soft delete
  version                                            local and latest skill version

Block edits (read the page as blocks, then edit one block by id):
  blocks        <workspaceId> <pageId> [--json]      id, type, fingerprint, MDX per block
  edit          <workspaceId> <pageId> <ops.json|->  editPageBlocks with a JSON list of ops
  replace-block <workspaceId> <pageId> <blockId> <file.mdx|->
  replace-text  <workspaceId> <pageId> <blockId> <original> <replacement>
  delete-block  <workspaceId> <pageId> <blockId>
  move-block    <workspaceId> <pageId> <blockId> <before|after|inside-start|inside-end> <anchorBlockId>
  insert-block  <workspaceId> <pageId> <start|end> <file.mdx|->
  insert-block  <workspaceId> <pageId> <before|after|inside-start|inside-end> <anchorBlockId> <file.mdx|->

Each block edit reads the page first and sends the fingerprints it read.

'-' reads the MDX (or ops JSON) from stdin. Requires CALCTREE_API_KEY (except version).
CALCTREE_GRAPH_URL and CALCTREE_APP_URL point it at another stack; the GraphQL URL
in use is printed to stderr."""


def _print_blocks(read: dict, mark: dict[str, str] | None = None) -> None:
    for i, b in enumerate(read["blocks"]):
        tag = (mark or {}).get(b.get("id") or "", "")
        print(f"[{i}] {b.get('id') or '(no id: cannot be edited by id)'}  {b['type']}  "
              f"fp={b['fingerprint']}{('  ' + tag) if tag else ''}")
        if b.get("mdx") is None:
            print("    UNREADABLE (mdx null): never write it back; move or delete it by id")
        else:
            for line in b["mdx"].splitlines() or [""]:
                print(f"    | {line}")
    print(f"{len(read['blocks'])} block(s)")
    for w in read["warnings"]:
        print(f"WARNING: {w}")


def _expected_statements(operations: list[dict]) -> int:
    """Named calculation blocks plus page references: each should create statements."""
    n = 0
    for op in operations:
        body = op[_op_kind(op)]
        mdx = _strip_code(body.get("content") or body.get("newMdx") or "")
        n += len(parse_mdx_blocks(mdx)) + len(_PAGE_REFERENCE_RE.findall(mdx))
    return n


def _run_edit(workspace_id: str, page_id: str, operations: list[dict],
              read: dict) -> int:
    try:
        r = edit_page_blocks(workspace_id, page_id, operations, read)
    except BlockEditError as e:
        print(f"error: {e}", file=sys.stderr)
        print(f"code={e.code} outcome={e.outcome} retried={e.retried} "
              f"operationIndex={e.operation_index} statementsCreated={e.statements_created}",
              file=sys.stderr)
        if e.block_ids:
            print(f"minted ids: present={e.present_ids} absent={e.absent_ids} "
                  f"not checked={e.unchecked_ids}", file=sys.stderr)
        elif e.outcome == "unknown":
            where = ("the page below" if e.blocks is not None else
                     "the page (it could not be read again here; read it yourself first)")
            print(f"minted ids: none were returned, so the outcome cannot be told from "
                  f"ids. Check the targets in {where} before sending anything again.",
                  file=sys.stderr)
        if e.blocks is not None:
            print("page as read after the failure:", file=sys.stderr)
            before = _by_id(read)
            mark = {}
            for b in e.blocks["blocks"]:
                old = (before.get(b.get("id") or "") or [None])[0]
                if b.get("id") and old is None:
                    mark[b["id"]] = "(new)"
                elif old is not None and old["fingerprint"] != b["fingerprint"]:
                    mark[b["id"]] = ("(changed: mdx same, so a comment or a prop)"
                                     if old.get("mdx") == b.get("mdx") else "(changed)")
            stdout, sys.stdout = sys.stdout, sys.stderr
            try:
                _print_blocks(e.blocks, mark)
            finally:
                sys.stdout = stdout
        return 1
    print(f"blockIds={r['blockIds']} statementsCreated={r['statementsCreated']} "
          f"statementsDeleted={r['statementsDeleted']} retried={r['retried']}")
    for w in r.get("warnings") or []:
        print(f"WARNING: {w}", file=sys.stderr)
    expected = _expected_statements(operations)
    if expected and r["statementsCreated"] == 0:
        print(f"WARNING: the edit WAS applied (blockIds above), but the MDX holds "
              f"{expected} named calculation block(s) or page reference(s) and no "
              "statement was created: the page will not compute. Do not resend the "
              "edit; fix those blocks by id.", file=sys.stderr)
        return 1
    return 0


def _read_mdx(path: str) -> str:
    return sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd, args = argv[1], argv[2:]
    if cmd != "version":
        print(f"graph: {GRAPH_URL}", file=sys.stderr)
    try:
        if cmd == "pages":
            for p in list_workspace_pages(args[0]):
                print(f"  {p['id']}  {p['title']!r}")
        elif cmd == "context":
            ctx = get_page_context(args[0], args[1])
            print(f"page: {(ctx.get('page') or {}).get('title')!r}")
            print(f"{len(ctx['statements'])} statement(s)")
            _print_statements(ctx["statements"])
        elif cmd == "execute":
            scope = []
            for pair in args[2:]:
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    scope.append({"name": k, "value": v})
            r = simple_calculate(args[0], args[1], scope)
            print(f"calculationId: {r['calculationId']}")
            print(f"{len(r['statements'])} statement(s)")
            _print_statements(r["statements"])
        elif cmd == "create":
            page = create_page_in_tree(args[0], args[1], args[2] if len(args) > 2 else None)
            print(f"{page['id']}\n{page_url(args[0], page['id'])}")
        elif cmd == "insert":
            r = insert_mdx_content(args[0], args[1], _read_mdx(args[2]))
            print(f"insertedCount={r['insertedCount']} statementsCreated={r['statementsCreated']}")
            for w in r.get("warnings") or []:
                print(f"WARNING: {w}", file=sys.stderr)
            if r.get("warnings"):
                return 1
            if r["statementsCreated"] == 0 and r["insertedCount"] > 0:
                print("WARNING: nodes inserted but no statements created", file=sys.stderr)
                return 1
        elif cmd == "titles":
            r = apply_mdx_statement_titles(args[0], args[1], _read_mdx(args[2]))
            print(f"titled={r['titled']} unmatched={r['unmatched']} "
                  f"untitledLeft={r['untitledLeft']} verified={r['verified']} attempts={r['attempts']}")
            if not r["verified"]:
                return 1
        elif cmd == "build":
            r = build_page(args[0], args[1], _read_mdx(args[2]))
            print(f"page {r['page']['id']}")
            print(f"  insertMDXContent: {r['inserted']['insertedCount']} nodes, "
                  f"{r['inserted']['statementsCreated']} statements")
            _print_statements(r["statements"])
            print(r["url"])
        elif cmd == "upload-csv":
            csv_data = open(args[2], encoding="utf-8").read()
            fid = upload_csv_dataset(args[0], args[1], os.path.basename(args[2]), csv_data)
            if fid:
                print(f"uploaded: fileId={fid}")
                print("wait at least 60s before inserting MDX that uses VLOOKUP against this dataset")
            else:
                print("upload failed: no presigned URL returned", file=sys.stderr)
                return 1
        elif cmd == "reference":
            r = reference_page_via_api(args[0], args[1], args[2],
                                       args[3] if len(args) > 3 else None)
            print(f"alias={r['alias']} values={r['count']} statementId={r['statementId']}")
        elif cmd == "audit":
            ids = ([l.strip() for l in sys.stdin if l.strip()]
                   if args[1:] == ["-"] else args[1:])
            if not ids:
                print("audit needs page ids (or '-' to read them from stdin)", file=sys.stderr)
                return 2
            r = audit_untitled(args[0], ids)
            print(f"checked {r['checked']} page(s); {len(r['affected'])} carry untitled statements")
            for f in r["affected"]:
                print(f"  {f['untitled']}/{f['total']} untitled  {f['title']!r}\n    {f['url']}")
            return 1 if r["affected"] else 0
        elif cmd == "templates":
            for t in list_templates(args[0], args[1:]):
                kind = "builtin" if not t.get("workspace") else "workspace"
                pub = "published" if t.get("latestVersionId") else "NEVER PUBLISHED"
                print(f"  {t['id']}  {t['name']!r}  [{kind}, {pub}]")
        elif cmd == "page-templates":
            for t in page_templates(args[0], args[1]):
                v = t.get("latestVersion")
                print(f"  {t['templateId']}  {t['name']!r}  "
                      f"latestVersion={v if v is not None else 'NEVER PUBLISHED'}")
        elif cmd == "pdf":
            title = args[2] if len(args) > 2 else "Report"
            fname = args[3] if len(args) > 3 else "report"
            print(f"creating PDF for page {args[1]}...")
            r = create_pdf_report(args[0], [args[1]], title, fname)
            print(f"ready ({r['fileSize']} bytes)")
            print(r["signedUrl"])
        elif cmd == "delete":
            delete_page(args[0], args[1])
            print("deleted (soft)")
        elif cmd == "blocks":
            read = page_blocks(args[0], args[1])
            if "--json" in args[2:]:
                print(json.dumps(read, indent=2))
            else:
                print(f"page {args[1]}  {page_url(args[0], args[1])}")
                _print_blocks(read)
        elif cmd == "edit":
            src = sys.stdin.read() if args[2] == "-" else open(args[2], encoding="utf-8").read()
            ops = json.loads(src)
            if isinstance(ops, dict):
                ops = ops.get("operations", [ops] if len(ops) == 1 else None)
            if not isinstance(ops, list):
                print("ops JSON must be a list of operations", file=sys.stderr)
                return 2
            return _run_edit(args[0], args[1], ops, page_blocks(args[0], args[1]))
        elif cmd == "replace-block":
            ws, pid, bid = args[0], args[1], args[2]
            mdx = _read_mdx(args[3])
            return _run_edit(ws, pid, [{"replaceBlock": {"blockId": bid, "newMdx": mdx}}],
                             page_blocks(ws, pid))
        elif cmd == "replace-text":
            ws, pid, bid, original, replacement = args[:5]
            return _run_edit(ws, pid, [{"replaceText": {
                "blockId": bid, "original": original, "replacement": replacement}}],
                page_blocks(ws, pid))
        elif cmd == "delete-block":
            ws, pid, bid = args[:3]
            return _run_edit(ws, pid, [{"deleteBlock": {"blockId": bid}}],
                             page_blocks(ws, pid))
        elif cmd == "move-block":
            ws, pid, bid, position, anchor = args[:5]
            return _run_edit(ws, pid, [{"moveBlock": {
                "blockId": bid, "position": position, "anchorBlockId": anchor}}],
                page_blocks(ws, pid))
        elif cmd == "insert-block":
            ws, pid, position = args[:3]
            if position in ("start", "end"):
                anchor, src = None, args[3]
            else:
                anchor, src = args[3], args[4]
            body = {"position": position, "content": _read_mdx(src)}
            if anchor:
                body["anchorBlockId"] = anchor
            return _run_edit(ws, pid, [{"insertContent": body}],
                             page_blocks(ws, pid))
        elif cmd == "version":
            local, remote = local_version(), remote_version()
            print(f"local:  {local or 'unknown'}")
            print(f"latest: {remote or 'unavailable (fetch failed or blocked)'}")
            if local and remote and _version_tuple(remote) > _version_tuple(local):
                print(f"update available: {DOWNLOAD_URL}")
                print("Claude Code: /plugin marketplace update calctree")
        else:
            print(USAGE)
            return 2
    except IndexError:
        print(USAGE)
        return 2
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except CalcTreeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
