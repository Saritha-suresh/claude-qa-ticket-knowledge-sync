"""CP1: thin CLI through the real entry point. Covers IT-03 (exit 2), IT-06, DR-T23, DR-T37, DR-T38."""
import json
import unittest

from qa_sync.intake import MAX_BYTES
from tests.helpers import TempDirCase, fixture_path, run_cli, tree_hashes


class CliInputTests(TempDirCase):
    def setUp(self):
        self.out = self.make_dir() / "out"

    def run_in(self, path, *extra):
        return run_cli("--input", path, "--out", self.out, *extra)

    def assert_exit_2_nothing_written(self, result):
        self.assertEqual(result.code, 2, result.err)
        self.assertNotIn("Traceback", result.err)
        self.assertFalse(self.out.exists())

    def test_IT_06_help_documents_flags(self):
        result = run_cli("--help")
        self.assertEqual(result.code, 0)
        for flag in ("--input", "--out", "--apply"):
            self.assertIn(flag, result.out)

    def test_IT_06_unknown_flag_and_missing_input_exit_2(self):
        self.assertEqual(run_cli("--input", fixture_path("tickets-before.json"), "--bogus").code, 2)
        self.assertEqual(run_cli().code, 2)

    def test_IT_03_file_level_errors_exit_2(self):
        d = self.make_dir()
        cases = [
            d / "missing.json",
            self.write_input(d, "empty.json", ""),
            self.write_input(d, "invalid.json", "{oops"),
            self.write_input(d, "root.json", json.dumps("a string")),
            self.write_input(d, "entry.json", json.dumps([1, 2])),
            self.write_input(d, "dup.json", json.dumps([{"key": "AA-1", "status": "Done"},
                                                         {"key": "AA-1", "status": "Done"}])),
        ]
        for path in cases:
            self.assert_exit_2_nothing_written(self.run_in(path))

    def test_DR_T23_oversized_input_exits_2(self):
        d = self.make_dir()
        path = self.write_input(d, "big.json", b"[" + b" " * (MAX_BYTES + 10) + b"]")
        self.assert_exit_2_nothing_written(self.run_in(path))

    def test_DR_T37_partial_snapshot_exits_2_and_complete_is_accepted(self):
        self.assert_exit_2_nothing_written(self.run_in(fixture_path("tickets-partial.json")))
        d = self.make_dir()
        yes = self.write_input(d, "yes.json", {"partial": "yes", "tickets": []})
        self.assert_exit_2_nothing_written(self.run_in(yes))
        ok = self.run_in(fixture_path("tickets-envelope-complete.json"))
        self.assertEqual(ok.code, 0, ok.err)

    def test_DR_T38_invalid_status_exits_2(self):
        d = self.make_dir()
        for status in (None, "", "  ", 5):
            entry = {"key": "AA-1", "work_type": "manual"}
            if status is not None:
                entry["status"] = status
            self.assert_exit_2_nothing_written(self.run_in(self.write_input(d, "s.json", [entry])))

    def test_valid_input_reports_ticket_count_and_writes_nothing(self):
        result = self.run_in(fixture_path("tickets-before.json"))
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("6 tickets read", result.out)
        self.assertEqual(tree_hashes(self.out), {})


if __name__ == "__main__":
    unittest.main()
