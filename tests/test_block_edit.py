"""Unit tests for the block read and edit in skills/calctree/scripts/calctree_api.py.

Standard library only: `python3 -m unittest discover -s tests -v`. No network: every
test stubs `gql` (or `urllib.request.urlopen` for the transport layer).
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skills", "calctree", "scripts"))

import calctree_api as ct  # noqa: E402

WS, PAGE = "ws1", "page1"


def blk(id_, mdx, fp=None, type_="p"):
    return {"id": id_, "type": type_, "mdx": mdx, "fingerprint": fp or f"fp-{id_}"}


def read_of(*blocks, warnings=()):
    return {"blocks": list(blocks), "warnings": list(warnings)}


def refusal(code, **ext):
    return ct._graphql_error([{"message": f"refused: {code}",
                               "extensions": {"code": code, **ext}}])


class FakeGraph:
    """Scripted answers for pageBlocks and editPageBlocks, in call order. An answer
    that is an exception is raised; anything else is returned as `data`."""

    def __init__(self, reads=(), edits=()):
        self.reads, self.edits = list(reads), list(edits)
        self.edit_calls: list[list[dict]] = []
        self.read_calls = 0

    def __call__(self, query, variables, timeout=None):
        if "editPageBlocks" in query:
            self.edit_calls.append(json.loads(json.dumps(variables["operations"])))
            answer = self.edits.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return {"editPageBlocks": answer}
        if "pageBlocks" in query:
            self.read_calls += 1
            answer = self.reads.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return {"pageBlocks": answer}
        raise AssertionError(f"unexpected query: {query[:60]}")


OK = {"blockIds": [], "statementsCreated": 0, "statementsDeleted": 0, "warnings": []}


class Base(unittest.TestCase):
    def run_edit(self, graph, ops, read):
        with mock.patch.object(ct, "gql", graph):
            return ct.edit_page_blocks(WS, PAGE, ops, read)

    def edit_fails(self, graph, ops, read) -> ct.BlockEditError:
        with mock.patch.object(ct, "gql", graph):
            with self.assertRaises(ct.BlockEditError) as cm:
                ct.edit_page_blocks(WS, PAGE, ops, read)
        return cm.exception


class SendsWhatWasRead(Base):
    def test_fingerprint_from_the_read_is_sent_unchanged(self):
        read = read_of(blk("a", "One"), blk("b", "Two", fp="abc123"))
        g = FakeGraph(edits=[OK])
        r = self.run_edit(g, [{"replaceText": {"blockId": "b", "original": "Two",
                                               "replacement": "2"}}], read)
        self.assertEqual(g.edit_calls[0][0]["replaceText"]["fingerprint"], "abc123")
        self.assertFalse(r["retried"])
        self.assertEqual(g.read_calls, 0)

    def test_a_fingerprint_the_caller_set_is_kept(self):
        read = read_of(blk("b", "Two", fp="new"))
        g = FakeGraph(edits=[OK])
        self.run_edit(g, [{"deleteBlock": {"blockId": "b", "fingerprint": "old"}}], read)
        self.assertEqual(g.edit_calls[0][0]["deleteBlock"]["fingerprint"], "old")

    def test_anchor_fingerprint_is_filled(self):
        read = read_of(blk("a", "One", fp="fa"), blk("b", "Two", fp="fb"))
        g = FakeGraph(edits=[OK])
        self.run_edit(g, [{"moveBlock": {"blockId": "a", "position": "after",
                                         "anchorBlockId": "b"}}], read)
        sent = g.edit_calls[0][0]["moveBlock"]
        self.assertEqual((sent["fingerprint"], sent["anchorFingerprint"]), ("fa", "fb"))

    def test_null_mdx_is_never_written_back(self):
        read = read_of(blk("img", None, type_="img"))
        g = FakeGraph()
        for op in ({"replaceBlock": {"blockId": "x", "newMdx": read["blocks"][0]["mdx"]}},
                   {"insertContent": {"position": "end",
                                      "content": read["blocks"][0]["mdx"]}}):
            with mock.patch.object(ct, "gql", g):
                with self.assertRaises(ValueError):
                    ct.edit_page_blocks(WS, PAGE, [op], read)
        self.assertEqual(g.edit_calls, [])

    def test_replace_block_refuses_an_unreadable_target(self):
        read = read_of(blk("img", None, type_="img"))
        g = FakeGraph()
        with mock.patch.object(ct, "gql", g):
            with self.assertRaisesRegex(ValueError, "unreadable"):
                ct.replace_block(WS, PAGE, "img", "New text", read)
            # The generic path enforces it too, fingerprint given or not.
            for body in ({"blockId": "img", "newMdx": "New"},
                         {"blockId": "img", "newMdx": "New", "fingerprint": "fp-img"}):
                with self.assertRaisesRegex(ValueError, "unreadable"):
                    ct.edit_page_blocks(WS, PAGE, [{"replaceBlock": body}], read)
        self.assertEqual(g.edit_calls, [])

    def test_replace_block_with_no_read_is_refused(self):
        g = FakeGraph()
        with mock.patch.object(ct, "gql", g):
            with self.assertRaisesRegex(ValueError, "pass the read"):
                ct.edit_page_blocks(WS, PAGE, [{"replaceBlock": {
                    "blockId": "img", "newMdx": "New", "fingerprint": "fp"}}], None)
        self.assertEqual(g.edit_calls, [])

    def test_an_op_with_no_fingerprint_is_never_sent(self):
        g = FakeGraph()
        cases = [
            # target not among the top-level blocks read (inside columns, or gone)
            ([{"replaceText": {"blockId": "nested", "original": "a", "replacement": "b"}}],
             read_of(blk("a", "A"))),
            # anchor not in the read
            ([{"insertContent": {"position": "after", "anchorBlockId": "nested",
                                 "content": "X"}}], read_of(blk("a", "A"))),
            # an id twice in the read
            ([{"deleteBlock": {"blockId": "a"}}], read_of(blk("a", "A"), blk("a", "A2"))),
            # no read and no fingerprint
            ([{"deleteBlock": {"blockId": "a"}}], None),
        ]
        with mock.patch.object(ct, "gql", g):
            for ops, read in cases:
                with self.assertRaisesRegex(ValueError, "fingerprint"):
                    ct.edit_page_blocks(WS, PAGE, ops, read)
        self.assertEqual(g.edit_calls, [])

    def test_an_insert_at_start_or_end_needs_no_fingerprint(self):
        g = FakeGraph(edits=[OK])
        self.run_edit(g, [{"insertContent": {"position": "end", "content": "X"}}], None)
        self.assertEqual(len(g.edit_calls), 1)

    def test_an_op_must_set_exactly_one_kind(self):
        with self.assertRaises(ValueError):
            ct._validate_ops([{"deleteBlock": {"blockId": "a"},
                               "replaceText": {"blockId": "a"}}])


class Conflict(Base):
    """AC3: every branch of the CONFLICT rule, and the cap of one retry."""

    def test_replace_text_unchanged_mdx_retries_once_with_fresh_fingerprints(self):
        read = read_of(blk("a", "Span 8 m", fp="f1"), blk("b", "Other", fp="fb"))
        fresh = read_of(blk("a", "Span 8 m", fp="f2"), blk("b", "Other", fp="fb"))
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT", statementsCreated=0), OK])
        r = self.run_edit(g, [{"replaceText": {"blockId": "a", "original": "8 m",
                                               "replacement": "9 m"}}], read)
        self.assertTrue(r["retried"])
        self.assertEqual(g.read_calls, 1)
        self.assertEqual([c[0]["replaceText"]["fingerprint"] for c in g.edit_calls],
                         ["f1", "f2"])

    def test_insert_content_unchanged_anchor_retries_once(self):
        read = read_of(blk("a", "Heading", fp="f1"))
        fresh = read_of(blk("a", "Heading", fp="f2"))
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT", statementsCreated=0),
                                            {**OK, "blockIds": ["n1"]}])
        r = self.run_edit(g, [{"insertContent": {"position": "after", "anchorBlockId": "a",
                                                 "content": "New paragraph"}}], read)
        self.assertTrue(r["retried"])
        self.assertEqual(g.edit_calls[1][0]["insertContent"]["anchorFingerprint"], "f2")

    def test_move_block_unchanged_target_and_anchor_retries_once(self):
        read = read_of(blk("a", "A", fp="fa"), blk("b", "B", fp="fb"))
        fresh = read_of(blk("a", "A", fp="fa2"), blk("b", "B", fp="fb2"))
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT", statementsCreated=0), OK])
        self.run_edit(g, [{"moveBlock": {"blockId": "a", "position": "after",
                                         "anchorBlockId": "b"}}], read)
        sent = g.edit_calls[1][0]["moveBlock"]
        self.assertEqual((sent["fingerprint"], sent["anchorFingerprint"]), ("fa2", "fb2"))

    def _no_retry(self, ops, read, fresh, **ext):
        ext.setdefault("statementsCreated", 0)
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT", **ext)])
        e = self.edit_fails(g, ops, read)
        self.assertEqual(len(g.edit_calls), 1, "must not retry")
        self.assertEqual(g.read_calls, 1, "must always re-read")
        self.assertEqual(e.code, "CONFLICT")
        self.assertEqual(e.blocks, fresh)
        self.assertFalse(e.retried)
        return e

    def test_replace_block_is_never_retried(self):
        read = read_of(blk("a", "Old", fp="f1"))
        fresh = read_of(blk("a", "Old", fp="f2"))  # same mdx: a comment was added
        e = self._no_retry([{"replaceBlock": {"blockId": "a", "newMdx": "New"}}],
                           read, fresh)
        self.assertIn("never retried", str(e))

    def test_delete_block_is_never_retried(self):
        read = read_of(blk("a", "Old", fp="f1"))
        fresh = read_of(blk("a", "Old", fp="f2"))
        self._no_retry([{"deleteBlock": {"blockId": "a"}}], read, fresh)

    def test_a_mixed_batch_is_never_retried(self):
        read = read_of(blk("a", "A", fp="fa"), blk("b", "B", fp="fb"))
        fresh = read_of(blk("a", "A", fp="fa2"), blk("b", "B", fp="fb"))
        self._no_retry([{"replaceText": {"blockId": "a", "original": "A", "replacement": "Z"}},
                        {"deleteBlock": {"blockId": "b"}}], read, fresh)

    def test_statements_created_blocks_the_retry(self):
        read = read_of(blk("a", "A", fp="f1"))
        fresh = read_of(blk("a", "A", fp="f2"))
        self._no_retry([{"insertContent": {"position": "after", "anchorBlockId": "a",
                                           "content": "x"}}], read, fresh,
                       statementsCreated=1)

    def test_missing_statements_created_blocks_the_retry(self):
        read = read_of(blk("a", "A", fp="f1"))
        fresh = read_of(blk("a", "A", fp="f2"))
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT")])
        self.edit_fails(g, [{"replaceText": {"blockId": "a", "original": "A",
                                             "replacement": "Z"}}], read)
        self.assertEqual(len(g.edit_calls), 1)

    def test_changed_target_mdx_blocks_the_retry(self):
        read = read_of(blk("a", "Span 8 m", fp="f1"))
        fresh = read_of(blk("a", "Span 10 m", fp="f2"))
        self._no_retry([{"replaceText": {"blockId": "a", "original": "8 m",
                                         "replacement": "9 m"}}], read, fresh)

    def test_changed_anchor_mdx_blocks_the_retry(self):
        read = read_of(blk("a", "A", fp="fa"), blk("b", "B", fp="fb"))
        fresh = read_of(blk("a", "A", fp="fa"), blk("b", "B edited", fp="fb2"))
        self._no_retry([{"moveBlock": {"blockId": "a", "position": "after",
                                       "anchorBlockId": "b"}}], read, fresh)

    def test_null_mdx_never_counts_as_unchanged(self):
        read = read_of(blk("a", None, fp="f1", type_="img"), blk("b", "B", fp="fb"))
        fresh = read_of(blk("a", None, fp="f2", type_="img"), blk("b", "B", fp="fb"))
        self._no_retry([{"moveBlock": {"blockId": "a", "position": "after",
                                       "anchorBlockId": "b"}}], read, fresh)

    def test_target_gone_from_the_fresh_read_blocks_the_retry(self):
        read = read_of(blk("a", "A", fp="f1"))
        fresh = read_of(blk("z", "Z"))
        self._no_retry([{"replaceText": {"blockId": "a", "original": "A",
                                         "replacement": "B"}}], read, fresh)

    def test_a_fingerprint_not_from_the_read_blocks_the_retry(self):
        read = read_of(blk("a", "A", fp="f-read"))
        fresh = read_of(blk("a", "A", fp="f-fresh"))
        self._no_retry([{"replaceText": {"blockId": "a", "original": "A", "replacement": "B",
                                         "fingerprint": "f-older"}}], read, fresh)

    def test_without_a_read_there_is_no_retry(self):
        fresh = read_of(blk("a", "A", fp="f2"))
        g = FakeGraph(reads=[fresh], edits=[refusal("CONFLICT", statementsCreated=0)])
        e = self.edit_fails(g, [{"replaceText": {"blockId": "a", "original": "A",
                                                 "replacement": "B", "fingerprint": "f1"}}],
                            None)
        self.assertEqual(len(g.edit_calls), 1)
        self.assertEqual(e.blocks, fresh)

    def test_never_a_second_retry(self):
        read = read_of(blk("a", "A", fp="f1"))
        fresh1 = read_of(blk("a", "A", fp="f2"))
        fresh2 = read_of(blk("a", "A", fp="f3"))
        g = FakeGraph(reads=[fresh1, fresh2],
                      edits=[refusal("CONFLICT", statementsCreated=0),
                             refusal("CONFLICT", statementsCreated=0)])
        e = self.edit_fails(g, [{"replaceText": {"blockId": "a", "original": "A",
                                                 "replacement": "B"}}], read)
        self.assertEqual(len(g.edit_calls), 2)
        self.assertEqual(g.read_calls, 2)
        self.assertTrue(e.retried)
        self.assertEqual(e.blocks, fresh2)

    def test_a_failed_reread_after_conflict_is_reported(self):
        read = read_of(blk("a", "A", fp="f1"))
        g = FakeGraph(reads=[ct.TransportError("timed out")],
                      edits=[refusal("CONFLICT", statementsCreated=0)])
        e = self.edit_fails(g, [{"replaceText": {"blockId": "a", "original": "A",
                                                 "replacement": "B"}}], read)
        self.assertEqual(len(g.edit_calls), 1)
        self.assertIsNone(e.blocks)
        self.assertIn("timed out", e.reread_error)

    def test_a_conflict_reread_without_fingerprints_is_never_retried(self):
        read = read_of(blk("a", "Span 8 m", fp="f1"))
        ops = [{"replaceText": {"blockId": "a", "original": "8 m", "replacement": "9 m"}}]
        for fp in (None, ""):
            g = FakeGraph(reads=[read_of({**blk("a", "Span 8 m"), "fingerprint": fp})],
                          edits=[refusal("CONFLICT", statementsCreated=0)])
            e = self.edit_fails(g, ops, read)
            self.assertEqual((e.code, e.outcome, e.retried), ("CONFLICT", "refused", False))
            self.assertIsNotNone(e.reread_error)
            self.assertEqual(len(g.edit_calls), 1)

    def test_write_failed_on_the_retry_is_not_written_again(self):
        read = read_of(blk("a", "A", fp="f1"))
        fresh = read_of(blk("a", "A", fp="f2"))
        after = read_of(blk("a", "A", fp="f2"), blk("n1", "x"))
        g = FakeGraph(reads=[fresh, after],
                      edits=[refusal("CONFLICT", statementsCreated=0),
                             refusal("WRITE_FAILED", statementsCreated=0, blockIds=["n1"])])
        e = self.edit_fails(g, [{"insertContent": {"position": "after", "anchorBlockId": "a",
                                                   "content": "x"}}], read)
        self.assertEqual(len(g.edit_calls), 2)
        self.assertEqual((e.code, e.outcome, e.retried), ("WRITE_FAILED", "unknown", True))
        self.assertEqual(e.present_ids, ["n1"])


class UnknownOutcome(Base):
    """AC4: WRITE_FAILED and transport failures re-read once and never write again."""
    OPS = [{"insertContent": {"position": "end", "content": "One\n\nTwo"}}]

    def test_write_failed_rereads_and_reports_minted_ids(self):
        read = read_of(blk("a", "A"))
        after = read_of(blk("a", "A"), blk("n1", "One"))
        g = FakeGraph(reads=[after], edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                                    blockIds=["n1", "n2"])])
        e = self.edit_fails(g, self.OPS, read)
        self.assertEqual(len(g.edit_calls), 1)
        self.assertEqual(g.read_calls, 1)
        self.assertEqual((e.code, e.outcome), ("WRITE_FAILED", "unknown"))
        self.assertEqual(e.block_ids, ["n1", "n2"])
        self.assertEqual(e.present_ids, ["n1"])
        # The edit is all or nothing: n1 is there, so it applied, and n2 is nested.
        self.assertEqual(e.absent_ids, [])
        self.assertEqual(e.unchecked_ids, ["n2"])
        self.assertEqual(e.blocks, after)

    def test_write_failed_with_no_minted_id_on_the_page_reports_absent(self):
        read = read_of(blk("a", "A"))
        g = FakeGraph(reads=[read], edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                                   blockIds=["n1", "n2"])])
        e = self.edit_fails(g, self.OPS, read)
        self.assertEqual((e.present_ids, e.absent_ids, e.unchecked_ids),
                         ([], ["n1", "n2"], []))

    def test_an_insert_beside_a_nested_anchor_never_reports_absent(self):
        read = read_of(blk("a", "A"))
        ops = [{"insertContent": {"position": "after", "anchorBlockId": "colchild",
                                  "anchorFingerprint": "fp-colchild", "content": "X"}}]
        g = FakeGraph(reads=[read], edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                                   blockIds=["n1"])])
        e = self.edit_fails(g, ops, read)
        self.assertEqual((e.present_ids, e.absent_ids, e.unchecked_ids), ([], [], ["n1"]))

    def test_an_answer_with_no_result_is_an_unknown_outcome(self):
        read = read_of(blk("a", "A"))
        ops = [{"deleteBlock": {"blockId": "a"}}]
        for answer in (None, ct.CalcTreeError("GraphQL response carried no data"),
                       ct.CalcTreeError("HTTP 400 from the GraphQL endpoint: bad")):
            g = FakeGraph(reads=[read], edits=[answer])
            e = self.edit_fails(g, ops, read)
            self.assertEqual((e.code, e.outcome), ("UNKNOWN", "unknown"))
            self.assertEqual((len(g.edit_calls), g.read_calls), (1, 1))

    def test_a_timeout_rereads_once_and_does_not_write_again(self):
        read = read_of(blk("a", "A"))
        after = read_of(blk("a", "A"), blk("n1", "One"))
        g = FakeGraph(reads=[after], edits=[ct.TransportError("timed out")])
        e = self.edit_fails(g, self.OPS, read)
        self.assertEqual(len(g.edit_calls), 1)
        self.assertEqual(g.read_calls, 1)
        self.assertEqual((e.code, e.outcome), (ct.TRANSPORT, "unknown"))
        self.assertEqual(e.blocks, after)

    def test_a_reread_with_null_data_is_unknown_and_not_checked(self):
        read = read_of(blk("a", "A"))
        g = FakeGraph(edits=[refusal("WRITE_FAILED", statementsCreated=0, blockIds=["n1"])])

        def gql(query, variables, timeout=None):  # {"data": null} on the re-read
            return None if "pageBlocks" in query and "edit" not in query else g(
                query, variables)
        with mock.patch.object(ct, "gql", gql):
            with self.assertRaises(ct.BlockEditError) as cm:
                ct.edit_page_blocks(WS, PAGE, self.OPS, read)
        e = cm.exception
        self.assertEqual((e.outcome, e.unchecked_ids, e.blocks), ("unknown", ["n1"], None))
        self.assertEqual(len(g.edit_calls), 1)

    def test_a_malformed_reread_never_reports_absent(self):
        read = read_of(blk("a", "A"))
        for bad in ({}, {"blocks": [None]}, {"blocks": ["x"]}, {"blocks": [{"id": 3}]},
                    {"blocks": [{"type": "p", "mdx": "X", "fingerprint": "f"}]},
                    {"blocks": [{"id": "n1", "type": "p", "mdx": "X", "fingerprint": None}]},
                    {"blocks": [{"id": "n1", "type": "p", "mdx": "X", "fingerprint": ""}]},
                    {"blocks": [{"id": "n1", "type": "p", "fingerprint": "f"}]},
                    {"blocks": [{"id": "n1", "type": None, "mdx": "X", "fingerprint": "f"}]}):
            g = FakeGraph(reads=[bad], edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                                      blockIds=["n1"])])
            e = self.edit_fails(g, self.OPS, read)
            self.assertEqual((e.outcome, e.absent_ids, e.unchecked_ids),
                             ("unknown", [], ["n1"]), bad)

    def test_a_timeout_then_a_failed_reread_is_unknown_and_not_checked(self):
        read = read_of(blk("a", "A"))
        g = FakeGraph(reads=[ct.TransportError("timed out again")],
                      edits=[ct.TransportError("timed out")])
        e = self.edit_fails(g, self.OPS, read)
        self.assertEqual(len(g.edit_calls), 1)
        self.assertEqual(e.outcome, "unknown")
        self.assertIsNone(e.blocks)
        self.assertIn("not checked", str(e))
        self.assertEqual(e.absent_ids, [])

    def test_write_failed_then_a_failed_reread_marks_ids_not_checked(self):
        g = FakeGraph(reads=[ct.TransportError("down")],
                      edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                     blockIds=["n1"])])
        e = self.edit_fails(g, self.OPS, read_of(blk("a", "A")))
        self.assertEqual(e.unchecked_ids, ["n1"])
        self.assertEqual((e.present_ids, e.absent_ids), ([], []))

    def test_an_insert_inside_a_container_never_reports_absent(self):
        read = read_of(blk("cols", "<Columns/>"))
        g = FakeGraph(reads=[read], edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                                   blockIds=["n1"])])
        e = self.edit_fails(g, [{"insertContent": {"position": "inside-end",
                                                   "anchorBlockId": "cols",
                                                   "content": "x"}}], read)
        self.assertEqual((e.absent_ids, e.unchecked_ids), ([], ["n1"]))

    def test_a_move_inside_a_container_never_reports_absent(self):
        # a moves into cols, then the insert lands beside a: nested, though both
        # references were top-level blocks of the read.
        read = read_of(blk("a", "A"), blk("cols", "<Columns/>"))
        ops = [{"moveBlock": {"blockId": "a", "position": "inside-end",
                              "anchorBlockId": "cols"}},
               {"insertContent": {"position": "after", "anchorBlockId": "a",
                                  "content": "X"}}]
        g = FakeGraph(reads=[read_of(blk("cols", "<Columns/>"))],
                      edits=[refusal("WRITE_FAILED", statementsCreated=0,
                                     blockIds=["n1"])])
        e = self.edit_fails(g, ops, read)
        self.assertEqual((e.present_ids, e.absent_ids, e.unchecked_ids), ([], [], ["n1"]))

    def test_an_incomplete_result_is_an_unknown_outcome(self):
        read = read_of(blk("a", "A"))
        ops = [{"deleteBlock": {"blockId": "a"}}]
        for answer in ({}, {"blockIds": None, "statementsCreated": 0,
                            "statementsDeleted": 0},
                       {"blockIds": [], "statementsCreated": None, "statementsDeleted": 0}):
            g = FakeGraph(reads=[read], edits=[answer])
            e = self.edit_fails(g, ops, read)
            self.assertEqual((e.code, e.outcome), ("UNKNOWN", "unknown"), answer)
            self.assertEqual((len(g.edit_calls), g.read_calls), (1, 1))

    def test_an_error_with_no_edit_code_is_an_unknown_outcome(self):
        g = FakeGraph(reads=[read_of(blk("a", "A"))],
                      edits=[ct._graphql_error([{"message": "Unexpected error."}])])
        e = self.edit_fails(g, self.OPS, read_of(blk("a", "A")))
        self.assertEqual(e.outcome, "unknown")
        self.assertEqual(len(g.edit_calls), 1)
        self.assertIn("CALCTREE_API_KEY", str(e))


class Refused(Base):
    def test_codes_refused_before_write_are_raised_without_a_reread(self):
        for code in ("NOT_FOUND", "BLOCK_NOT_FOUND", "BLOCK_AMBIGUOUS"):
            g = FakeGraph(edits=[refusal(code, statementsCreated=0)])
            e = self.edit_fails(g, [{"deleteBlock": {"blockId": "a"}}], read_of(blk("a", "A"), blk("b", "B")))
            self.assertEqual((e.code, e.outcome), (code, "refused"))
            self.assertEqual(g.read_calls, 0)
            self.assertEqual(len(g.edit_calls), 1)

    def test_invalid_operation_carries_its_index(self):
        g = FakeGraph(edits=[refusal("INVALID_OPERATION", operationIndex=1,
                                     statementsCreated=2)])
        e = self.edit_fails(g, [{"deleteBlock": {"blockId": "a"}},
                                {"deleteBlock": {"blockId": "b"}}], read_of(blk("a", "A"), blk("b", "B")))
        self.assertEqual((e.operation_index, e.statements_created), (1, 2))

    def test_a_schema_validation_error_is_refused_not_unknown(self):
        g = FakeGraph(edits=[ct._graphql_error([{
            "message": "Unknown argument", "extensions": {"code": "GRAPHQL_VALIDATION_FAILED"}}])])
        e = self.edit_fails(g, [{"deleteBlock": {"blockId": "a"}}], read_of(blk("a", "A"), blk("b", "B")))
        self.assertEqual(e.outcome, "refused")
        self.assertEqual(g.read_calls, 0)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, body: bytes):
    return urllib.error.HTTPError("http://x/graphql", code, "err", {}, io.BytesIO(body))


class Transport(unittest.TestCase):
    """gql() keeps extensions and classifies failures that leave a write unknown."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"CALCTREE_API_KEY": "k"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def call(self, side_effect):
        with mock.patch("urllib.request.urlopen", side_effect=side_effect):
            return ct.gql("query { x }", {})

    def test_extensions_are_kept(self):
        body = json.dumps({"errors": [{"message": "stale", "extensions": {
            "code": "CONFLICT", "statementsCreated": 0}}]}).encode()
        with self.assertRaises(ct.GraphQLError) as cm:
            self.call([FakeResponse(body)])
        self.assertEqual(cm.exception.code, "CONFLICT")
        self.assertEqual(cm.exception.extensions["statementsCreated"], 0)

    def test_http_error_bodies_are_parsed(self):
        body = json.dumps({"errors": [{"message": "not confirmed", "extensions": {
            "code": "WRITE_FAILED", "blockIds": ["n1"], "statementsCreated": 0}}]}).encode()
        with self.assertRaises(ct.GraphQLError) as cm:
            self.call(http_error(500, body))
        self.assertEqual(cm.exception.code, "WRITE_FAILED")
        self.assertEqual(cm.exception.extensions["blockIds"], ["n1"])
        self.assertEqual(cm.exception.http_status, 500)

    def test_a_5xx_without_graphql_errors_is_a_transport_failure(self):
        with self.assertRaises(ct.TransportError):
            self.call(http_error(502, b"<html>Bad gateway</html>"))

    def test_a_json_body_that_is_not_an_object_is_a_transport_failure(self):
        for body in (b"null", b"[]", b'"ok"'):
            with self.assertRaises(ct.TransportError):
                self.call([FakeResponse(body)])

    def test_an_os_error_mid_response_is_a_transport_failure(self):
        # ssl.SSLError is an OSError that is not a ConnectionError; a plain OSError
        # stands in for it so the test does not need a working ssl module.
        with self.assertRaises(ct.TransportError):
            self.call(OSError("EOF occurred in violation of protocol"))

    def test_a_failure_reading_an_error_body_is_a_transport_failure(self):
        err = http_error(502, b"")
        err.read = mock.Mock(side_effect=socket.timeout("timed out"))
        with self.assertRaises(ct.TransportError):
            self.call(err)

    def test_an_error_with_a_null_message_is_still_a_graphql_error(self):
        body = json.dumps({"errors": [{"message": None,
                                       "extensions": {"code": "WRITE_FAILED"}}]}).encode()
        with self.assertRaises(ct.GraphQLError) as cm:
            self.call([FakeResponse(body)])
        self.assertEqual(cm.exception.code, "WRITE_FAILED")

    def test_errors_that_are_not_a_list_are_a_transport_failure(self):
        for errors in ({"message": "x"}, "boom", 3):
            body = json.dumps({"errors": errors}).encode()
            with self.assertRaises(ct.TransportError):
                self.call([FakeResponse(body)])
            with self.assertRaises(ct.TransportError):
                self.call(http_error(500, body))

    def test_a_malformed_error_after_an_edit_still_rereads_once(self):
        reread = json.dumps({"data": {"pageBlocks": read_of(blk("a", "A"))}}).encode()
        for bad in ({"errors": {"message": "x"}}, {"errors": [{"message": None}]}):
            urlopen = mock.Mock(side_effect=[FakeResponse(json.dumps(bad).encode()),
                                             FakeResponse(reread)])
            with mock.patch("urllib.request.urlopen", urlopen):
                with self.assertRaises(ct.BlockEditError) as cm:
                    ct.edit_page_blocks(WS, PAGE, [{"deleteBlock": {"blockId": "a"}}],
                                        read_of(blk("a", "A")))
            self.assertEqual(cm.exception.outcome, "unknown", bad)
            self.assertEqual(urlopen.call_count, 2)

    def test_a_4xx_without_graphql_errors_is_not_a_transport_failure(self):
        with self.assertRaises(ct.CalcTreeError) as cm:
            self.call(http_error(403, b"forbidden"))
        self.assertNotIsInstance(cm.exception, ct.TransportError)

    def test_timeout_and_url_errors_are_transport_failures(self):
        for exc in (socket.timeout("timed out"), TimeoutError("timed out"),
                    urllib.error.URLError("connection refused"),
                    ConnectionResetError("reset")):
            with self.assertRaises(ct.TransportError):
                self.call(exc)

    def test_a_body_that_is_not_json_is_a_transport_failure(self):
        with self.assertRaises(ct.TransportError):
            self.call([FakeResponse(b"<html>")])

    def test_the_bad_key_hint_is_kept(self):
        body = json.dumps({"errors": [{"message": "Unexpected error."}]}).encode()
        with self.assertRaises(ct.GraphQLError) as cm:
            self.call([FakeResponse(body)])
        self.assertIn("CALCTREE_API_KEY", str(cm.exception))

    def test_edit_over_a_real_timeout_rereads_once(self):
        after = {"pageBlocks": {"blocks": [blk("a", "A")], "warnings": []}}
        answers = [socket.timeout("timed out"), FakeResponse(json.dumps({"data": after}).encode())]
        with mock.patch("urllib.request.urlopen", side_effect=answers) as urlopen:
            with self.assertRaises(ct.BlockEditError) as cm:
                ct.edit_page_blocks(WS, PAGE, [{"deleteBlock": {
                    "blockId": "a", "fingerprint": "fp-a"}}])
        self.assertEqual(urlopen.call_count, 2)
        self.assertEqual(cm.exception.outcome, "unknown")
        self.assertEqual(cm.exception.blocks["blocks"][0]["id"], "a")


