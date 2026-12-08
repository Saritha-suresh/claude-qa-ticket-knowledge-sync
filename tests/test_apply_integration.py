"""CP4: --apply through the real CLI. Covers IT-29..IT-33, IT-35, DR-T01..T09, DR-T25, DR-T27,
DR-T34, DR-T35, DR-T36, DR-T03 (both forms)."""
import copy
import json
import os
import re
import shutil
import stat
import unittest
from pathlib import Path

from tests.helpers import ROOT, TempDirCase, fixture_path, load_fixture, run_cli, tree_hashes

STALE_LINE = "Stale Fix Cards (left unchanged, not in the index): "


def project_files():
    skip = {".git", "__pycache__", "demo-output"}
    return {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
            if p.is_file() and not (set(p.relative_to(ROOT).parts) & skip)}


class ApplyBase(TempDirCase):
    def setUp(self):
        self.base = self.make_dir()
        self.out = self.base / "out"

    def run_with(self, source, out=None, apply=True):
        path = fixture_path(source) if isinstance(source, str) else source
        args = ["--input", path, "--out", out or self.out] + (["--apply"] if apply else [])
        return run_cli(*args)

    def variant(self, source, mutate, name="variant.json"):
        data = copy.deepcopy(load_fixture(source))
        mutate(data)
        path = self.base / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def cards(self):
        return sorted(p.name[:-3] for p in (self.out / "fixes").glob("FIX-*.md"))


class DemoFlowTests(ApplyBase):
    def test_IT_29_DR_T06_access_issue_updates_the_same_page_open_to_verified(self):
        first = self.run_with("tickets-before.json")
        self.assertEqual(first.code, 0, first.err)
        self.assertIn("**State:** Open", self.read("performance/DEMO-4.md"))
        self.assertEqual(len(self.cards()), 1)
        second = self.run_with("tickets-after.json")
        self.assertEqual(second.code, 0, second.err)
        page = self.read("performance/DEMO-4.md")
        self.assertIn("**State:** Verified", page)
        new_card = re.search(r"\]\(\.\./fixes/(FIX-[0-9a-f]{16})\.md\)", page).group(1)
        self.assertIn(new_card, self.cards())
        self.assertEqual(len(self.cards()), 2)
        self.assertEqual(len(list(self.out.glob("*/DEMO-4.md"))), 1)
        self.assertIn("update 2", second.out)  # DEMO-4 page and index
        self.assertIn(STALE_LINE + "0", second.out)
        self.assertEqual(self.read("index.md").count("](fixes/FIX-"), 2)

    def test_IT_30_apply_writes_only_inside_out(self):
        before = project_files()
        result = self.run_with("tickets-before.json")
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(project_files(), before)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["out"])
        self.assertEqual(len(tree_hashes(self.out)), 6)

    def test_IT_31_DR_T25_second_apply_changes_nothing_and_output_is_lf(self):
        self.run_with("tickets-before.json")
        hashes = tree_hashes(self.out)
        again = self.run_with("tickets-before.json")
        self.assertEqual(again.code, 0)
        self.assertIn("Plan: create 0, update 0, unchanged 6, refused 0", again.out)
        self.assertIn("Applied: 0 file(s) written.", again.out)
        self.assertEqual(tree_hashes(self.out), hashes)
        for path in self.out.rglob("*.md"):
            self.assertNotIn(b"\r", path.read_bytes())

    def test_DR_T27_one_changed_ticket_rewrites_only_its_page_and_the_index(self):
        self.run_with("tickets-before.json")
        before = tree_hashes(self.out)

        def change(data):
            data[1]["learning"] = "A corrected learning for DEMO-2."
        self.run_with(self.variant("tickets-before.json", change))
        after = tree_hashes(self.out)
        changed = {p for p in after if after[p] != before.get(p)}
        self.assertEqual(changed, {"automation/DEMO-2.md", "index.md"})

        def change_fix(data):
            data[2]["blocker"]["verification"] = "Synthetic check: re-verified."
        self.run_with(self.variant("tickets-before.json", change_fix))
        final = tree_hashes(self.out)
        changed = {p for p in final if final[p] != after.get(p)}
        self.assertEqual({p.split("/")[0] for p in changed}, {"fixes", "automation", "index.md"})
        self.assertIn("automation/DEMO-2.md", changed)  # DEMO-2's learning reverts to the original text

    def test_IT_33_invalid_inputs_with_apply_write_nothing(self):
        cases = [self.base / "missing.json", self.write_input(self.base, "empty.json", ""),
                 self.write_input(self.base, "bad.json", "{oops"), fixture_path("tickets-partial.json"),
                 self.write_input(self.base, "status.json", [{"key": "AA-1", "status": " ", "work_type": "manual"}])]
        for path in cases:
            result = self.run_with(path)
            self.assertEqual(result.code, 2, str(path))
            self.assertFalse(self.out.exists(), str(path))


