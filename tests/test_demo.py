"""`python -m qa_hub demo`: profile validation, read-only live preview and dashboard start (all offline)."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from qa_hub import demo
from qa_hub.confluence import Page
from qa_hub.jira_source import load_issue_file
from qa_hub.store import Store
from tests.helpers import ROOT, TempDirCase, tree_hashes
from tests.test_hub import BEFORE, GATEWAY_URL, SITE

JIRA_SITE = "https://jira.example.atlassian.net"
PROFILE = {"jql": "key in (KAN-2, KAN-3, KAN-4)", "jira_web_url": JIRA_SITE, "confluence_web_url": SITE,
           "space": "SYNTH", "parent_id": "123", "data_dir": "unused", "port": 8766}
ENV = {"JIRA_BASE_URL": "https://api.atlassian.com/ex/jira/00000000-0000-4000-8000-000000000000",
       "JIRA_EMAIL": "tester@example.test", "JIRA_API_TOKEN": "SECRET-JIRA-TOKEN",
       "CONFLUENCE_BASE_URL": "https://api.atlassian.com/ex/confluence/00000000-0000-4000-8000-000000000000",
       "CONFLUENCE_EMAIL": "tester@example.test", "CONFLUENCE_API_TOKEN": "SECRET-CONF-TOKEN"}


class FakeReader:
    def __init__(self, *args):
        pass

    def search(self, jql):
        return load_issue_file(BEFORE)  # KAN-2, KAN-3 (one card) and KAN-4 (unfinished, no card)


class FakeConfluence:
    """Read-only fake: only find(). Any write attempt fails the test."""
    kind = "live"
    existing = None
    calls = []

    def __init__(self, *args, **kwargs):
        self.allow_write = kwargs.get("allow_write")

    def find(self, title):
        FakeConfluence.calls.append(("find", title))
        return FakeConfluence.existing

    def create(self, *a):
        raise AssertionError("demo must not create")

    def update(self, *a):
        raise AssertionError("demo must not update")


class ProfileTests(TempDirCase):
    def write(self, **changes):
        data = dict(PROFILE)
        data.update(changes)
        path = self.make_dir() / "profile.json"
        path.write_text(json.dumps({k: v for k, v in data.items() if v is not None}), encoding="utf-8")
        return path

    def test_valid_profile_loads_with_default_port_from_8766(self):
        path = self.write(port=None)
        loaded = demo.load_profile(path)
        self.assertEqual(loaded["port"], 8766)
        self.assertEqual(loaded["parent_id"], "123")
        self.assertEqual(loaded["jira_web_url"], JIRA_SITE)

    def test_missing_profile_names_the_file_and_the_example(self):
        with self.assertRaises(demo.ProfileError) as ctx:
            demo.load_profile(self.make_dir() / "nope.json")
        self.assertIn("live-demo.example.json", str(ctx.exception))

    def test_unknown_setting_is_refused(self):
        with self.assertRaisesRegex(demo.ProfileError, "unknown setting 'extra'"):
            demo.load_profile(self.write(extra="x"))

    def test_credential_like_settings_and_values_are_refused_without_echoing_them(self):
        with self.assertRaises(demo.ProfileError) as ctx:
            demo.load_profile(self.write(api_token="abc"))
        self.assertIn("api_token", str(ctx.exception))
        self.assertNotIn("abc", str(ctx.exception))
        with self.assertRaises(demo.ProfileError) as ctx:
            demo.load_profile(self.write(jql="ATATT3xFfGF0-not-a-real-token"))
        self.assertNotIn("ATATT3xFfGF0", str(ctx.exception))

    def test_gateway_site_urls_are_refused(self):
        with self.assertRaisesRegex(demo.ProfileError, "jira_web_url"):
            demo.load_profile(self.write(jira_web_url=ENV["JIRA_BASE_URL"]))
        with self.assertRaisesRegex(demo.ProfileError, "confluence_web_url"):
            demo.load_profile(self.write(confluence_web_url="http://insecure.example"))

    def test_missing_parent_and_bad_parent_are_reported(self):
        with self.assertRaisesRegex(demo.ProfileError, "missing setting\\(s\\): parent_id"):
            demo.load_profile(self.write(parent_id=""))
        with self.assertRaisesRegex(demo.ProfileError, "numeric"):
            demo.load_profile(self.write(parent_id="../etc"))

    def test_bad_port_is_refused(self):
        for port in (0, 70000, "8766", True):
            with self.assertRaisesRegex(demo.ProfileError, "port"):
                demo.load_profile(self.write(port=port))


class DemoRunTests(TempDirCase):
    def setUp(self):
        self.root = self.make_dir()
        self.data = self.root / "data"
        self.data.mkdir()
        Store(self.data / "hub.sqlite3").close()  # existing history (empty is fine)
        profile = dict(PROFILE, data_dir=str(self.data))
        self.profile = self.root / "live-demo.local.json"
        self.profile.write_text(json.dumps(profile), encoding="utf-8")
        self.lines, self.errors = [], []
        FakeConfluence.existing = None
        FakeConfluence.calls = []
        self.patches = [mock.patch.object(demo, "LiveJiraReader", FakeReader),
                        mock.patch.object(demo, "LiveConfluence", FakeConfluence)]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_demo(self, env=ENV):
        return demo.run_demo(self.profile, env, self.lines.append, self.errors.append, serve=False)

    def test_preview_prints_each_jira_url_and_not_published_yet_for_new_cards(self):
        code = self.run_demo()
        text = "\n".join(self.lines)
        self.assertEqual(code, 0, self.errors)
        for key in ("KAN-2", "KAN-3", "KAN-4"):
            self.assertIn(f"{key}: {JIRA_SITE}/browse/{key}", [l.strip() for l in self.lines])
        self.assertIn("Not published yet", text)
        self.assertIn("[create]", text)
        self.assertNotIn("api.atlassian.com", text)  # no gateway link anywhere
        self.assertIn("Dashboard: http://127.0.0.1:8766/", [l.strip() for l in self.lines])

    def test_existing_fix_card_prints_its_browser_url(self):
        FakeConfluence.existing = Page("1234567", GATEWAY_URL, 2, "Fix Card")
        self.run_demo()
        card_lines = [l for l in self.lines if l.strip().startswith("FIX-")]
        self.assertEqual(len(card_lines), 1)
        self.assertTrue(card_lines[0].endswith(f"{SITE}/wiki/spaces/SYNTH/pages/1234567/Fix+Card+FIX-11c7191e24654af2"),
                        card_lines[0])
        self.assertNotIn("Not published yet", "\n".join(self.lines))

    def test_demo_is_read_only_no_writes_and_no_browser(self):
        before = tree_hashes(self.data)
        with mock.patch("webbrowser.open") as opener:
            self.run_demo()
        self.assertEqual(tree_hashes(self.data), before)
        opener.assert_not_called()
        self.assertTrue(all(call[0] == "find" for call in FakeConfluence.calls))

    def test_credentials_are_never_printed(self):
        self.run_demo()
        everything = "\n".join(self.lines + self.errors)
        for secret in ("SECRET-JIRA-TOKEN", "SECRET-CONF-TOKEN", "tester@example.test"):
            self.assertNotIn(secret, everything)

    def test_missing_credentials_exit_4_naming_only_the_variables(self):
        code = self.run_demo(env={})
        self.assertEqual(code, 4)
        self.assertIn("JIRA_API_TOKEN", self.errors[0])
        self.assertIn("CONFLUENCE_API_TOKEN", self.errors[0])
        self.assertEqual(self.lines, [])

    def test_missing_history_exit_5_and_nothing_is_created(self):
        (self.data / "hub.sqlite3").unlink()
        code = self.run_demo()
        self.assertEqual(code, 5)
        self.assertFalse((self.data / "hub.sqlite3").exists())

    def test_dashboard_is_started_on_the_profile_port_with_the_existing_history(self):
        calls = {}

        class FakeServer:
            def serve_forever(self):
                calls["served"] = True

            def server_close(self):
                calls["closed"] = True

        def fake_make_server(db, sandbox, port, web_base):
            calls.update(db=db, port=port, web_base=web_base)
            return FakeServer()

        with mock.patch.object(demo, "make_server", fake_make_server):
            code = demo.run_demo(self.profile, ENV, self.lines.append, self.errors.append, serve=True)
        self.assertEqual(code, 0)
        self.assertEqual(calls["port"], 8766)
        self.assertEqual(calls["db"], self.data / "hub.sqlite3")
        self.assertEqual(calls["web_base"], SITE)
        self.assertTrue(calls.get("served") and calls.get("closed"))
        self.assertIn("Browser not opened", "\n".join(self.lines))


class DemoCliTests(TempDirCase):
    def test_bad_profile_exits_2_with_a_message(self):
        done = subprocess.run([sys.executable, "-m", "qa_hub", "demo", "--profile",
                               str(self.make_dir() / "missing.json")], cwd=str(ROOT), capture_output=True,
                              text=True, encoding="utf-8",
                              env={k: v for k, v in os.environ.items() if not k.startswith(("JIRA_", "CONFLUENCE_"))})
        self.assertEqual(done.returncode, 2)
        self.assertIn("profile not found", done.stderr)

    def test_local_profile_is_gitignored_and_example_has_no_secrets(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("live-demo.local.json", ignore)
        example = json.loads((ROOT / "live-demo.example.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(example), sorted(demo.ALLOWED))  # only non-secret settings
        self.assertEqual(example["port"], 8766)


if __name__ == "__main__":
    unittest.main()
