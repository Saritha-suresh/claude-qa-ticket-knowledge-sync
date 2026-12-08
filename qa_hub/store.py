"""SQLite run history and card-to-page mapping. Survives restarts; schema is created on open."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, mode TEXT NOT NULL,
  target TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL, tickets_read INTEGER NOT NULL,
  cards INTEGER NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
  unchanged INTEGER NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pages(
  card_id TEXT PRIMARY KEY, page_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
  version INTEGER NOT NULL, body_sha256 TEXT NOT NULL, ticket_keys TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS run_pages(
  run_id INTEGER NOT NULL REFERENCES runs(id), card_id TEXT NOT NULL, action TEXT NOT NULL,
  page_id TEXT, url TEXT, ticket_keys TEXT NOT NULL);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path, clock=now_utc):
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.clock = clock

    def close(self):
        self.conn.close()

    def page_for(self, card_id):
        return self.conn.execute("SELECT * FROM pages WHERE card_id=?", (card_id,)).fetchone()

    def record_run(self, *, mode, target, source, status, tickets_read, results, message=""):
        """results: list of dicts {card_id, action, page, keys, body_sha256}. One transaction."""
        count = lambda a: sum(1 for r in results if r["action"] == a)
        with self.conn:
            run_id = self.conn.execute(
                "INSERT INTO runs(started_at,mode,target,source,status,tickets_read,cards,created,updated,"
                "unchanged,message) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (self.clock(), mode, target, source, status, tickets_read, len(results), count("create"),
                 count("update"), count("unchanged"), message)).lastrowid
            for r in results:
                page, keys = r.get("page"), json.dumps(r["keys"])
                self.conn.execute("INSERT INTO run_pages VALUES(?,?,?,?,?,?)",
                                  (run_id, r["card_id"], r["action"], page.page_id if page else None,
                                   page.url if page else None, keys))
                if page and r["action"] in ("create", "update", "unchanged"):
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
