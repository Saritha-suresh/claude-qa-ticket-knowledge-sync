"""Classification: Done filter, explicit-type routing, Needs Review, blocker state (FR-02..04, 07, 11, 29)."""
from __future__ import annotations

import re
import unicodedata

from .models import TYPES, BlockerView, Classification, ReviewItem

PLACEHOLDERS = frozenset({"n/a", "na", "none", "unknown", "tbd", "todo", "-", "?", ""})
REQUIRED_FOR_VERIFIED = ("system", "error", "cause", "fix", "verification")


def norm(value) -> str:
    """NFKC, trim, case-fold, collapse whitespace. Digits, punctuation and words are kept."""
    text = unicodedata.normalize("NFKC", value or "")
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_missing(value) -> bool:
    return value is None or norm(value) in PLACEHOLDERS


def natural_key(key: str):
    prefix, _, number = key.rpartition("-")
    digits = number.lstrip("0")  # numeric order without int(), which fails on thousands of digits
    return prefix, len(digits), digits, number


def blocker_view(ticket) -> BlockerView:
    blocker = ticket.blocker
    if blocker is None:
        return BlockerView(state="no_blocker" if ticket.no_blocker else "not_recorded")
    values = {name: getattr(blocker, name) for name in REQUIRED_FOR_VERIFIED}
    missing = tuple(name for name in REQUIRED_FOR_VERIFIED if is_missing(values[name]))
    base = dict(values, state="open", missing=missing)
    if blocker.identity_masked:
        return BlockerView(reason="identity field contained masked content; not grouped", **base)
    if blocker.status != "verified":
        return BlockerView(reason="blocker is not verified", **base)
    if missing:
        return BlockerView(reason="verified blocker is incomplete", **base)
    return BlockerView(state="verified", groupable=True, **{k: v for k, v in values.items()})


def classify(tickets) -> Classification:
    routed = {name: [] for name in TYPES}
    skipped, review, views = [], [], {}
    for ticket in sorted(tickets, key=lambda t: natural_key(t.key)):
        if ticket.status != "Done":
            skipped.append(ticket)
            continue
        work_type = (ticket.work_type or "").casefold()
        if work_type not in routed:
            review.append(ReviewItem(ticket.key, "type", "work_type is missing or not recognised; no page written"))
            continue
        routed[work_type].append(ticket)
        views[ticket.key] = blocker_view(ticket)
        if ticket.blocker is not None and ticket.blocker.identity_masked:
            review.append(ReviewItem(ticket.key, "masked",
                                     "identity field contained masked content; blocker not grouped"))
    return Classification(routed=routed, skipped=tuple(skipped), review=tuple(review), views=views)
