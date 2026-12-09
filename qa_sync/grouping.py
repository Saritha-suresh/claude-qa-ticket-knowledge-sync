"""Grouping: Fix Cards from verified, groupable blockers (FR-08..10, 12, 26, 27)."""
from __future__ import annotations

import hashlib
import json

from .classify import natural_key, norm
from .models import FixCard, Member


def card_id(system, error, cause) -> str:
    """FIX- plus 16 hex chars of SHA-256 over the JSON of the normalised triple (FR-12)."""
    triple = [norm(system), norm(error), norm(cause)]
    digest = hashlib.sha256(json.dumps(triple, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return "FIX-" + digest.hexdigest()[:16]


def view_card_id(view):
    """Card a view would belong to, or None if it is not groupable."""
    return card_id(view.system, view.error, view.cause) if view.groupable else None


def build_cards(classification, held_keys=frozenset()) -> dict:
    """Group routed, non-held tickets whose blocker is Verified and groupable."""
    groups = {}
    for work_type in classification.routed:
        for ticket in classification.routed[work_type]:
            view = classification.views[ticket.key]
            if ticket.key in held_keys or not view.groupable:
                continue
            groups.setdefault(view_card_id(view), []).append((ticket.key, view))
    cards = {}
    for cid, items in groups.items():
        items.sort(key=lambda item: natural_key(item[0]))
        first = items[0][1]
        members = tuple(Member(key, view.fix, view.verification) for key, view in items)
        differ = len({norm(m.fix) for m in members}) > 1
        cards[cid] = FixCard(cid, first.system, first.error, first.cause, members, differ)
    seen = {}
    for cid, card in cards.items():  # distinct triples must never share an ID
        triple = (norm(card.system), norm(card.error), norm(card.cause))
        assert seen.setdefault(cid, triple) == triple, f"card id collision for {cid}"
    return dict(sorted(cards.items()))


def held_card_report(classification, held_keys, cards) -> dict:
    """For each held ticket: which card it would join and who remains (FR-27)."""
    report = {}
    for key in sorted(held_keys, key=natural_key):
        view = classification.views.get(key)
        cid = view_card_id(view) if view else None
        if cid is None:
            report[key] = "its blocker would not join a Fix Card"
            continue
        remaining = [m.key for m in cards[cid].members] if cid in cards else []
        if remaining:
            report[key] = f"would join {cid}; remaining members: {', '.join(remaining)}"
        else:
            report[key] = f"would join {cid}; no remaining members, so the card is not current (stale if on disk)"
    return report
