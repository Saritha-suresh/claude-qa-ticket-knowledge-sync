"""CP3: preview through the real CLI. Covers IT-22, IT-26, IT-28, DR-T29 (CLI)."""
import shlex
import unittest

from tests.helpers import ROOT, TempDirCase, fixture_path, run_cli, tree_hashes

PREVIEW_CMD = r"python -m qa_sync --input fixtures\tickets-before.json --out demo-output\main"
TEST_CMD = "python -m unittest discover -s tests -v"


class PreviewTests(TempDirCase):
    def test_IT_22_preview_writes_nothing_when_out_is_absent(self):
        out = self.make_dir() / "out"
        result = run_cli("--input", fixture_path("tickets-before.json"), "--out", out)
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("PREVIEW (nothing is written)", result.out)
        self.assertFalse(out.exists())

    def test_IT_22_preview_leaves_an_existing_output_byte_identical(self):
        out = self.make_dir() / "out"
        self.assertEqual(run_cli("--input", fixture_path("tickets-before.json"), "--out", out, "--apply").code, 0)
        before = tree_hashes(out)
        self.assertEqual(len(before), 6)
        result = run_cli("--input", fixture_path("tickets-after.json"), "--out", out)
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("update 2", result.out)
        self.assertEqual(tree_hashes(out), before)

    def test_IT_26_preview_of_before_snapshot(self):
        out = self.make_dir() / "out"
        result = run_cli("--input", fixture_path("tickets-before.json"), "--out", out)
        self.assertEqual(result.code, 0, result.err)
        for expected in ("6 tickets read", "Routed: manual 1, automation 2, performance 1",
                         "Skipped (not Done): 1", "DEMO-5 (status: In Progress)", "Needs Review: 1",
                         "DEMO-6:", "Open blockers: 1", "DEMO-4: HTTP 401 during result upload", "Fix Cards: 1",
                         "tickets DEMO-2, DEMO-3", "Plan: create 6, update 0, unchanged 0, refused 0"):
            self.assertIn(expected, result.out)

    def test_DR_T29_unsafe_out_exits_2_without_writing(self):
        before = tree_hashes(ROOT / "qa_sync")
        for bad in (r".\qa_sync", ROOT.anchor, "tests", "."):
            result = run_cli("--input", fixture_path("tickets-before.json"), "--out", bad)
            self.assertEqual(result.code, 2, f"{bad}: {result.out}{result.err}")
            self.assertIn("--out", result.err)
        self.assertEqual(tree_hashes(ROOT / "qa_sync"), before)

    def test_IT_28_readme_documents_the_exact_preview_and_test_commands(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(PREVIEW_CMD, readme)
        self.assertIn(TEST_CMD, readme)
        args = shlex.split(PREVIEW_CMD.replace("\\", "/"))[3:]  # drop: python -m qa_sync
        result = run_cli(*args)  # preview only, so running it is safe
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("PREVIEW", result.out)


if __name__ == "__main__":
    unittest.main()