class Cli(unittest.TestCase):
    def cli(self, graph, *argv, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(ct, "gql", graph), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ct.main(["calctree_api.py", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_blocks_marks_unreadable_blocks_and_prints_warnings(self):
        g = FakeGraph(reads=[read_of(blk("a", "Hello"), blk("img", None, type_="img"),
                                     warnings=["block 2 (img) has no MDX"])])
        code, out, err = self.cli(g, "blocks", WS, PAGE)
        self.assertEqual(code, 0)
        self.assertIn("fp=fp-a", out)
        self.assertIn("UNREADABLE (mdx null)", out)
        self.assertIn("WARNING: block 2 (img) has no MDX", out)
        self.assertIn("graph: ", err)

    def test_replace_text_reads_first_and_sends_the_fingerprint(self):
        g = FakeGraph(reads=[read_of(blk("a", "Span 8 m", fp="fpa"))], edits=[OK])
        code, out, _ = self.cli(g, "replace-text", WS, PAGE, "a", "8 m", "9 m")
        self.assertEqual(code, 0)
        self.assertEqual(g.edit_calls[0], [{"replaceText": {
            "blockId": "a", "original": "8 m", "replacement": "9 m", "fingerprint": "fpa"}}])

    def test_replace_block_refuses_an_unreadable_block(self):
        g = FakeGraph(reads=[read_of(blk("img", None, type_="img"))])
        code, _, err = self.cli(g, "replace-block", WS, PAGE, "img", "-", stdin="New")
        self.assertEqual(code, 2)
        self.assertIn("unreadable", err)
        self.assertEqual(g.edit_calls, [])
        g = FakeGraph(reads=[read_of(blk("img", None, type_="img"))])
        code, _, err = self.cli(g, "edit", WS, PAGE, "-", stdin=json.dumps(
            [{"replaceBlock": {"blockId": "img", "newMdx": "New"}}]))
        self.assertEqual(code, 2)
        self.assertIn("unreadable", err)
        self.assertEqual(g.edit_calls, [])

    def test_edit_reads_ops_json_from_stdin(self):
        g = FakeGraph(reads=[read_of(blk("a", "A", fp="fpa"))], edits=[OK])
        ops = [{"deleteBlock": {"blockId": "a"}}]
        code, _, _ = self.cli(g, "edit", WS, PAGE, "-", stdin=json.dumps(ops))
        self.assertEqual(code, 0)
        self.assertEqual(g.edit_calls[0][0]["deleteBlock"]["fingerprint"], "fpa")

    def test_insert_block_at_end_has_no_anchor(self):
        g = FakeGraph(reads=[read_of(blk("a", "A"))], edits=[{**OK, "blockIds": ["n1"]}])
        code, out, _ = self.cli(g, "insert-block", WS, PAGE, "end", "-", stdin="Para")
        self.assertEqual(code, 0)
        self.assertEqual(g.edit_calls[0], [{"insertContent": {"position": "end",
                                                              "content": "Para"}}])
        self.assertIn("n1", out)

    def test_a_timeout_then_a_failed_reread_says_to_read_the_page_first(self):
        g = FakeGraph(reads=[read_of(blk("a", "A")), ct.TransportError("down")],
                      edits=[ct.TransportError("timed out")])
        code, _, err = self.cli(g, "delete-block", WS, PAGE, "a")
        self.assertEqual(code, 1)
        self.assertIn("outcome=unknown", err)
        self.assertIn("none were returned", err)
        self.assertIn("read it yourself first", err)
        self.assertEqual(len(g.edit_calls), 1)

    def test_an_op_with_null_inactive_kinds_prints_its_result(self):
        g = FakeGraph(reads=[read_of(blk("a", "Span 8 m"))], edits=[OK])
        ops = [{"insertContent": None, "replaceText": {
            "blockId": "a", "original": "8 m", "replacement": "9 m"}}]
        code, out, _ = self.cli(g, "edit", WS, PAGE, "-", stdin=json.dumps(ops))
        self.assertEqual(code, 0)
        self.assertIn("statementsCreated=0", out)

    def test_an_incomplete_result_exits_nonzero_without_a_crash(self):
        g = FakeGraph(reads=[read_of(blk("a", "A")), read_of(blk("a", "A"))], edits=[{}])
        code, _, err = self.cli(g, "delete-block", WS, PAGE, "a")
        self.assertEqual(code, 1)
        self.assertIn("outcome=unknown", err)

    def test_a_reference_that_creates_no_statement_fails(self):
        g = FakeGraph(reads=[read_of(blk("a", "A"))], edits=[{
            **OK, "blockIds": ["n1"], "warnings": ["PageReference skipped: template t1"]}])
        code, _, err = self.cli(g, "insert-block", WS, PAGE, "end", "-",
                                stdin='<PageReference templateId="t1" />')
        self.assertEqual(code, 1)
        self.assertIn("no statement was created", err)
        self.assertIn("WAS applied", err)
        self.assertIn("Do not resend", err)

    def insert_exit(self, mdx):
        g = FakeGraph(reads=[read_of(blk("a", "A"))], edits=[{**OK, "blockIds": ["n1"]}])
        return self.cli(g, "insert-block", WS, PAGE, "end", "-", stdin=mdx)[0]

    def test_a_tag_shown_as_code_counts_and_says_the_edit_applied(self):
        # Known limit: tags are counted in the raw MDX, so a code example of one
        # gives a false warning. It never hides a real one.
        g = FakeGraph(reads=[read_of(blk("a", "A"))], edits=[{**OK, "blockIds": ["n1"]}])
        code, _, err = self.cli(g, "insert-block", WS, PAGE, "end", "-",
                                stdin='Write `<PageReference templateId="t1" />` to embed.')
        self.assertEqual(code, 1)
        self.assertIn("WAS applied", err)

    def test_a_real_block_beside_code_still_counts(self):
        ref = '<PageReference templateId="t1" />'
        for mdx in (f"A stray ` backtick. {ref}",
                    f"Inline `x = 1` then\n\n{ref}",
                    f"```\ncode\n```\n\n{ref}",
                    f"Mid-line ``` is no fence. {ref}",
                    f"A stray `\n\n{ref}\n\nAnother `",
                    f"Press ` to go.\n\n{ref}\n\nUse `x`.",
                    f"Stray ` here\n```\ncode\n```\n{ref} and `x`",
                    f"Escaped \\` then {ref} then `",
                    f"`a\nb` {ref} `c`",
                    f"\\\\`code` {ref} `tail`",
                    '<Python name="P">\n```\nx = 1\n```\n</Python>',
                    'Use `<EquationBlock>` like this:\n\n<EquationBlock name="E">\n'
                    '```\nE = 1\n```\n</EquationBlock>',
                    '<Assignment formula="a = b > c" name="A" />',
                    '<Assignment formula={x > 1} name="A" />'):
            self.assertEqual(self.insert_exit(mdx), 1, mdx)

    def test_a_conflict_prints_the_fresh_blocks(self):
        g = FakeGraph(reads=[read_of(blk("a", "A", fp="f1")), read_of(blk("a", "A", fp="f2"))],
                      edits=[refusal("CONFLICT", statementsCreated=0)])
        code, _, err = self.cli(g, "delete-block", WS, PAGE, "a")
        self.assertEqual(code, 1)
        self.assertIn("code=CONFLICT", err)
        self.assertIn("mdx same, so a comment or a prop", err)
        self.assertEqual(len(g.edit_calls), 1)


class AppUrl(unittest.TestCase):
    def test_calctree_app_url_overrides_page_links(self):
        import importlib
        with mock.patch.dict(os.environ, {"CALCTREE_APP_URL": "http://localhost:3000/"}):
            mod = importlib.reload(ct)
            self.assertEqual(mod.page_url("w", "p"), "http://localhost:3000/edit/w/p")
        importlib.reload(ct)


if __name__ == "__main__":
    unittest.main()
