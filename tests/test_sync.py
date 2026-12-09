"""`python -m qa_hub sync`: approve, decline and no-change paths, with fake Jira and Confluence (offline)."""
import json
import unittest
from unittest import mock

from qa_hub import demo, sync
from qa_hub.confluence import Page, PublishError
from qa_hub.jira_source import load_issue_file
from qa_hub.store import Store
from tests.helpers import TempDirCase
from tests.test_hub import AFTER, BEFORE, GATEWAY_URL, SITE

JIRA_SITE = "https://jira.example.atlassian.net"
ENV = {"JIRA_BASE_URL": "https://api.atlassian.com/ex/jira/00000000-0000-4000-8000-000000000000",
       "JIRA_EMAIL": "tester@example.test", "JIRA_API_TOKEN": "SECRET-JIRA-TOKEN",
       "CONFLUENCE_BASE_URL": "https://api.atlassian.com/ex/confluence/00000000-0000-4000-8000-000000000000",
       "CONFLUENCE_EMAIL": "tester@example.test", "CONFLUENCE_API_TOKEN": "SECRET-CONF-TOKEN"}


class FakeJira:
    """First search returns the first fixture; later searches return the next one in the list."""
    feeds = []

    def __init__(self, *args):
        pass

    def search(self, jql):
        feed = FakeJira.feeds.pop(0) if len(FakeJira.feeds) > 1 else FakeJira.feeds[0]
        return load_issue_file(feed)


class FakeConfluence:
    """Stands in for LiveConfluence. Records every write; refuses writes unless allow_write is set."""
    pages = {}
    writes = []
    fail_create = False

    def __init__(self, base, email, token, space, parent, allow_write=False, web_base=None, **_):
        self.allow_write, self.web_base = allow_write, web_base

    def find(self, title):
        return FakeConfluence.pages.get(title)

    def _check(self):
        if not self.allow_write:
            raise PublishError("live writes are not enabled")

    def create(self, title, body):
        self._check()
        if FakeConfluence.fail_create:
            raise PublishError("Confluence POST failed: TimeoutError")
        FakeConfluence.writes.append(("create", title))
        page = Page("1234567", GATEWAY_URL, 1, title)
        FakeConfluence.pages[title] = page
        return page

    def update(self, page, body):
        self._check()
        FakeConfluence.writes.append(("update", page.title))
        updated = Page(page.page_id, GATEWAY_URL, page.version + 1, page.title)
        FakeConfluence.pages[page.title] = updated
        return updated


def asker(*answers):
    """Scripted answers. An exception instance in the list is raised instead of returned."""
    queue, prompts = list(answers), []

    def ask(prompt):
        prompts.append(prompt)
        if not queue:
            raise EOFError
        answer = queue.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer
    return ask, prompts


