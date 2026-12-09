"""Static checks. Covers IT-07 (stdlib only, no 3.11+-only constructs), DR-T32 (no network modules),
IT-37 (fixture coverage) and DR-T13 (best-effort wording). Python 3.10 itself is NOT available here,
so the 3.10 checks are static only."""
import ast
import re
import sys
import json
import unittest

from tests.helpers import ROOT, load_fixture

PACKAGE = ROOT / "qa_sync"
DENIED_NAMES = {"tomllib", "ExceptionGroup", "BaseExceptionGroup", "Self", "UTC", "StrEnum", "TaskGroup"}
NETWORK_MODULES = {"socket", "urllib", "http", "ftplib", "smtplib", "requests", "ssl", "asyncio",
                   "xmlrpc", "telnetlib", "poplib", "imaplib", "socketserver"}


def source_files():
    return sorted(PACKAGE.glob("*.py"))


def imported_modules(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0]


class MetaTests(unittest.TestCase):
    def test_IT_07_imports_are_standard_library_only(self):
        self.assertTrue(source_files())
        for path in source_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for module in imported_modules(tree):
                self.assertIn(module, sys.stdlib_module_names | {"qa_sync"}, f"{path.name}: {module}")

    def test_IT_07_no_311_plus_only_constructs(self):
        for path in source_files():
            tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 10))
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, ast.TryStar, f"{path.name}: except*")
                name = node.id if isinstance(node, ast.Name) else getattr(node, "attr", None)
                self.assertNotIn(name, DENIED_NAMES, f"{path.name}: {name}")
            self.assertNotIn(".walk(", re.sub(r"os\.walk", "", path.read_text(encoding="utf-8")),
                             f"{path.name}: Path.walk is 3.12+")

    def test_DR_T32_no_network_modules_are_imported(self):
        for path in source_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            self.assertFalse(set(imported_modules(tree)) & NETWORK_MODULES, path.name)

    def test_DR_T13_best_effort_wording_is_documented(self):
        for name in ("README.md", "architecture.md", "requirements.md"):
            self.assertIn("best effort", (ROOT / name).read_text(encoding="utf-8").lower(), name)

    def test_IT_37_fixture_set_covers_every_required_case(self):
        before, after = load_fixture("tickets-before.json"), load_fixture("tickets-after.json")
        types = {t["work_type"] for t in before}
        self.assertTrue({"manual", "automation", "performance", "unknown"} <= types)
        self.assertIn("In Progress", {t["status"] for t in before})
        shared = [t for t in before if t.get("blocker", {}).get("status") == "verified"
                  and t["blocker"]["system"] == "Gradle Doc Sync"]
        self.assertEqual(len(shared), 2)
        demo4 = lambda data: next(t for t in data if t["key"] == "DEMO-4")["blocker"]
        self.assertEqual(demo4(before)["status"], "open")
        self.assertEqual(demo4(after)["status"], "verified")
        split = load_fixture("tickets-cause-split.json")
        self.assertEqual(split[1]["blocker"]["error"], split[2]["blocker"]["error"])
        self.assertNotEqual(split[1]["blocker"]["cause"], split[2]["blocker"]["cause"])
        self.assertTrue(load_fixture("tickets-partial.json")["partial"])
        self.assertFalse(load_fixture("tickets-envelope-complete.json")["partial"])
        self.assertEqual(load_fixture("tickets-type-change.json")[1]["work_type"], "manual")
        moved = load_fixture("tickets-cause-moved.json")
        self.assertEqual(moved[1]["blocker"]["cause"], moved[2]["blocker"]["cause"])
        self.assertTrue((ROOT / "fixtures" / "handwritten" / "manual" / "DEMO-1.md").is_file())
        text = json.dumps(load_fixture("tickets-edge-cases.json"))
        for needle in ("raw_log", "prod-db-7", "TBD", "EXAMPLE-NOT-REAL", "<script>", "Fix variant A."):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
