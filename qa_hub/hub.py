"""Hub orchestration: Jira issues -> qa_sync pipeline -> per-card sync plan -> (approved) publish.

Reuses qa_sync validation/redaction, classification and grouping unchanged. Card identity is the
qa_sync card id (system + error + cause), so a changed verification updates the same page, and a
changed cause yields a different card (existing qa_sync behaviour).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from qa_sync.classify import classify
from qa_sync.grouping import build_cards
from qa_sync.intake import InputError
from qa_sync.validate import validate_snapshot

from .confluence import PublishError, page_title, render_body
from .jira_source import issues_to_snapshot


@dataclass(frozen=True)
class Item:
    card_id: str
    action: str  # create | update | unchanged
    keys: tuple
    title: str
    body: str
    sha256: str
    existing: object = None  # Page or None


@dataclass(frozen=True)
class Analysis:
    tickets_read: int
    cards: dict
    warnings: tuple
    review: tuple
    skipped: tuple


def analyse(issues, scope: str) -> Analysis:
    """Pure: run the qa_sync pipeline over Jira issues. Raises InputError on invalid input."""
    snapshot = validate_snapshot(issues_to_snapshot(issues, scope))
    cls = classify(snapshot.tickets)
    cards = build_cards(cls)
    return Analysis(snapshot.total, cards, tuple(snapshot.warnings),
                    tuple((r.key, r.detail) for r in cls.review), tuple(t.key for t in cls.skipped))


def plan_sync(analysis: Analysis, store, target, jira_base: str) -> list:
    """Read-only against the target (find only). Never writes."""
    items = []
    for card_id, card in analysis.cards.items():
        body = render_body(card, jira_base)
        sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
        title = page_title(card_id)
        row = store.page_for(card_id)
        existing = target.find(title)
        if existing is None:
            action = "create"  # nothing at target (a stale local row must not block recreation)
        elif row is not None and row["body_sha256"] == sha and row["page_id"] == existing.page_id:
            action = "unchanged"
        else:
            action = "update"
        items.append(Item(card_id, action, tuple(m.key for m in card.members), title, body, sha, existing))
    return items


def apply_plan(items, target):
    """Perform the writes. Returns result dicts for Store.record_run; raises PublishError with partial results."""
    results = []
    try:
        for item in items:
            page = item.existing
            if item.action == "create":
                page = target.create(item.title, item.body)
            elif item.action == "update":
                page = target.update(item.existing, item.body)
            results.append({"card_id": item.card_id, "action": item.action, "page": page,
                            "keys": list(item.keys), "body_sha256": item.sha256})
    except PublishError as exc:
        exc.partial = results
        raise
    return results


__all__ = ["Analysis", "Item", "analyse", "plan_sync", "apply_plan", "InputError", "PublishError"]
