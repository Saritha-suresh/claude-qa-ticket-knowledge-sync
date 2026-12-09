"""`python -m qa_hub demo`: read-only live preview from a local profile, then the dashboard.

Non-secret settings live in a gitignored profile (default live-demo.local.json). Credentials stay in the
environment variables the live commands already use (JIRA_*, CONFLUENCE_*). They are never written to the
profile and never printed. Nothing is published: the Confluence target is read-only (find only), no
browser is opened, and the dashboard reads the existing SQLite history.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from qa_sync.intake import InputError

from .confluence import LiveConfluence, PublishError, browser_url, jira_site_url
from .dashboard import make_server
from .hub import analyse, plan_sync
from .jira_source import LiveJiraReader, SourceError
from .store import Store

DEFAULT_PROFILE = "live-demo.local.json"
DEFAULT_PORT = 8766
ALLOWED = ("jql", "jira_web_url", "confluence_web_url", "space", "parent_id", "data_dir", "port")
REQUIRED = ("jql", "jira_web_url", "confluence_web_url", "space", "parent_id", "data_dir")
CREDENTIAL_ENV = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN",
                  "CONFLUENCE_BASE_URL", "CONFLUENCE_EMAIL", "CONFLUENCE_API_TOKEN")
SECRET_NAME = re.compile(r"(?i)token|secret|password|passwd|credential|auth|email")
# Atlassian API token prefix, written as an escape so this source never contains the literal string.
SECRET_VALUE = re.compile(r"A\x54ATT|BEGIN [A-Z ]*PRIVATE KEY")
JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


class ProfileError(Exception):
    pass


def load_profile(path) -> dict:
    """Read and validate the non-secret profile. Error messages name settings, never their values."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProfileError(f"profile not found: {path} (copy live-demo.example.json to {DEFAULT_PROFILE})")
    except (OSError, ValueError):
        raise ProfileError(f"profile is not readable JSON: {path}")
    if not isinstance(raw, dict):
        raise ProfileError("profile must be a JSON object")
    for name, value in raw.items():
        if SECRET_NAME.search(name) or (isinstance(value, str) and SECRET_VALUE.search(value)):
            raise ProfileError(f"refusing secret-like setting '{name}': keep credentials in environment variables")
        if name not in ALLOWED:
            raise ProfileError(f"unknown setting '{name}'")
    missing = [name for name in REQUIRED if not str(raw.get(name, "")).strip()]
    if missing:
        raise ProfileError("missing setting(s): " + ", ".join(missing))
    jira_site = jira_site_url(raw["jira_web_url"])
    if not jira_site:
        raise ProfileError("jira_web_url must be an https browser site URL (not an API gateway)")
    confluence_site = jira_site_url(raw["confluence_web_url"])
    if not confluence_site:
        raise ProfileError("confluence_web_url must be an https browser site URL (not an API gateway)")
    if not re.fullmatch(r"\d+", str(raw["parent_id"]).strip()):
        raise ProfileError("parent_id must be the numeric id of the approved Confluence parent page")
    if not re.fullmatch(r"[A-Za-z0-9_]+", str(raw["space"]).strip()):
        raise ProfileError("space must be the Confluence space key")
    port = raw.get("port", DEFAULT_PORT)
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ProfileError("port must be an integer from 1 to 65535")
    return {"jql": str(raw["jql"]).strip(), "jira_web_url": jira_site, "confluence_web_url": confluence_site,
            "space": str(raw["space"]).strip(), "parent_id": str(raw["parent_id"]).strip(),
            "data_dir": Path(raw["data_dir"]), "port": port}


def plan_live(profile, env, err, need_history=True):
    """Live, read-only plan for a loaded profile. Returns (issues, analysis, items) or an exit code."""
    missing = [name for name in CREDENTIAL_ENV if not env.get(name)]
    if missing:
        err("error: live configuration missing: " + ", ".join(missing)
            + " (set the environment variables; values are never printed)")
        return 4
    db = profile["data_dir"] / "hub.sqlite3"
    if need_history and not db.exists():
        err(f"error: no existing history at {db}; the demo does not create one")
        return 5
    try:
        issues = LiveJiraReader(env["JIRA_BASE_URL"], env["JIRA_EMAIL"], env["JIRA_API_TOKEN"]).search(profile["jql"])
        analysis = analyse(issues, f"jql: {profile['jql']}")
    except SourceError as exc:
        err(f"error: {exc}")
        return 5
    except InputError as exc:
        for message in exc.messages:
            err(f"error: {message}")
        return 2
    # Read-only target: LiveConfluence refuses every write unless allow_write is set, and it is not set here.
    target = LiveConfluence(env["CONFLUENCE_BASE_URL"], env["CONFLUENCE_EMAIL"], env["CONFLUENCE_API_TOKEN"],
                            profile["space"], profile["parent_id"], allow_write=False,
                            web_base=profile["confluence_web_url"])
    store = Store(db, readonly=True) if db.exists() else Store(":memory:")  # never create or migrate
    try:
        try:
            items = plan_sync(analysis, store, target, profile["jira_web_url"])
        except PublishError as exc:
            err(f"error: {exc}")
            return 5
    finally:
        store.close()
    return issues, analysis, items


def print_preview(profile, issues, items, out, title):
    site = profile["jira_web_url"]
    out(title)
    out(f"Source: jql: {profile['jql']}")
    out("Jira browser URLs:")
    for issue in issues:
        key = str(issue.get("key", ""))
        if JIRA_KEY.match(key):
            out(f"  {key}: {site}/browse/{key}")
        else:
            out("  (skipped a Jira key that is not a valid issue key)")
    out("Fix Cards:")
    if not items:
        out("  (no Fix Cards in this result)")
    for item in items:
        label = f"  {item.card_id} [{item.action}] {', '.join(item.keys)}:"
        if item.existing is None:
            out(f"{label} Not published yet")
        else:
            link = browser_url(item.existing.url, profile["confluence_web_url"])
            out(f"{label} {link}" if link else f"{label} (no browser URL)")


def run_demo(profile_path, env, out, err, serve=True) -> int:
    """Read-only live preview, then serve the dashboard (serve=False returns after printing)."""
    try:
        profile = load_profile(profile_path)
    except ProfileError as exc:
        err(f"error: {exc}")
        return 2
    planned = plan_live(profile, env, err)
    if isinstance(planned, int):
        return planned
    issues, _analysis, items = planned
    print_preview(profile, issues, items, out, "QA Knowledge Hub - LIVE DEMO (read-only preview: nothing is published, no browser is opened)")
    db = profile["data_dir"] / "hub.sqlite3"
    dashboard = f"http://127.0.0.1:{profile['port']}/"
    out(f"Dashboard: {dashboard}")
    if not serve:
        return 0
    try:
        server = make_server(db, profile["data_dir"] / "confluence-sandbox", profile["port"],
                             profile["confluence_web_url"])
    except OSError as exc:
        err(f"error: cannot start the dashboard on port {profile['port']}: {exc.strerror or type(exc).__name__}")
        return 5
    out("Dashboard running on 127.0.0.1 (Ctrl+C to stop). Browser not opened.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
