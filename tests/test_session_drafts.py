import json
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, good_narrative
import build
import session_drafts


def packets():
    return {p["case_id"]: p for p in json.loads((ROOT / "data" / "case_packets.json").read_text())["packets"]}


class ValidateTests(unittest.TestCase):
    def test_a_reply_in_the_output_schema_passes(self):
        self.assertEqual(session_drafts.validate_narrative(good_narrative()), [])

    def test_missing_and_extra_fields_are_reported(self):
        narrative = good_narrative()
        del narrative["why"]
        narrative["summary"] = []
        problems = session_drafts.validate_narrative(narrative)
        self.assertIn("missing field 'why'", problems)
        self.assertIn("unexpected field 'summary'", problems)

    def test_a_sentence_without_a_citations_list_is_reported(self):
        narrative = good_narrative()
        narrative["what"][0] = {"text": "Unsupported sentence."}
        self.assertTrue(any("what[0]" in p for p in session_drafts.validate_narrative(narrative)))

    def test_a_non_object_reply_is_reported(self):
        self.assertEqual(session_drafts.validate_narrative([]), ["reply is not a JSON object"])


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.replies = self.tmp / "replies"
        self.replies.mkdir()
        self.drafts = self.tmp / "drafts"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_valid_replies_become_unbilled_draft_records(self):
        (self.replies / "CASE-0033.json").write_text(json.dumps(good_narrative()))
        saved, problems = session_drafts.import_replies(self.replies, packets(), drafts=self.drafts,
                                                        generated_at="2026-12-09T12:00:00Z")
        self.assertEqual((saved, problems), (["CASE-0033"], {}))
        record = json.loads((self.drafts / "CASE-0033.json").read_text())
        self.assertEqual(record["generated_with"], "claude-code-session")
        self.assertEqual(record["model_served"], "claude-opus-5-5")
        self.assertIsNone(record["usage"])
        self.assertIsNone(record["estimated_cost_usd"])
        self.assertEqual(record["narrative"], good_narrative())

    def test_bad_replies_are_skipped_with_a_reason(self):
        (self.replies / "CASE-9999.json").write_text(json.dumps(good_narrative()))
        (self.replies / "CASE-0197.json").write_text("{not json")
        (self.replies / "CASE-0210.json").write_text(json.dumps({"who": []}))
        saved, problems = session_drafts.import_replies(self.replies, packets(), drafts=self.drafts)
        self.assertEqual(saved, [])
        self.assertEqual(set(problems), {"CASE-9999.json", "CASE-0197.json", "CASE-0210.json"})
        self.assertFalse(self.drafts.exists())

    def test_existing_drafts_are_kept_unless_forced(self):
        (self.replies / "CASE-0033.json").write_text(json.dumps(good_narrative()))
        session_drafts.import_replies(self.replies, packets(), drafts=self.drafts, generated_at="2026-12-09T12:00:00Z")
        saved, problems = session_drafts.import_replies(self.replies, packets(), drafts=self.drafts)
        self.assertEqual(saved, [])
        self.assertIn("CASE-0033.json", problems)
        saved, _ = session_drafts.import_replies(self.replies, packets(), drafts=self.drafts, force=True)
        self.assertEqual(saved, ["CASE-0033"])


class BuildWithSessionDraftsTests(unittest.TestCase):
    def test_build_reports_how_drafts_were_made_and_bills_nothing(self):
        root = Path(tempfile.mkdtemp())
        (root / "data").mkdir()
        shutil.copy(ROOT / "data" / "case_packets.json", root / "data" / "case_packets.json")
        replies = root / "replies"
        replies.mkdir()
        (replies / "CASE-0033.json").write_text(json.dumps(good_narrative()))
        session_drafts.import_replies(replies, packets(), drafts=root / "drafts", generated_at="2026-12-09T12:00:00Z")
        lab = build.build(root)
        self.assertEqual(lab["meta"]["generated_with"], {"claude-code-session": 1})
        self.assertEqual(lab["meta"]["usage"]["api_drafts"], 0)
        self.assertEqual(lab["meta"]["usage"]["estimated_cost_usd"], 0)
        case = next(c for c in lab["cases"] if c["case_id"] == "CASE-0033")
        self.assertEqual(case["draft"]["generated_with"], "claude-code-session")
        self.assertEqual(lab["evaluation"]["pass"], 1)
        shutil.rmtree(root)


if __name__ == "__main__":
    unittest.main()