class HandwrittenTests(ApplyBase):
    def test_IT_32_handwritten_file_is_refused_and_nothing_else_is_written(self):
        target = self.out / "manual" / "DEMO-1.md"
        target.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "fixtures" / "handwritten" / "manual" / "DEMO-1.md", target)
        original = target.read_bytes()
        result = self.run_with("tickets-before.json")
        self.assertEqual(result.code, 1, result.err)
        self.assertIn("refused 1", result.out)
        self.assertIn("REFUSED", result.err)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(list(tree_hashes(self.out)), ["manual/DEMO-1.md"])

    def test_DR_T03_handwritten_page_at_the_new_type_path_is_refused(self):
        target = self.out / "manual" / "DEMO-2.md"
        target.parent.mkdir(parents=True)
        target.write_text("# handwritten DEMO-2\n", encoding="utf-8")
        result = self.run_with("tickets-type-change.json")
        self.assertEqual(result.code, 1, result.err)
        self.assertEqual(target.read_text(encoding="utf-8"), "# handwritten DEMO-2\n")
        self.assertEqual(list(tree_hashes(self.out)), ["manual/DEMO-2.md"])


class TypeChangeTests(ApplyBase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.run_with("tickets-before.json").code, 0)
        self.old_page = self.out / "automation" / "DEMO-2.md"
        self.old_bytes = self.old_page.read_bytes()

    def test_DR_T01_DR_T34_type_change_holds_the_new_page_and_reports_the_card(self):
        result = self.run_with("tickets-type-change.json")
        self.assertEqual(result.code, 0, result.err)
        self.assertFalse((self.out / "manual" / "DEMO-2.md").exists())
        self.assertEqual(self.old_page.read_bytes(), self.old_bytes)
        self.assertIn("DEMO-2: type change: was automation, now manual", result.out)
        self.assertIn("would join FIX-", result.out)
        self.assertIn("remaining members: DEMO-3", result.out)
        card = self.read(f"fixes/{self.cards()[0]}.md")
        self.assertIn("DEMO-3", card)
        self.assertNotIn("DEMO-2", card)
        index = self.read("index.md")
        automation = index.split("## Automation")[1].split("## Performance")[0]
        self.assertNotIn("DEMO-2", automation)
        self.assertIn("- DEMO-2: type change", index)

    def test_DR_T34_both_tickets_held_makes_the_card_stale_and_unchanged(self):
        card_path = f"fixes/{self.cards()[0]}.md"
        card_bytes = (self.out / card_path).read_bytes()

        def both(data):
            data[1]["work_type"] = data[2]["work_type"] = "manual"
        result = self.run_with(self.variant("tickets-before.json", both))
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("no remaining members", result.out)
        self.assertIn(STALE_LINE + "1", result.out)
        self.assertEqual((self.out / card_path).read_bytes(), card_bytes)
        index = self.read("index.md")
        self.assertEqual(index.split("## Fix Cards")[1].strip(), "- none")  # stale card is not listed
        self.assertNotIn("](fixes/", index)

    def test_DR_T02_archiving_the_old_page_outside_out_lets_the_new_page_be_created(self):
        self.run_with("tickets-type-change.json")
        archive = self.base / "archive"
        archive.mkdir()
        shutil.move(str(self.old_page), str(archive / "DEMO-2.md"))
        result = self.run_with("tickets-type-change.json")
        self.assertEqual(result.code, 0, result.err)
        self.assertNotIn("type change", result.out)
        self.assertTrue((self.out / "manual" / "DEMO-2.md").exists())
        self.assertEqual((archive / "DEMO-2.md").read_bytes(), self.old_bytes)

    def test_DR_T04_change_to_unrecognised_type_is_listed_once_and_old_page_untouched(self):
        result = self.run_with(self.variant("tickets-before.json", lambda d: d[1].update(work_type="unknown")))
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(self.old_page.read_bytes(), self.old_bytes)
        review = result.out.split("Needs Review:")[1].split("Open blockers:")[0]
        self.assertEqual(len(re.findall(r"^  - DEMO-2:", review, re.M)), 1)
        self.assertIn("not recognised", review)
        for folder in ("manual", "performance"):
            self.assertFalse((self.out / folder / "DEMO-2.md").exists())

    def test_DR_T05_preview_of_a_type_change_reports_it_and_writes_nothing(self):
        before = tree_hashes(self.out)
        result = self.run_with("tickets-type-change.json", apply=False)
        self.assertEqual(result.code, 0, result.err)
        self.assertIn("type change: was automation, now manual", result.out)
        self.assertEqual(tree_hashes(self.out), before)


