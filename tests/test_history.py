"""Publish failure history, planned vs completed counts, read-only preview and older-database migration (offline)."""
import hashlib
import json
import sqlite3
import sys
import unittest
from io import StringIO
from unittest import mock

from qa_hub import cli
from qa_hub.confluence import LocalSandbox, Page, PublishError
from qa_hub.dashboard import planned_of, render_dashboard
from qa_hub.hub import Item, apply_plan, record_publish
from qa_hub.store import Store
from tests.helpers import TempDirCase, tree_hashes
from tests.test_hub import BEFORE

OLD_SCHEMA = """
CREATE TABLE runs(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, mode TEXT NOT NULL,
  target TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL, tickets_read INTEGER NOT NULL,
  cards INTEGER NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL, unchanged INTEGER NOT NULL,
  message TEXT NOT NULL);
CREATE TABLE pages(card_id TEXT PRIMARY KEY, page_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
  version INTEGER NOT NULL, body_sha256 TEXT NOT NULL, ticket_keys TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE run_pages(run_id INTEGER NOT NULL REFERENCES runs(id), card_id TEXT NOT NULL, action TEXT NOT NULL,
  page_id TEXT, url TEXT, ticket_keys TEXT NOT NULL);
"""


def card_item(card, action="create", existing=None):
    return Item(card, action, ("KAN-%s" % card[-1],), f"Fix Card {card}", "<p>body</p>",
                hashlib.sha256(card.encode()).hexdigest(), existing)


class ScriptedTarget:
    """Each write consumes one scripted outcome: a Page for success, or an exception to raise."""
    kind = "live"

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.writes = []

    def _next(self, action, title):
        self.writes.append((action, title))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def create(self, title, body):
        return self._next("create", title)

    def update(self, page, body):
        return self._next("update", page.title)


def ok_page(title):
    return Page("1000", f"https://example.test/wiki/spaces/S/pages/1000/{title}", 1, title)


class FailureHistoryTests(TempDirCase):
    def setUp(self):
        self.store = Store(self.make_dir() / "h.sqlite3")
        self.addCleanup(self.store.close)

    def failure_then_record(self, items, target, planned):
        with self.assertRaises(PublishError) as ctx:
            apply_plan(items, target)
        record_publish(self.store, target_kind="live", source="s", analysis=mock.Mock(tickets_read=2),
                       planned=planned, error=ctx.exception)
        return ctx.exception

    def test_failure_on_the_first_write_records_error_with_planned_cards_and_no_completed_writes(self):
        items = [card_item("FIX-A1"), card_item("FIX-B2")]
        exc = self.failure_then_record(items, ScriptedTarget(PublishError("Confluence POST failed: Timeout")), 2)
        self.assertEqual(exc.failed_card, "FIX-A1")
        run = self.store.latest_run()
        self.assertEqual(run["status"], "error")
        self.assertEqual((planned_of(run), run["cards"], run["created"]), (2, 0, 0))
        self.assertIn("failed at FIX-A1 before any card was written", run["message"])
        self.assertEqual([(p["card_id"], p["action"]) for p in self.store.run_pages(run["id"])],
                         [("FIX-A1", "failed")])
        self.assertIsNone(self.store.page_for("FIX-A1"))  # a failed write stores no page mapping

    def test_failure_after_one_success_records_partial_and_says_nothing_was_rolled_back(self):
        items = [card_item("FIX-A1"), card_item("FIX-B2")]
        target = ScriptedTarget(ok_page("FIX-A1"), PublishError("Confluence PUT failed: HTTPError"))
        self.failure_then_record(items, target, 2)
        run = self.store.latest_run()
        self.assertEqual(run["status"], "partial")
        self.assertEqual((planned_of(run), run["cards"], run["created"]), (2, 1, 1))
        self.assertIn("1 of 2 planned card(s) written", run["message"])
        self.assertIn("not rolled back", run["message"])
        actions = {p["card_id"]: p["action"] for p in self.store.run_pages(run["id"])}
        self.assertEqual(actions, {"FIX-A1": "create", "FIX-B2": "failed"})
        self.assertEqual(self.store.page_for("FIX-A1")["page_id"], "1000")  # the completed write is mapped

        page = render_dashboard(self.store)
        self.assertIn("2 planned", page)
        self.assertIn("1 completed", page)
        self.assertIn("1 failed", page)
        self.assertIn('class="status partial"', page)

    def test_successful_publish_counts_planned_and_completed_equally(self):
        items = [card_item("FIX-A1"), card_item("FIX-B2")]
        results = apply_plan(items, ScriptedTarget(ok_page("a"), ok_page("b")))
        record_publish(self.store, target_kind="live", source="s", analysis=mock.Mock(tickets_read=2),
                       planned=2, results=results)
        run = self.store.latest_run()
        self.assertEqual((run["status"], planned_of(run), run["cards"], run["created"]), ("ok", 2, 2, 2))

    def test_os_error_from_the_local_sandbox_is_recorded_not_leaked(self):
        items = [card_item("FIX-A1")]
        exc = self.failure_then_record(items, ScriptedTarget(OSError(5, "disk full")), 1)
        self.assertIn("local write failed", str(exc))
        self.assertEqual(self.store.latest_run()["status"], "error")

    def test_programming_errors_stay_visible_and_are_not_recorded_as_publish_failures(self):
        with self.assertRaises(RuntimeError):
            apply_plan([card_item("FIX-A1")], ScriptedTarget(RuntimeError("bug in writer")))
        self.assertEqual(self.store.runs(), [])

    def test_first_write_failure_through_the_cli_exits_5_and_records_the_run(self):
        data = self.make_dir() / "d"
        out, err = StringIO(), StringIO()
        with mock.patch.object(LocalSandbox, "create", side_effect=PublishError("sandbox refused")), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            code = cli.main(["publish", "--jira-json", str(BEFORE), "--data-dir", str(data), "--approve"])
        self.assertEqual(code, 5)
        self.assertIn("not rolled back", err.getvalue())
        store = Store(data / "hub.sqlite3")
        try:
            run = store.latest_run()
            self.assertEqual((run["status"], planned_of(run), run["cards"]), ("error", 1, 0))
        finally:
            store.close()


