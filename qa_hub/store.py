"""SQLite run history and card-to-page mapping. Survives restarts; schema is created on open.

Counts in `runs`: `planned_cards` is what the plan intended to write (or, for a run that never reached the
write step, the cards that would have been written). `cards` is the number of cards whose action completed
(create, update or unchanged). `created`, `updated` and `unchanged` count completed actions. A run that failed
has one `run_pages` row with action `failed` for the card whose write failed; it is not counted in `cards`.

Read-only use: `Store(path, readonly=True)` opens an existing file with SQLite `mode=ro`. It never creates
the file, runs schema statements or migrates. Preview and plan steps use it.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, mode TEXT NOT NULL,
  target TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL, tickets_read INTEGER NOT NULL,
  cards INTEGER NOT NULL, planned_cards INTEGER, created INTEGER NOT NULL, updated INTEGER NOT NULL,
  unchanged INTEGER NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pages(
  card_id TEXT PRIMARY KEY, page_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
  version INTEGER NOT NULL, body_sha256 TEXT NOT NULL, ticket_keys TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS run_pages(
  run_id INTEGER NOT NULL REFERENCES runs(id), card_id TEXT NOT NULL, action TEXT NOT NULL,
  page_id TEXT, url TEXT, ticket_keys TEXT NOT NULL);
"""

COMPLETED = ("create", "update", "unchanged")


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path, clock=now_utc, readonly=False):
        self.readonly = readonly and str(path) != ":memory:"
        if self.readonly:
            uri = Path(path).resolve().as_uri() + "?mode=ro"
            self.conn = sqlite3.connect(uri, uri=True)
        else:
            self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        if not self.readonly:
            self.conn.executescript(SCHEMA)
            self._migrate()
        self.clock = clock

    def _migrate(self):
        """Databases written before planned_cards existed: every stored run then planned exactly what it wrote."""
        columns = [row["name"] for row in self.conn.execute("PRAGMA table_info(runs)")]
        if "planned_cards" not in columns:
            with self.conn:
                self.conn.execute("ALTER TABLE runs ADD COLUMN planned_cards INTEGER")
                self.conn.execute("UPDATE runs SET planned_cards = cards")

    def close(self):
        self.conn.close()

    def page_for(self, card_id):
        return self.conn.execute("SELECT * FROM pages WHERE card_id=?", (card_id,)).fetchone()

    def record_run(self, *, mode, target, source, status, tickets_read, results, message="", planned=None):
        """results: dicts {card_id, action, page, keys, body_sha256}; action 'failed' marks the card whose write
        failed. `planned` is the number of cards the plan intended to write; it defaults to the completed count."""
        if self.readonly:
            raise sqlite3.OperationalError("record_run on a read-only store")
        completed = [r for r in results if r["action"] != "failed"]
        count = lambda a: sum(1 for r in results if r["action"] == a)
        planned_cards = len(completed) if planned is None else planned
        with self.conn:
            run_id = self.conn.execute(
                "INSERT INTO runs(started_at,mode,target,source,status,tickets_read,cards,planned_cards,created,"
                "updated,unchanged,message) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (self.clock(), mode, target, source, status, tickets_read, len(completed), planned_cards,
                 count("create"), count("update"), count("unchanged"), message)).lastrowid
            for r in results:
                page, keys = r.get("page"), json.dumps(r["keys"])
                self.conn.execute("INSERT INTO run_pages VALUES(?,?,?,?,?,?)",
                                  (run_id, r["card_id"], r["action"],
                                   page.page_id if page else None, page.url if page else None, keys))
                if page and r["action"] in COMPLETED:
                    self.conn.execute(
                        "INSERT INTO pages VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(card_id) DO UPDATE SET "
                        "page_id=excluded.page_id,url=excluded.url,title=excluded.title,"
                        "version=excluded.version,body_sha256=excluded.body_sha256,"
                        "ticket_keys=excluded.ticket_keys,updated_at=excluded.updated_at",
                        (r["card_id"], page.page_id, page.url, page.title, page.version,
                         r["body_sha256"], keys, self.clock()))
        return run_id

    def latest_run(self):
        return self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()

    def runs(self, limit=20):
        return self.conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def run_pages(self, run_id):
        return self.conn.execute("SELECT * FROM run_pages WHERE run_id=? ORDER BY card_id", (run_id,)).fetchall()