class SyncTests(TempDirCase):
    def setUp(self):
        root = self.make_dir()
        self.data = root / "data"
        self.data.mkdir()
        Store(self.data / "hub.sqlite3").close()
        self.profile = root / "live-demo.local.json"
        self.profile.write_text(json.dumps({
            "jql": "key in (KAN-2, KAN-3, KAN-4)", "jira_web_url": JIRA_SITE, "confluence_web_url": SITE,
            "space": "SYNTH", "parent_id": "123", "data_dir": str(self.data), "port": 8766}), encoding="utf-8")
        FakeConfluence.pages, FakeConfluence.writes, FakeConfluence.fail_create = {}, [], False
        FakeJira.feeds = [BEFORE]
        self.out, self.err = [], []
        for name, fake in (("LiveJiraReader", FakeJira), ("LiveConfluence", FakeConfluence)):
            patch = mock.patch.object(demo, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(sync, "LiveConfluence", FakeConfluence)
        patch.start()
        self.addCleanup(patch.stop)

    def run_sync(self, ask):
        return sync.run_sync(self.profile, ENV, self.out.append, self.err.append, ask)

    def runs(self):
        store = Store(self.data / "hub.sqlite3")
        try:
            return store.runs()
        finally:
            store.close()

    def test_approve_publishes_the_previewed_card_records_the_run_and_prints_links(self):
        ask, prompts = asker("y")
        code = self.run_sync(ask)
        self.assertEqual(code, 0, self.err)
        self.assertEqual(prompts, ["Publish these changes to Confluence? [y/N] "])
        self.assertEqual([w[0] for w in FakeConfluence.writes], ["create"])
        runs = self.runs()
        self.assertEqual([(r["status"], r["created"]) for r in runs], [("ok", 1)])
        text = "\n".join(self.out)
        self.assertIn("Recorded run #1.", text)
        self.assertIn(f"{SITE}/wiki/spaces/SYNTH/pages/1234567/Fix+Card+FIX-11c7191e24654af2", text)
        self.assertNotIn("api.atlassian.com", "\n".join(line for line in self.out if line.startswith("  FIX")))

    def test_decline_answers_publish_nothing(self):
        for answer in ("n", "", "no", KeyboardInterrupt(), EOFError()):
            with self.subTest(answer=repr(answer)):
                FakeConfluence.writes = []
                self.out = []
                ask, prompts = asker(answer)
                self.assertEqual(self.run_sync(ask), 0)
                self.assertEqual(FakeConfluence.writes, [])
                self.assertIn("Not published.", "\n".join(self.out))
                self.assertEqual(len(prompts), 1)
        self.assertEqual(self.runs(), [])  # nothing recorded

    def test_no_changes_does_not_prompt_or_write(self):
        ask, _ = asker("y")  # first run publishes
        self.assertEqual(self.run_sync(ask), 0)
        FakeConfluence.writes = []
        self.out = []
        ask, prompts = asker()  # any prompt would hit EOF and be declined
        code = self.run_sync(ask)
        self.assertEqual(code, 0)
        self.assertEqual(prompts, [])
        self.assertEqual(FakeConfluence.writes, [])
        self.assertIn("No changes to publish.", self.out)
        self.assertEqual(len(self.runs()), 1)  # the no-op run is not recorded

    def test_plan_change_before_writing_stops_and_asks_again(self):
        FakeJira.feeds = [BEFORE, AFTER]  # the plan changes between the preview and the confirmed write
        ask, prompts = asker("y", "n")
        code = self.run_sync(ask)
        self.assertEqual(code, 0)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(FakeConfluence.writes, [])  # the first y did not authorise the changed plan
        self.assertIn("The plan changed since the preview", "\n".join(self.out))
        self.assertEqual(self.runs(), [])

    def test_changed_plan_is_published_only_after_a_second_explicit_y(self):
        FakeJira.feeds = [BEFORE, AFTER]
        ask, prompts = asker("y", "y")
        self.assertEqual(self.run_sync(ask), 0)
        self.assertEqual(len(prompts), 2)
        self.assertEqual([w[0] for w in FakeConfluence.writes], ["create"])
        self.assertEqual(len(self.runs()), 1)

    def test_publish_failure_is_recorded_with_exit_5(self):
        FakeConfluence.fail_create = True
        ask, _ = asker("y")
        code = self.run_sync(ask)
        self.assertEqual(code, 5)
        runs = self.runs()
        self.assertEqual([r["status"] for r in runs], ["error"])
        self.assertIn("publish failed", "\n".join(self.err))

    def test_credentials_are_never_printed(self):
        ask, _ = asker("n")
        self.run_sync(ask)
        everything = "\n".join(self.out + self.err)
        for secret in ("SECRET-JIRA-TOKEN", "SECRET-CONF-TOKEN", "tester@example.test"):
            self.assertNotIn(secret, everything)

    def test_missing_credentials_publish_nothing_and_do_not_prompt(self):
        ask, prompts = asker("y")
        code = sync.run_sync(self.profile, {}, self.out.append, self.err.append, ask)
        self.assertEqual(code, 4)
        self.assertEqual(prompts, [])
        self.assertEqual(FakeConfluence.writes, [])


if __name__ == "__main__":
    unittest.main()
