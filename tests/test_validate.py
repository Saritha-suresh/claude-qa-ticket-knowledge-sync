"""CP1: validation and masking. Covers IT-02, IT-03 (structure), IT-04, IT-05, IT-08,
DR-T10, DR-T11, DR-T12, DR-T20, DR-T21, DR-T24, DR-T37, DR-T38."""
import unittest

from qa_sync.intake import InputError
from qa_sync.models import NOT_FOUND
from qa_sync.validate import MAX_TEXT, TRUNCATED, clean_text, validate_snapshot
from tests.helpers import load_fixture


def entry(key="TT-1", **kw):
    base = {"key": key, "status": "Done", "work_type": "manual"}
    base.update(kw)
    return base


def one(**kw):
    snap = validate_snapshot([entry(**kw)])
    return snap.tickets[0], snap.warnings


class ValidateTests(unittest.TestCase):
    def test_IT_02_missing_and_empty_optional_fields_are_not_found(self):
        t, warnings = one(learning="", environment=None)
        self.assertEqual(t.learning, NOT_FOUND)
        self.assertEqual(t.environment, NOT_FOUND)
        self.assertEqual(t.work_completed, NOT_FOUND)
        self.assertEqual(t.scenario, NOT_FOUND)
        self.assertEqual(warnings, ())
        self.assertIsNone(t.title)

    def test_IT_03_structure_errors_are_fatal(self):
        bad_roots = [{}, {"tickets": "x"}, 5, "text", None]
        for root in bad_roots:
            with self.assertRaises(InputError, msg=repr(root)):
                validate_snapshot(root)
        with self.assertRaises(InputError) as ctx:
            validate_snapshot([entry("AA-1"), "not an object", entry("AA-1")])
        text = str(ctx.exception)
        self.assertIn("entry #2: not an object", text)
        self.assertIn("duplicate key AA-1", text)

    def test_IT_04_key_regex(self):
        for good in ("DEMO-1", "AB1-20", "QA2-300"):
            self.assertEqual(validate_snapshot([entry(good)]).tickets[0].key, good)
        for bad in ("../../x", "demo-1", "DEMO-", "DEMO 1", "DEMO-1/..", "A-1", "DEMO-1\n", "", 5, None):
            with self.assertRaises(InputError, msg=repr(bad)):
                validate_snapshot([entry(bad)])

    def test_IT_05_test_data_ref_rule(self):
        t, w = one(test_data_ref="SYN-QA-1")
        self.assertEqual((t.test_data_ref, w), ("SYN-QA-1", ()))
        for bad in ("prod-db-7", "", "SYN-", "syn-qa-1", "SYN-A B", 7):
            t, w = one(test_data_ref=bad)
            self.assertEqual(t.test_data_ref, NOT_FOUND, repr(bad))
            self.assertTrue(w, repr(bad))
        t, w = one()
        self.assertEqual((t.test_data_ref, w), (NOT_FOUND, ()))

    def test_IT_08_error_messages_do_not_echo_field_content(self):
        with self.assertRaises(InputError) as ctx:
            validate_snapshot([entry(status="  ", learning="SENTINEL-CONTENT")])
        self.assertNotIn("SENTINEL-CONTENT", str(ctx.exception))
        self.assertIn("TT-1", str(ctx.exception))

    def test_DR_T10_non_allowlisted_fields_are_dropped(self):
        t, _ = one(raw_log="LEAK-LOG", assignee="LEAK-PERSON", api_token="LEAK-TOKEN")
        self.assertNotIn("LEAK", repr(t))
        snap = validate_snapshot(load_fixture("tickets-edge-cases.json"))
        self.assertNotIn("LEAK", repr(snap))
        self.assertNotIn("EXAMPLE-NOT-REAL-TOKEN", repr(snap))
        self.assertNotIn("synthetic.person", repr(snap))

    def test_DR_T11_credential_patterns_are_masked(self):
        text = ("password=hunter2 Bearer abc.def AKIAEXAMPLEFAKEKEY00 "
                "0123456789abcdef0123456789abcdef token: abc123 api_key=zzz")
        masked, changed, _ = clean_text(text)
        self.assertTrue(changed)
        for leaked in ("hunter2", "abc.def", "AKIAEXAMPLEFAKEKEY00", "0123456789abcdef", "abc123", "zzz"):
            self.assertNotIn(leaked, masked)
        self.assertIn("[REDACTED]", masked)
        snap = validate_snapshot(load_fixture("tickets-edge-cases.json"))
        edge16 = next(t for t in snap.tickets if t.key == "EDGE-16")
        self.assertNotIn("EXAMPLE-NOT-REAL", edge16.work_completed)
        self.assertNotIn("AKIA", edge16.work_completed)

    def test_masking_is_best_effort(self):
        """DR-T12: documents the limit. A plain passphrase is NOT recognised and NOT masked."""
        passphrase = "correct horse battery staple"
        masked, changed, _ = clean_text(f"the phrase is {passphrase}")
        self.assertFalse(changed)
        self.assertIn(passphrase, masked)

    def test_DR_T20_wrong_typed_optional_fields_are_not_found(self):
        for value, warns in ((42, True), (["x"], True), (None, False)):
            t, w = one(learning=value)
            self.assertEqual(t.learning, NOT_FOUND)
            self.assertEqual(bool(w), warns, repr(value))
            if warns:
                self.assertIn("TT-1", w[0])
                self.assertIn("learning", w[0])
        snap = validate_snapshot(load_fixture("tickets-edge-cases.json"))
        self.assertEqual(len(snap.tickets), 17)  # one bad field does not block others

    def test_DR_T21_malformed_blocker_is_treated_as_not_recorded(self):
        t, w = one(blocker="oops")
        self.assertIsNone(t.blocker)
        self.assertFalse(t.no_blocker)
        self.assertTrue(any("blocker is malformed" in x for x in w))

    def test_DR_T24_long_text_is_truncated_with_marker_and_warning(self):
        t, w = one(learning="x" * (MAX_TEXT + 1000))
        self.assertTrue(t.learning.endswith(TRUNCATED))
        self.assertEqual(len(t.learning), MAX_TEXT + len(TRUNCATED))
        self.assertTrue(any("truncated" in x for x in w))

    def test_DR_T37_partial_flag(self):
        tickets = load_fixture("tickets-before.json")
        for bad in (True, "yes", 1, "false"):
            with self.assertRaises(InputError, msg=repr(bad)):
                validate_snapshot({"partial": bad, "tickets": tickets})
        self.assertEqual(validate_snapshot({"partial": False, "tickets": tickets}).total, 6)
        self.assertEqual(validate_snapshot({"tickets": tickets}).total, 6)
        self.assertEqual(validate_snapshot(tickets).total, 6)
        self.assertEqual(validate_snapshot({"scope": "demo", "tickets": tickets}).scope, "demo")

    def test_DR_T38_status_must_be_a_non_blank_string(self):
        for bad in (None, "", "   ", 5, ["Done"]):
            data = [entry(status=bad)]
            with self.assertRaises(InputError, msg=repr(bad)):
                validate_snapshot(data)
        data = [{"key": "TT-1", "work_type": "manual"}]
        with self.assertRaises(InputError):
            validate_snapshot(data)

    def test_blocker_identity_masking_flag(self):
        t, _ = one(blocker={"status": "verified", "system": "S", "error": "fail token=abc", "cause": "c",
                            "fix": "f", "verification": "v"})
        self.assertTrue(t.blocker.identity_masked)
        t, _ = one(blocker={"status": "verified", "system": "S", "error": "e", "cause": "c",
                            "fix": "uses token=abc", "verification": "v"})
        self.assertFalse(t.blocker.identity_masked)
        self.assertIn("[REDACTED]", t.blocker.fix)

    def test_demo_fixtures_have_no_masked_identity(self):
        for name in ("tickets-before.json", "tickets-after.json"):
            for t in validate_snapshot(load_fixture(name)).tickets:
                if t.blocker:
                    self.assertFalse(t.blocker.identity_masked, t.key)


if __name__ == "__main__":
    unittest.main()
