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
    """Read-only against the target (find only) and read-only against the store. Never writes."""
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
    """Perform the writes in plan order. Returns result dicts for Store.record_run.

    On a known failure (PublishError, or OSError from the local sandbox) it stops at the first failing card and
    raises PublishError with `partial`: the completed results, then one `failed` entry for the card whose write
    failed. Earlier writes stay in place; nothing is rolled back. Other exceptions are programming errors and
    propagate unchanged."""
    results = []
    for item in items:
        page = item.existing
        try:
            if item.action == "create":
                page = target.create(item.title, item.body)
            elif item.action == "update":
                page = target.update(item.existing, item.body)
        except PublishError as exc:
            _fail(exc, results, item, str(exc))
        except OSError as exc:
            _fail(exc, results, item, f"local write failed: {type(exc).__name__}")
        results.append({"card_id": item.card_id, "action": item.action, "page": page,
                        "keys": list(item.keys), "body_sha256": item.sha256})
    return results


def _fail(cause, results, item, message):
    results.append({"card_id": item.card_id, "action": "failed", "page": None,
                    "keys": list(item.keys), "body_sha256": item.sha256})
    error = PublishError(message)
    error.partial = list(results)
    error.failed_card = item.card_id
    raise error from cause


def record_publish(store, *, target_kind, source, analysis, planned, results=None, error=None):
    """Record one publish run. Success: status ok. A known failure after the write step is recorded as
    `partial` when some writes completed, otherwise `error`. Nothing is rolled back."""
    if error is None:
        return store.record_run(mode="publish", target=target_kind, source=source, status="ok",
                                tickets_read=analysis.tickets_read, results=results, planned=planned)
    partial = list(getattr(error, "partial", []))
    written = sum(1 for r in partial if r["action"] in ("create", "update"))
    failed = getattr(error, "failed_card", "unknown card")
    if written:
        status = "partial"
        message = (f"{written} of {planned} planned card(s) written before the failure at {failed}: {error}. "
                   "Earlier writes were not rolled back.")
    else:
        status = "error"
        message = f"failed at {failed} before any card was written: {error}."
    return store.record_run(mode="publish", target=target_kind, source=source, status=status,
                            tickets_read=analysis.tickets_read, results=partial, planned=planned, message=message)


__all__ = ["Analysis", "Item", "analyse", "plan_sync", "apply_plan", "record_publish", "InputError", "PublishError"]
