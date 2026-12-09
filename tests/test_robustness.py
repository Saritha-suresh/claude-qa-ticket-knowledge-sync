"""Stage 6 regression and robustness tests: hostile or odd input must end in a clean exit 2 or normal
processing, never a traceback. Added after the code review (see code-review.md, findings CR-01..CR-05)."""
import copy
import unittest

from qa_sync.classify import natural_key
from qa_sync.intake import InputError, read_snapshot
from tests.helpers import TempDirCase, build, fixture_path, load_fixture, run_cli

JUNK = (None, 0, 7, -1, 1.5, True, False, "", "   ", [], ["x"], {}, {"a": 1}, "x" * 6000, "\x00\x07 text", "\ud83d")
TICKET_FIELDS = ("key", "status", "work_type", "title", "work_completed", "learning", "environment",
                 "scenario", "test_data_ref", "no_blocker", "blocker", "extra")
BLOCKER_FIELDS = ("status", "system", "error", "cause", "fix", "verification")


class RobustnessTests(TempDirCase):
    def test_CR_01_huge_number_and_deep_nesting_are_clean_input_errors(self):
        d = self.make_dir()
        cases = {
            "bigint": '[{"key": "AA-1", "status": "Done", "learning": ' + "9" * 5000 + "}]",
            "nested": "[" * 400000 + "]" * 400000,
        }
        for name, text in cases.items():
            path = self.write_input(d, name + ".json", text)
            with self.assertRaises(InputError, msg=name):
                read_snapshot(path)
            result = run_cli("--input", path, "--out", d / "out")
            self.assertEqual(result.code, 2, name)
            self.assertNotIn("Traceback", result.err)
            self.assertFalse((d / "out").exists())

    def test_CR_02_very_long_keys_do_not_crash_sorting(self):
        keys = ["AA-" + "9" * 5000, "AA-10", "AA-9", "AA-007", "AA-7", "AA-1"]
        self.assertEqual(sorted(keys, key=natural_key),
                         ["AA-1", "AA-007", "AA-7", "AA-9", "AA-10", "AA-" + "9" * 5000])
        self.assertEqual(sorted(["DEMO-10", "DEMO-2", "DEMO-1"], key=natural_key), ["DEMO-1", "DEMO-2", "DEMO-10"])

    def test_CR_03_status_text_is_masked_before_it_reaches_output(self):
        d = self.make_dir()
        path = self.write_input(d, "s.json", [{"key": "AA-1", "status": "password=SENTINEL-STATUS-SECRET",
                                               "work_type": "manual"}])
        result = run_cli("--input", path, "--out", d / "out")
        self.assertEqual(result.code, 0, result.err)
        self.assertNotIn("SENTINEL-STATUS-SECRET", result.out)
        self.assertIn("[REDACTED]", result.out)

    def test_CR_04_lone_surrogate_text_is_replaced_not_fatal(self):
        data = [{"key": "AA-1", "status": "Done", "work_type": "manual", "learning": "bad \ud83d text",
                 "blocker": {"status": "verified", "system": "S\ud83d", "error": "E", "cause": "C",
                             "fix": "F", "verification": "V"}}]
        for file in build(data)[3]:
            file.text.encode("utf-8")  # must not raise

    def test_CR_05_overlong_key_is_rejected_before_any_write(self):
        d = self.make_dir()
        path = self.write_input(d, "long.json", [{"key": "AA-1", "status": "Done", "work_type": "manual"},
                                                  {"key": "AA-" + "9" * 300, "status": "Done", "work_type": "manual"}])
        result = run_cli("--input", path, "--out", d / "out", "--apply")
        self.assertEqual(result.code, 2)
        self.assertIn("too long", result.err)
        self.assertFalse((d / "out").exists())
        data = [{"key": "AA-" + "9" * 62, "status": "Done", "work_type": "manual"}]  # 65 chars is rejected, 64 allowed
        with self.assertRaises(InputError):
            build(data)
        build([{"key": "AA-" + "9" * 61, "status": "Done", "work_type": "manual"}])

    def test_FR_21_key_length_boundary_64_accepted_65_rejected_through_the_cli(self):
        """FR-21 (amendment A2): 64-character keys work; 65 exit 2 before any write; never truncated."""
        k64 = "AA-" + "9" * 61
        k65 = "AA-" + "9" * 62
        self.assertEqual((len(k64), len(k65)), (64, 65))
        d = self.make_dir()
        ok = self.write_input(d, "k64.json", [{"key": k64, "status": "Done", "work_type": "manual"}])
        result = run_cli("--input", ok, "--out", d / "ok", "--apply")
        self.assertEqual(result.code, 0, result.err)
        self.assertTrue((d / "ok" / "manual" / (k64 + ".md")).is_file())
        bad = self.write_input(d, "k65.json", [{"key": "AA-1", "status": "Done", "work_type": "manual"},
                                                {"key": k65, "status": "Done", "work_type": "manual"}])
        result = run_cli("--input", bad, "--out", d / "bad", "--apply")
        self.assertEqual(result.code, 2)
        self.assertIn("maximum 64 characters", result.err)
        self.assertFalse((d / "bad").exists())  # nothing written, not even the valid ticket
        preview = run_cli("--input", bad, "--out", d / "bad")
        self.assertEqual(preview.code, 2)

    def test_CR_05_path_longer_than_the_windows_limit_is_refused_in_the_plan(self):
        from qa_sync import plan as planner
        d = self.make_dir()
        deep = d.joinpath(*(["segment-" + "x" * 20] * 9))
        action, reason = planner.check_target(deep, "manual/AA-1.md", "<!-- m -->", b"x")
        self.assertEqual(action, "refused")
        self.assertIn("too long", reason)

    def test_every_field_with_junk_values_never_raises_unexpectedly(self):
        base = load_fixture("tickets-before.json")
        ticket_index = 1  # DEMO-2 has a verified blocker
        for field in TICKET_FIELDS + tuple("blocker." + f for f in BLOCKER_FIELDS):
            for junk in JUNK:
                data = copy.deepcopy(base)
                target = data[ticket_index]
                if field.startswith("blocker."):
                    target["blocker"][field.split(".")[1]] = junk
                else:
                    target[field] = junk
                try:
                    build(data)
                except InputError:
                    pass  # a clean, reportable rejection is acceptable
                except Exception as exc:  # noqa: BLE001 - the test exists to catch anything else
                    self.fail(f"{field}={junk!r:.40} raised {type(exc).__name__}: {exc}")

    def test_wrong_root_types_never_raise_unexpectedly(self):
        for root in (None, 0, "x", [None], [[]], [1], {"tickets": None}, {"tickets": {}}, {"tickets": [None]},
                     {"partial": None, "tickets": []}, {"scope": 5, "tickets": []}):
            try:
                build(root)
            except InputError:
                pass


if __name__ == "__main__":
    unittest.main()