class ReadOnlyPreviewTests(TempDirCase):
    def test_preview_with_existing_history_changes_no_bytes_and_creates_no_files(self):
        data = self.make_dir() / "d"
        data.mkdir()
        store = Store(data / "hub.sqlite3")
        store.record_run(mode="publish", target="live", source="s", status="ok", tickets_read=1, results=[])
        store.close()
        before = tree_hashes(data)
        db_bytes = (data / "hub.sqlite3").read_bytes()
        with mock.patch.object(sys, "stdout", StringIO()):
            code = cli.main(["preview", "--jira-json", str(BEFORE), "--data-dir", str(data)])
        self.assertEqual(code, 0)
        self.assertEqual(tree_hashes(data), before)
        self.assertEqual((data / "hub.sqlite3").read_bytes(), db_bytes)
        self.assertEqual(sorted(p.name for p in data.iterdir()), ["hub.sqlite3"])  # no -journal or -wal

    def test_preview_against_an_older_database_does_not_migrate_it(self):
        data = self.make_dir() / "d"
        data.mkdir()
        conn = sqlite3.connect(str(data / "hub.sqlite3"))
        conn.executescript(OLD_SCHEMA)
        conn.commit()
        conn.close()
        before = (data / "hub.sqlite3").read_bytes()
        with mock.patch.object(sys, "stdout", StringIO()):
            code = cli.main(["preview", "--jira-json", str(BEFORE), "--data-dir", str(data)])
        self.assertEqual(code, 0)
        self.assertEqual((data / "hub.sqlite3").read_bytes(), before)
        conn = sqlite3.connect(str(data / "hub.sqlite3"))
        try:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(runs)")]
        finally:
            conn.close()
        self.assertNotIn("planned_cards", columns)

    def test_preview_without_history_creates_no_database(self):
        data = self.make_dir() / "none"
        with mock.patch.object(sys, "stdout", StringIO()):
            code = cli.main(["preview", "--jira-json", str(BEFORE), "--data-dir", str(data)])
        self.assertEqual(code, 0)
        self.assertFalse(data.exists())

    def test_readonly_store_refuses_writes_and_never_creates_the_file(self):
        path = self.make_dir() / "missing.sqlite3"
        with self.assertRaises(sqlite3.OperationalError):
            Store(path, readonly=True)
        self.assertFalse(path.exists())
        db = self.make_dir() / "h.sqlite3"
        Store(db).close()
        store = Store(db, readonly=True)
        self.addCleanup(store.close)
        with self.assertRaises(sqlite3.OperationalError):
            store.record_run(mode="publish", target="live", source="s", status="ok", tickets_read=0, results=[])