class StaleCardTests(ApplyBase):
    def test_DR_T07_DR_T35_split_keeps_the_original_card_for_the_remaining_ticket(self):
        self.run_with("tickets-before.json")
        original = self.cards()[0]
        result = self.run_with("tickets-cause-split.json")
        self.assertEqual(result.code, 0, result.err)
        self.assertIn(original, self.cards())  # DEMO-3 keeps the same card ID
        self.assertEqual(len(self.cards()), 2)
        old_card = self.read(f"fixes/{original}.md")
        self.assertIn("DEMO-3", old_card)
        self.assertNotIn("DEMO-2", old_card)
        new_id = next(c for c in self.cards() if c != original)
        self.assertIn("DEMO-2", self.read(f"fixes/{new_id}.md"))
        self.assertIn(STALE_LINE + "0", result.out)
        self.assertIn(new_id, self.read("automation/DEMO-2.md"))
        self.assertIn(original, self.read("automation/DEMO-3.md"))

    def test_DR_T36_DR_T09_moving_the_last_member_makes_the_old_card_stale_and_unchanged(self):
        self.run_with("tickets-before.json")
        original = self.cards()[0]
        self.run_with("tickets-cause-split.json")
        after_split = (self.out / "fixes" / f"{original}.md").read_bytes()
        moved = self.run_with("tickets-cause-moved.json")
        self.assertEqual(moved.code, 0, moved.err)
        self.assertIn(STALE_LINE + "1", moved.out)
        self.assertIn(f"{original} (fixes/{original}.md)", moved.out)
        self.assertEqual((self.out / "fixes" / f"{original}.md").read_bytes(), after_split)
        self.assertNotIn(original, self.read("index.md"))
        self.assertNotIn(original, self.read("automation/DEMO-3.md"))
        current = [c for c in self.cards() if c != original]
        self.assertEqual(len(current), 1)
        card = self.read(f"fixes/{current[0]}.md")
        self.assertTrue("DEMO-2" in card and "DEMO-3" in card)
        hashes = tree_hashes(self.out)
        again = self.run_with("tickets-cause-moved.json")
        self.assertEqual(again.code, 0)
        self.assertIn(STALE_LINE + "1", again.out)
        self.assertIn("create 0, update 0", again.out)
        self.assertEqual(tree_hashes(self.out), hashes)  # nothing deleted or rewritten

    def test_DR_T08_sole_member_changes_cause_old_card_is_stale(self):
        def solo(data):
            data[2].pop("blocker")
            data[2]["no_blocker"] = True
        solo_path = self.variant("tickets-before.json", solo, "solo.json")
        self.assertEqual(self.run_with(solo_path).code, 0)
        original = self.cards()[0]
        card_bytes = (self.out / "fixes" / f"{original}.md").read_bytes()

        def moved(data):
            solo(data)
            data[1]["blocker"]["cause"] = "A different synthetic cause"
        result = self.run_with(self.variant("tickets-before.json", moved, "moved.json"))
        self.assertEqual(result.code, 0, result.err)
        self.assertIn(f"{original} (fixes/{original}.md)", result.out)
        self.assertEqual((self.out / "fixes" / f"{original}.md").read_bytes(), card_bytes)
        self.assertNotIn(original, self.read("index.md"))
        self.assertEqual(len(self.cards()), 2)


class FailureTests(ApplyBase):
    @unittest.skipUnless(os.name == "nt", "relies on Windows read-only-file semantics")
    def test_IT_35_real_write_failure_is_reported_then_a_rerun_converges(self):
        self.run_with("tickets-before.json")
        locked = self.out / "performance" / "DEMO-4.md"
        os.chmod(locked, stat.S_IREAD)
        try:
            result = self.run_with("tickets-after.json")
        finally:
            os.chmod(locked, stat.S_IWRITE | stat.S_IREAD)
        self.assertEqual(result.code, 2, result.out + result.err)
        self.assertRegex(result.err, r"Written \(1\): fixes/FIX-[0-9a-f]{16}\.md")
        self.assertIn("Failed: performance/DEMO-4.md (PermissionError)", result.err)
        self.assertIn("Not attempted (1): index.md", result.err)
        self.assertIn("NOT rolled back", result.err)
        self.assertEqual([p for p in self.out.rglob("*") if p.name.endswith(".qa_sync.tmp")], [])
        self.assertIn("**State:** Open", locked.read_text(encoding="utf-8"))  # unchanged
        rerun = self.run_with("tickets-after.json")
        self.assertEqual(rerun.code, 0, rerun.err)
        reference = self.base / "reference"
        self.run_with("tickets-before.json", out=reference)
        self.run_with("tickets-after.json", out=reference)
        self.assertEqual(tree_hashes(self.out), tree_hashes(reference))


if __name__ == "__main__":
    unittest.main()
