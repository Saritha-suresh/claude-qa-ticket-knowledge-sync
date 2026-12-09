"""qa_hub CLI: preview | publish | history | dashboard.

Exit codes: 0 ok, 2 invalid input/usage, 3 publish requires --approve, 4 live configuration missing,
5 publish/read failure. `preview` never writes anything (no Confluence, no SQLite, no files).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from qa_sync.intake import InputError

from . import demo, sync
from .confluence import LiveConfluence, LocalSandbox, PublishError, browser_url, jira_site_url
from .dashboard import make_server, planned_of, render_dashboard
from .hub import analyse, apply_plan, plan_sync, record_publish
from .jira_source import LiveJiraReader, SourceError, load_issue_file
from .store import Store

DEFAULT_JIRA_BASE = "https://example.invalid"


def out(text=""):
    sys.stdout.write(str(text).encode("ascii", "replace").decode("ascii") + "\n")


def err(text):
    sys.stderr.write(str(text).encode("ascii", "replace").decode("ascii") + "\n")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qa_hub", description="QA Knowledge Hub (preview by default).")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("preview", "publish"):
        s = sub.add_parser(name)
        src = s.add_mutually_exclusive_group(required=True)
        src.add_argument("--jira-json", help="synthetic Jira issues file (offline source)")
        src.add_argument("--jql", help="read live from Jira with this JQL (GET only; needs JIRA_* env vars)")
        s.add_argument("--data-dir", default="hub-data", help="SQLite + sandbox folder (default hub-data)")
        s.add_argument("--live", action="store_true", help="target real Confluence (needs --approve and env vars)")
        s.add_argument("--parent-id", help="approved Confluence parent page id (required with --live)")
        s.add_argument("--space", help="Confluence space key (required with --live)")
        s.add_argument("--web-url", help="browser site URL for page links (default: CONFLUENCE_WEB_URL or JIRA_BASE_URL)")
        s.add_argument("--jira-web-url", help="Jira browser site URL for /browse/<KEY> links "
                                              "(default: JIRA_WEB_URL, else the Confluence site URL)")
        if name == "publish":
            s.add_argument("--approve", action="store_true", help="explicit approval to write to the target")
    dm = sub.add_parser("demo", help="read-only live preview from the local profile, then the dashboard")
    dm.add_argument("--profile", default=demo.DEFAULT_PROFILE,
                    help="non-secret local profile (gitignored; default live-demo.local.json)")
    sy = sub.add_parser("sync", help="live preview from the local profile; publish only after an explicit y")
    sy.add_argument("--profile", default=demo.DEFAULT_PROFILE,
                    help="non-secret local profile (gitignored; default live-demo.local.json)")
    h = sub.add_parser("history")
    h.add_argument("--data-dir", default="hub-data")
    d = sub.add_parser("dashboard")
    d.add_argument("--data-dir", default="hub-data")
    d.add_argument("--port", type=int, default=8765)
    d.add_argument("--web-url", help="browser site URL for page links (default: CONFLUENCE_WEB_URL or JIRA_BASE_URL)")
    d.add_argument("--once", metavar="HTML", help="write a static dashboard HTML file and exit")
    return p


def _env(*names):
    missing = [n for n in names if not os.environ.get(n)]
    return missing, {n: os.environ.get(n, "") for n in names}


def _source(args):
    if args.jira_json:
        return load_issue_file(args.jira_json), Path(args.jira_json).name, DEFAULT_JIRA_BASE
    missing, env = _env("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")
    if missing:
        raise KeyError(", ".join(missing))
    reader = LiveJiraReader(env["JIRA_BASE_URL"], env["JIRA_EMAIL"], env["JIRA_API_TOKEN"])
    return reader.search(args.jql), f"jql: {args.jql}", env["JIRA_BASE_URL"]


def _jira_web_base(args, api_base):
    """Jira site URL for /browse/<KEY> links. JIRA_BASE_URL (used for API requests, possibly the
    api.atlassian.com gateway) is only a last resort and is rejected if it is a gateway."""
    for candidate in (getattr(args, "jira_web_url", None), os.environ.get("JIRA_WEB_URL"),
                      os.environ.get("JIRA_BASE_URL") if not args.jira_json else None,
                      _web_base(args) if not args.jira_json else None, api_base):
        site = jira_site_url(candidate)
        if site:
            return site
    return None


def _web_base(args):
    """Site URL used for browser links. Never the API gateway; API requests keep CONFLUENCE_BASE_URL."""
    return getattr(args, "web_url", None) or os.environ.get("CONFLUENCE_WEB_URL") or os.environ.get("JIRA_BASE_URL")


def _target(args, data_dir, allow_write):
    if not args.live:
        return LocalSandbox(Path(data_dir) / "confluence-sandbox")
    missing, env = _env("CONFLUENCE_BASE_URL", "CONFLUENCE_EMAIL", "CONFLUENCE_API_TOKEN")
    if not args.parent_id:
        missing.append("--parent-id")
    if not args.space:
        missing.append("--space")
    if missing:
        raise KeyError(", ".join(missing))
    return LiveConfluence(env["CONFLUENCE_BASE_URL"], env["CONFLUENCE_EMAIL"], env["CONFLUENCE_API_TOKEN"],
                          args.space, args.parent_id, allow_write=allow_write, web_base=_web_base(args))


def _print_plan(analysis, items, target):
    out(f"Tickets read: {analysis.tickets_read}   Fix Cards: {len(analysis.cards)}   Target: {target.kind}")
    for key, detail in analysis.review:
        out(f"  needs review: {key}: {detail}")
    for item in items:
        out(f"  {item.action:<9} {item.card_id}  tickets: {', '.join(item.keys)}")
    for warning in analysis.warnings:
        out(f"  warning: {warning}")


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    if args.cmd == "sync":
        return sync.run_sync(args.profile, os.environ, out, err, input)
    if args.cmd == "demo":
        return demo.run_demo(args.profile, os.environ, out, err)
    if args.cmd == "history":
        store = Store(Path(args.data_dir) / "hub.sqlite3") if (Path(args.data_dir) / "hub.sqlite3").exists() else None
        for r in (store.runs(50) if store else []):
            out(f"#{r['id']} {r['started_at']} {r['mode']} {r['target']} {r['status']} "
                f"planned={planned_of(r)} completed={r['cards']} created={r['created']} updated={r['updated']} "
                f"unchanged={r['unchanged']}")
        return 0
    if args.cmd == "dashboard":
        Path(args.data_dir).mkdir(parents=True, exist_ok=True)
        store = Store(Path(args.data_dir) / "hub.sqlite3")
        if args.once:
            Path(args.once).write_text(render_dashboard(store, _web_base(args)), encoding="utf-8")
            out(f"wrote {args.once}")
            return 0
        server = make_server(Path(args.data_dir) / "hub.sqlite3", Path(args.data_dir) / "confluence-sandbox", args.port,
                             _web_base(args))
        out(f"Dashboard on http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    publishing = args.cmd == "publish"
    approved = publishing and args.approve
    data_dir = Path(args.data_dir)
    try:
        issues, source, jira_base = _source(args)
        target = _target(args, data_dir, allow_write=approved)
    except KeyError as exc:
        err(f"error: live configuration missing: {exc.args[0]} (set the environment variables; values are never printed)")
        return 4
    except SourceError as exc:
        err(f"error: {exc}")
        return 5
    try:
        analysis = analyse(issues, source)
    except InputError as exc:
        for message in exc.messages:
            err(f"error: {message}")
        return 2
    # Preview must not create anything, so use a throwaway in-memory view of history when no DB exists.
    db = data_dir / "hub.sqlite3"
    if publishing and approved:
        data_dir.mkdir(parents=True, exist_ok=True)
    if approved:
        store = Store(db)
    else:  # preview: never create or migrate the database
        store = Store(db, readonly=True) if db.exists() else Store(":memory:")
    try:
        try:
            items = plan_sync(analysis, store, target, _jira_web_base(args, jira_base))
        except PublishError as exc:
            err(f"error: {exc}")
            return 5
        out(f"QA Knowledge Hub - {'PUBLISH' if approved else 'PREVIEW (nothing is written)'}   source: {source}")
        _print_plan(analysis, items, target)
        if not publishing:
            return 0
        if not approved:
            err("approval required: re-run with --approve to publish (nothing was written).")
            return 3
        try:
            results = apply_plan(items, target)
        except PublishError as exc:
            record_publish(store, target_kind=target.kind, source=source, analysis=analysis, planned=len(items),
                           error=exc)
            err(f"error: publish failed: {exc}. Earlier writes were not rolled back; re-run to converge.")
            return 5
        run_id = record_publish(store, target_kind=target.kind, source=source, analysis=analysis,
                                planned=len(items), results=results)
        out(f"Recorded run #{run_id}.")
        for r in results:
            out(f"  {r['action']:<9} {r['card_id']} -> {(browser_url(r['page'].url, _web_base(args)) or r['page'].url) if r['page'] else '-'}")
        return 0
    finally:
        store.close()