class OlderDatabaseTests(TempDirCase):
    def make_old_db(self):
        path = self.make_dir() / "old.sqlite3"
        conn = sqlite3.connect(str(path))
        conn.executescript(OLD_SCHEMA)
        conn.execute("INSERT INTO runs(started_at,mode,target,source,status,tickets_read,cards,created,updated,"
                     "unchanged,message) VALUES('2026-12-08T00:00:00+00:00','publish','live','s','ok',2,2,2,0,0,'')")
        conn.commit()
        conn.close()
        return path

    def test_readonly_open_of_an_older_database_reports_planned_from_completed(self):
        path = self.make_old_db()
        before = path.read_bytes()
        store = Store(path, readonly=True)
        try:
            run = store.latest_run()
            self.assertEqual(planned_of(run), 2)
            self.assertIn("Run #1", render_dashboard(store))
        finally:
            store.close()
        self.assertEqual(path.read_bytes(), before)  # reading an old database does not migrate it

    def test_writable_open_migrates_once_and_keeps_old_counts(self):
        path = self.make_old_db()
        Store(path).close()
        Store(path).close()  # second open: no second migration
        store = Store(path, readonly=True)
        try:
            run = store.latest_run()
            self.assertEqual((planned_of(run), run["cards"]), (2, 2))
        finally:
            store.close()


class CorruptSandboxPageTests(TempDirCase):
    """A corrupt or incomplete sandbox page file is a known sandbox failure: exit 5, one message, no traceback."""

    def setUp(self):
        self.data = self.make_dir() / "d"
        self.pages = self.data / "confluence-sandbox" / "pages"
        self.pages.mkdir(parents=True)

    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def corrupt(self, content, name="P0001.json"):
        (self.pages / name).write_bytes(content)

    def test_truncated_json_fails_publish_with_one_message_and_writes_nothing(self):
        self.corrupt(b'{"id": "P0001", "title": ')
        code, _, err = self.run_cli("publish", "--jira-json", str(BEFORE), "--data-dir", str(self.data), "--approve")
        self.assertEqual(code, 5)
        self.assertIn("P0001.json", err)
        self.assertIn("not valid JSON", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(sorted(p.name for p in self.pages.iterdir()), ["P0001.json"])  # nothing created
        store = Store(self.data / "hub.sqlite3")
        try:
            self.assertEqual(store.runs(), [])  # planning failed: no run
        finally:
            store.close()

    def test_truncated_json_fails_preview_without_traceback_or_writes(self):
        self.corrupt(b'{"id": ')
        before = tree_hashes(self.data)
        code, _, err = self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))
        self.assertEqual(code, 5)
        self.assertNotIn("Traceback", err)
        self.assertEqual(tree_hashes(self.data), before)

    def test_incomplete_page_object_is_reported_by_name(self):
        self.corrupt(b'{"id": "P0001", "title": "Fix Card X"}')
        code, _, err = self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))
        self.assertEqual(code, 5)
        self.assertIn("incomplete", err)
        self.assertNotIn("Traceback", err)

    def test_non_object_json_is_reported_as_incomplete(self):
        self.corrupt(b"[1, 2, 3]")
        code, _, err = self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))
        self.assertEqual(code, 5)
        self.assertIn("incomplete", err)

    def test_non_utf8_bytes_are_reported_as_unreadable(self):
        self.corrupt(bytes([255, 254, 0]) + b'{"id": 1}')
        code, _, err = self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))
        self.assertEqual(code, 5)
        self.assertIn("unreadable", err)
        self.assertNotIn("Traceback", err)

    def test_a_corrupt_file_after_a_good_one_still_stops_the_whole_plan(self):
        good = {"id": "P0001", "title": "Other", "body": "<p/>", "parent_id": "SANDBOX-PARENT", "version": 1}
        (self.pages / "P0001.json").write_text(json.dumps(good), encoding="utf-8")
        self.corrupt(b"{", name="P0002.json")
        code, _, err = self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))
        self.assertEqual(code, 5)
        self.assertIn("P0002.json", err)

    def test_programming_errors_in_the_adapter_are_not_caught(self):
        good = {"id": "P0001", "title": "Other", "body": "<p/>", "parent_id": "SANDBOX-PARENT", "version": 1}
        (self.pages / "P0001.json").write_text(json.dumps(good), encoding="utf-8")  # so the adapter is reached
        with mock.patch("qa_hub.confluence.load_sandbox_page", side_effect=RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                self.run_cli("preview", "--jira-json", str(BEFORE), "--data-dir", str(self.data))

    def test_dashboard_page_route_returns_500_for_a_corrupt_file_over_http(self):
        import threading
        import urllib.error
        import urllib.request
        from qa_hub.dashboard import make_server
        db = self.data / "hub.sqlite3"
        Store(db).close()
        (self.pages / "P0001.json").write_bytes(b"{")
        server = make_server(db, self.data / "confluence-sandbox", port=0)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/page/P0001"
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(url, timeout=10)
        self.assertEqual(ctx.exception.code, 500)
        with ctx.exception as response:
            self.assertNotIn("Traceback", response.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
