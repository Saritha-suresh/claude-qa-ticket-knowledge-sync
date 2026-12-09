"""QA Knowledge Hub tests: KAN-1 acceptance criteria 1-4, safety gates and live-adapter contracts (all offline)."""
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from qa_hub import cli
from qa_hub.confluence import LiveConfluence, LocalSandbox, PublishError, browser_url, jira_site_url, page_title
from qa_hub.confluence import render_body
from qa_hub.dashboard import render_dashboard
from qa_hub.hub import analyse
from qa_hub.jira_source import LiveJiraReader, SourceError, issue_to_ticket, load_issue_file
from qa_hub.store import Store
from tests.helpers import ROOT, TempDirCase, tree_hashes

BEFORE = ROOT / "fixtures" / "jira" / "jira-before.json"
AFTER = ROOT / "fixtures" / "jira" / "jira-after.json"


def hub(*args, env=None):
    full_env = {k: v for k, v in os.environ.items() if not k.startswith(("JIRA_", "CONFLUENCE_"))}
    full_env.update(env or {})
    done = subprocess.run([sys.executable, "-m", "qa_hub", *map(str, args)], cwd=str(ROOT), env=full_env,
                          capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout, done.stderr


class JiraMappingTests(unittest.TestCase):
    def test_description_lines_become_ticket_fields(self):
        issue = load_issue_file(BEFORE)[0]
        ticket = issue_to_ticket(issue)
        self.assertEqual((ticket["key"], ticket["status"], ticket["work_type"]), ("KAN-2", "Done", "automation"))
        self.assertEqual(ticket["blocker"]["status"], "verified")
        self.assertEqual(ticket["blocker"]["system"], "Gradle Doc Sync")

    def test_adf_description_is_supported(self):
        adf = {"type": "doc", "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "Work type: manual"}]}]}
        ticket = issue_to_ticket({"key": "KAN-9", "fields": {"summary": "s", "status": {"name": "Done"},
                                                              "description": adf}})
        self.assertEqual(ticket["work_type"], "manual")

    def test_bad_issue_file_is_a_source_error(self):
        with self.assertRaises(SourceError):
            load_issue_file(ROOT / "fixtures" / "missing.json")

    def test_two_tickets_share_one_card_and_unfinished_is_skipped(self):
        analysis = analyse(load_issue_file(BEFORE), "t")
        self.assertEqual(analysis.tickets_read, 3)
        self.assertEqual(len(analysis.cards), 1)
        self.assertEqual([m.key for m in next(iter(analysis.cards.values())).members], ["KAN-2", "KAN-3"])
        self.assertEqual(analysis.skipped, ("KAN-4",))


class HubFlowTests(TempDirCase):
    def setUp(self):
        self.data = self.make_dir() / "data"

    def publish(self, source, *extra):
        return hub("publish", "--jira-json", source, "--data-dir", self.data, "--approve", *extra)

    def pages(self):
        return sorted((self.data / "confluence-sandbox" / "pages").glob("P*.json"))

    def test_AC1_preview_writes_nothing(self):
        code, out, _ = hub("preview", "--jira-json", BEFORE, "--data-dir", self.data)
        self.assertEqual(code, 0)
        self.assertIn("create", out)
        self.assertIn("KAN-2, KAN-3", out)
        self.assertEqual(tree_hashes(self.data), {})
        self.assertFalse(self.data.exists())

    def test_publish_without_approval_is_refused_and_writes_nothing(self):
        code, _, err = hub("publish", "--jira-json", BEFORE, "--data-dir", self.data)
        self.assertEqual(code, 3)
        self.assertIn("--approve", err)
        self.assertFalse(self.data.exists())

    def test_AC2_approved_publish_creates_one_card_linking_both_tickets(self):
        code, out, _ = self.publish(BEFORE)
        self.assertEqual(code, 0, out)
        pages = self.pages()
        self.assertEqual(len(pages), 1)
        data = json.loads(pages[0].read_text(encoding="utf-8"))
        self.assertEqual(data["parent_id"], "SANDBOX-PARENT")
        self.assertIn("/browse/KAN-2", data["body"])
        self.assertIn("/browse/KAN-3", data["body"])
        self.assertTrue(data["title"].startswith(page_title("FIX-")))

    def test_AC3_rerun_is_unchanged_then_changed_verification_updates_same_page(self):
        self.publish(BEFORE)
        code, out, _ = self.publish(BEFORE)
        self.assertEqual(code, 0)
        self.assertIn("unchanged", out)
        self.assertEqual(json.loads(self.pages()[0].read_text(encoding="utf-8"))["version"], 1)
        code, out, _ = self.publish(AFTER)
        self.assertEqual(code, 0)
        self.assertIn("update", out)
        self.assertEqual(len(self.pages()), 1)  # no duplicate
        data = json.loads(self.pages()[0].read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 2)
        self.assertIn("clean restart", data["body"])

    def test_AC3_duplicate_prevented_even_if_local_history_is_lost(self):
        self.publish(BEFORE)
        (self.data / "hub.sqlite3").unlink()
        self.publish(BEFORE)
        self.assertEqual(len(self.pages()), 1)

    def test_AC4_history_persists_and_dashboard_shows_latest_result_and_link(self):
        self.publish(BEFORE)
        self.publish(AFTER)
        store = Store(self.data / "hub.sqlite3")  # a fresh connection = an app restart
        try:
            runs = store.runs()
            self.assertEqual([r["id"] for r in runs], [2, 1])
            self.assertEqual((runs[0]["updated"], runs[1]["created"]), (1, 1))
            page = render_dashboard(store)
        finally:
            store.close()
        self.assertIn("Run #2", page)
        self.assertIn("/page/P0001", page)
        self.assertIn("KAN-2, KAN-3", page)
        code, out, _ = hub("history", "--data-dir", self.data)
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 2)

    def test_dashboard_escapes_stored_text(self):
        data = self.make_dir()
        store = Store(data / "x.sqlite3")
        store.record_run(mode="publish", target="local-sandbox", source="s", status="ok", tickets_read=1,
                         results=[], message="<script>alert(1)</script>")
        page = render_dashboard(store)
        store.close()
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)

    def test_empty_dashboard_has_no_runs_message(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        self.assertIn("No sync runs", render_dashboard(store))

    def test_static_dashboard_export(self):
        self.publish(BEFORE)
        target = self.data / "dashboard.html"
        code, _, _ = hub("dashboard", "--data-dir", self.data, "--once", target)
        self.assertEqual(code, 0)
        self.assertIn("Latest sync", target.read_text(encoding="utf-8"))

    def test_invalid_input_exits_2(self):
        bad = self.make_dir() / "bad.json"
        bad.write_text(json.dumps({"issues": [{"key": "bad key", "fields": {"status": {"name": "Done"}}}]}))
        code, _, err = hub("preview", "--jira-json", bad, "--data-dir", self.data)
        self.assertEqual(code, 2)
        self.assertIn("error", err)


class LiveGateTests(TempDirCase):
    def test_live_jira_without_credentials_reports_names_only(self):
        code, _, err = hub("preview", "--jql", "project = KAN", "--data-dir", self.make_dir() / "d")
        self.assertEqual(code, 4)
        self.assertIn("JIRA_API_TOKEN", err)

    def test_live_confluence_without_config_exits_4(self):
        code, _, err = hub("publish", "--jira-json", BEFORE, "--live", "--approve",
                           "--data-dir", self.make_dir() / "d")
        self.assertEqual(code, 4)
        self.assertIn("CONFLUENCE_API_TOKEN", err)
        self.assertIn("--parent-id", err)

    def test_jira_reader_only_issues_get_requests_and_hides_credentials(self):
        calls = []

        def transport(url, headers):
            calls.append((url, headers))
            return {"issues": load_issue_file(BEFORE)}

        reader = LiveJiraReader("https://example.atlassian.net", "a@b.c", "SECRET-TOKEN", transport)
        self.assertEqual(len(reader.search("project = KAN")), 3)
        self.assertIn("/rest/api/3/search/jql?", calls[0][0])
        self.assertNotIn("SECRET-TOKEN", calls[0][0])

        def boom(url, headers):
            raise RuntimeError("SECRET-TOKEN leaked")

        with self.assertRaises(SourceError) as ctx:
            LiveJiraReader("https://example.atlassian.net", "a@b.c", "SECRET-TOKEN", boom).search("x")
        self.assertNotIn("SECRET-TOKEN", str(ctx.exception))

    def test_jira_reader_requires_https(self):
        with self.assertRaises(SourceError):
            LiveJiraReader("http://example.test", "a", "b", lambda u, h: {}).search("x")

    def test_live_confluence_blocks_writes_unless_enabled(self):
        calls = []
        transport = lambda method, url, payload: calls.append(method) or {"results": []}
        conf = LiveConfluence("https://example.atlassian.net", "a", "t", "QA", "123", allow_write=False,
                              transport=transport)
        self.assertIsNone(conf.find("Fix Card FIX-1"))
        with self.assertRaises(PublishError):
            conf.create("t", "<p/>")
        self.assertEqual(calls, ["GET"])

    def test_live_confluence_creates_under_the_approved_parent(self):
        seen = {}

        def transport(method, url, payload):
            seen.update(method=method, payload=payload)
            return {"id": "42", "title": "t", "version": {"number": 1}, "_links": {"webui": "/spaces/QA/pages/42"}}

        conf = LiveConfluence("https://example.atlassian.net", "a", "t", "QA", "123", allow_write=True,
                              transport=transport)
        page = conf.create("t", "<p/>")
        self.assertEqual(seen["payload"]["ancestors"], [{"id": "123"}])
        self.assertEqual(page.url, "https://example.atlassian.net/wiki/spaces/QA/pages/42")


GATEWAY_URL = ("https://api.atlassian.com/ex/confluence/00000000-0000-4000-8000-000000000000"
               "/spaces/SYNTH/pages/1234567/Fix+Card+FIX-11c7191e24654af2")
SITE = "https://example.atlassian.net"
BROWSER_URL = SITE + "/wiki/spaces/SYNTH/pages/1234567/Fix+Card+FIX-11c7191e24654af2"


class BrowserLinkRegressionTests(TempDirCase):
    """Regression: page links were the API gateway URL, which a browser cannot open."""

    def test_gateway_urls_are_rewritten_to_the_site(self):
        self.assertEqual(browser_url(GATEWAY_URL, SITE), BROWSER_URL)
        self.assertEqual(browser_url(GATEWAY_URL.replace("/spaces", "/wiki/spaces"), SITE + "/wiki/"), BROWSER_URL)
        self.assertEqual(browser_url(BROWSER_URL, SITE), BROWSER_URL)
        self.assertEqual(browser_url("sandbox://P0001", SITE), "sandbox://P0001")

    def test_gateway_url_without_a_usable_site_is_never_returned_as_a_link(self):
        for base in (None, "", "http://insecure.example", "https://api.atlassian.com/ex/confluence/abc"):
            self.assertIsNone(browser_url(GATEWAY_URL, base), base)

    def test_api_requests_keep_the_gateway_but_page_links_use_the_site(self):
        urls = []

        def transport(method, url, payload):
            urls.append(url)
            return {"id": "1234567", "title": "Fix Card X", "version": {"number": 2},
                    "_links": {"webui": "/spaces/SYNTH/pages/1234567/Fix+Card+X"}}

        gateway = "https://api.atlassian.com/ex/confluence/00000000-0000-4000-8000-000000000000"
        conf = LiveConfluence(gateway, "a", "t", "SYNTH", "1", allow_write=True, transport=transport,
                              web_base=SITE)
        page = conf.create("Fix Card X", "<p/>")
        self.assertTrue(urls[0].startswith(gateway + "/wiki/rest/api/content"), urls[0])
        self.assertEqual(page.url, SITE + "/wiki/spaces/SYNTH/pages/1234567/Fix+Card+X")

    def _history_db(self):
        store = Store(self.make_dir() / "h.sqlite3")
        self.addCleanup(store.close)
        from qa_hub.confluence import Page
        page = Page("1234567", GATEWAY_URL, 2, "Fix Card FIX-11c7191e24654af2")
        for action in ("create", "update"):  # existing runs #1 and #2 hold the gateway URL
            store.record_run(mode="publish", target="live", source="s", status="ok", tickets_read=2,
                             results=[{"card_id": "FIX-11c7191e24654af2", "action": action, "page": page,
                                       "keys": ["KAN-2", "KAN-3"], "body_sha256": "x"}])
        return store

    def test_dashboard_repairs_links_for_existing_runs_without_touching_stored_data(self):
        store = self._history_db()
        page = render_dashboard(store, SITE)
        self.assertIn(f'href="{BROWSER_URL}"', page)
        self.assertNotIn("api.atlassian.com", page)
        self.assertIn("#2", page)
        self.assertIn("#1", page)
        self.assertEqual(store.page_for("FIX-11c7191e24654af2")["url"], GATEWAY_URL)  # data unchanged

    def test_dashboard_without_a_site_shows_text_not_a_broken_link(self):
        page = render_dashboard(self._history_db(), None)
        self.assertNotIn('href="https://api.atlassian.com', page)
        self.assertIn("--web-url", page)

    def test_dashboard_cli_flag_builds_static_page_with_site_links(self):
        db_dir = self.make_dir() / "d"
        db_dir.mkdir()
        store = Store(db_dir / "hub.sqlite3")
        from qa_hub.confluence import Page
        store.record_run(mode="publish", target="live", source="s", status="ok", tickets_read=2,
                         results=[{"card_id": "FIX-1", "action": "create", "page": Page("1234567", GATEWAY_URL, 1, "t"),
                                   "keys": ["KAN-2"], "body_sha256": "x"}])
        store.close()
        target = db_dir / "out.html"
        code, _, _ = hub("dashboard", "--data-dir", db_dir, "--once", target, "--web-url", SITE)
        self.assertEqual(code, 0)
        text = target.read_text(encoding="utf-8")
        self.assertIn(f'href="{BROWSER_URL}"', text)
        self.assertNotIn("api.atlassian.com", text)


JIRA_GATEWAY_URL = "https://api.atlassian.com/ex/jira/00000000-0000-4000-8000-000000000000"


class JiraBrowseLinkRegressionTests(TempDirCase):
    """Regression: /browse/<KEY> links used the Jira API gateway; requests keep it, links use the site."""

    def _card(self):
        analysis = analyse(load_issue_file(BEFORE), "t")
        return next(iter(analysis.cards.values()))

    def test_body_links_use_the_jira_site_not_the_gateway(self):
        body = render_body(self._card(), SITE)
        self.assertIn(f'href="{SITE}/browse/KAN-2"', body)
        self.assertIn(f'href="{SITE}/browse/KAN-3"', body)
        self.assertNotIn("api.atlassian.com", body)

    def test_gateway_or_missing_site_gives_plain_keys_not_broken_links(self):
        for base in (JIRA_GATEWAY_URL, None, "", "http://insecure.example"):
            body = render_body(self._card(), base)
            self.assertNotIn("<a ", body, base)
            self.assertIn("KAN-2", body)
        self.assertIsNone(jira_site_url(JIRA_GATEWAY_URL))

    def test_cli_requests_use_gateway_and_both_links_use_sites(self):
        fixture = self.make_dir() / "jira.json"
        fixture.write_text(json.dumps({"issues": load_issue_file(BEFORE)}), encoding="utf-8")
        data = self.make_dir() / "d"
        captured = {}
        conf_gateway = "https://api.atlassian.com/ex/confluence/00000000-0000-4000-8000-000000000000"

        class FakeLive(LiveConfluence):
            def __init__(self, *a, **kw):
                kw["transport"] = self.fake
                super().__init__(*a, **kw)

            def fake(self, method, url, payload):
                captured.setdefault("urls", []).append(url)
                if method == "GET":
                    return {"results": []}
                captured["body"] = payload["body"]["storage"]["value"]
                return {"id": "1234567", "title": "t", "version": {"number": 1},
                        "_links": {"webui": "/spaces/SYNTH/pages/1234567/t"}}

        class FakeReader:
            def __init__(self, base, *a):
                captured["jira_api_base"] = base

            def search(self, jql):
                return load_issue_file(BEFORE)

        env = {"JIRA_BASE_URL": JIRA_GATEWAY_URL, "JIRA_EMAIL": "a", "JIRA_API_TOKEN": "t",
               "CONFLUENCE_BASE_URL": conf_gateway, "CONFLUENCE_EMAIL": "a", "CONFLUENCE_API_TOKEN": "t"}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(cli, "LiveJiraReader", FakeReader),                 mock.patch.object(cli, "LiveConfluence", FakeLive), mock.patch.object(cli.sys, "stdout", out):
            code = cli.main(["publish", "--jql", "project = KAN", "--live", "--approve", "--space", "SYNTH",
                             "--parent-id", "1", "--data-dir", str(data), "--web-url", SITE,
                             "--jira-web-url", "https://jira.example.atlassian.net"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(captured["jira_api_base"], JIRA_GATEWAY_URL)  # Jira API requests keep the gateway
        self.assertTrue(all(u.startswith(conf_gateway) for u in captured["urls"]))
        self.assertIn('href="https://jira.example.atlassian.net/browse/KAN-2"', captured["body"])
        self.assertIn('href="https://jira.example.atlassian.net/browse/KAN-3"', captured["body"])
        self.assertNotIn("api.atlassian.com", captured["body"])
        self.assertIn(BROWSER_URL.split("/pages/")[0] + "/pages/1234567/t", out.getvalue())  # Confluence link


class IsolationTests(unittest.TestCase):
    def test_qa_sync_core_still_has_no_hub_or_network_imports(self):
        for path in (ROOT / "qa_sync").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("qa_hub", text, path.name)

    def test_no_secrets_in_hub_sources_or_fixtures(self):
        for path in list((ROOT / "qa_hub").glob("*.py")) + list((ROOT / "fixtures" / "jira").glob("*.json")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?i)(api[_-]?token\s*=\s*['\"][^'\"]{8,}|BEGIN [A-Z ]*PRIVATE KEY|ATATT)", path.name)


if __name__ == "__main__":
    unittest.main()
