"""Read-only Jira source: Jira REST-shaped issues -> qa_sync snapshot tickets.

Synthetic QA tickets carry their QA facts as `Label: value` lines in the description and a
`work-<type>` label. Only GET requests are ever made by the live reader.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.parse
import urllib.request

LINE = re.compile(r"^\s*([A-Za-z][A-Za-z ]{1,30}?)\s*:\s*(.*\S)?\s*$")
FIELDS = {"work type": "work_type", "work completed": "work_completed", "learning": "learning",
          "environment": "environment", "scenario": "scenario", "test data": "test_data_ref",
          "blocker": "blocker_flag", "blocker status": "b_status", "system": "b_system",
          "error": "b_error", "cause": "b_cause", "fix": "b_fix", "verification": "b_verification"}


class SourceError(Exception):
    pass


def adf_to_text(node) -> str:
    """Flatten Atlassian Document Format (or a plain string) to text, one block per line."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        inner = "".join(adf_to_text(c) for c in node.get("content", []))
        return inner + ("\n" if node.get("type") in ("paragraph", "heading", "listItem", "hardBreak") else "")
    if isinstance(node, list):
        return "".join(adf_to_text(c) for c in node)
    return ""


def issue_to_ticket(issue: dict) -> dict:
    fields = issue.get("fields") or {}
    facts = {}
    for raw in adf_to_text(fields.get("description")).splitlines():
        match = LINE.match(raw)
        if match and match.group(1).strip().lower() in FIELDS:
            facts[FIELDS[match.group(1).strip().lower()]] = match.group(2) or ""
    work_type = facts.get("work_type")
    for label in fields.get("labels") or []:
        if label.lower().startswith("work-") and not work_type:
            work_type = label[5:]
    ticket = {"key": issue.get("key"), "status": (fields.get("status") or {}).get("name"),
              "work_type": work_type, "title": fields.get("summary")}
    for name in ("work_completed", "learning", "environment", "scenario", "test_data_ref"):
        if name in facts:
            ticket[name] = facts[name]
    blocker = {k[2:]: v for k, v in facts.items() if k.startswith("b_")}
    if blocker:
        ticket["blocker"] = blocker
    elif facts.get("blocker_flag", "").strip().lower() == "none":
        ticket["no_blocker"] = True
    return ticket


def issues_to_snapshot(issues, scope: str) -> dict:
    if not isinstance(issues, list):
        raise SourceError("issues must be a list")
    return {"partial": False, "scope": scope, "tickets": [issue_to_ticket(i) for i in issues]}


def load_issue_file(path) -> list:
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise SourceError(f"cannot read Jira issues from {path}: {exc}") from exc
    issues = data.get("issues") if isinstance(data, dict) else data
    if not isinstance(issues, list):
        raise SourceError("expected a list of issues or an object with an 'issues' list")
    return issues


class LiveJiraReader:
    """GET-only reader for Jira Cloud. Credentials come from the caller (never printed or stored)."""

    def __init__(self, base_url: str, email: str, token: str, transport=None):
        self.base_url = base_url.rstrip("/")
        self._auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()
        self._transport = transport or self._urlopen

    def _urlopen(self, url, headers):
        request = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - https base URL only
            return json.loads(response.read().decode("utf-8"))

    def search(self, jql: str, limit: int = 50) -> list:
        if not self.base_url.startswith("https://"):
            raise SourceError("Jira base URL must be https")
        query = urllib.parse.urlencode({"jql": jql, "maxResults": limit,
                                        "fields": "summary,status,labels,description"})
        try:
            data = self._transport(f"{self.base_url}/rest/api/3/search/jql?{query}",
                                   {"Authorization": self._auth, "Accept": "application/json"})
        except Exception as exc:  # network/auth failures must not leak headers
            raise SourceError(f"Jira read failed: {type(exc).__name__}") from exc
        return data.get("issues", [])
