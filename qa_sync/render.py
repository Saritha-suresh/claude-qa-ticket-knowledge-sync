"""Rendering: pure functions from the processed model to Markdown text (FR-05, 10, 18, 19, 26, NFR-03).

Nothing here reads or writes the disk. Output is deterministic: sorted, no timestamps, LF only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .classify import natural_key
from .grouping import view_card_id
from .models import INDEX_MARKER, NOT_FOUND, TYPES, RenderedFile, card_marker, ticket_marker
from .validate import MASK, TRUNCATED

_TOKENS = re.compile(r"(" + re.escape(MASK) + "|" + re.escape(TRUNCATED) + ")")
_SPECIAL = re.compile(r"[\\&<>\[\]`|]")
STATE_LABELS = {"no_blocker": "No blocker (declared)", "not_recorded": "Blocker not recorded",
                "open": "Open", "verified": "Verified"}


def esc(value) -> str:
    """Make ticket text inert: single line, HTML and link syntax neutralised (FR-19)."""
    flat = re.sub(r"\s+", " ", value if value is not None else NOT_FOUND).strip() or NOT_FOUND
    parts = _TOKENS.split(flat)
    return "".join(p if i % 2 else _SPECIAL.sub(lambda m: "\\" + m.group(0), p) for i, p in enumerate(parts))


def or_nf(value) -> str:
    return esc(value) if value else NOT_FOUND


@dataclass(frozen=True)
class RunInfo:
    input_name: str
    sha256: str
    scope: object
    total: int


@dataclass(frozen=True)
class Summary:
    read: int
    documented: int
    skipped: int
    review: int
    open_blockers: int
    cards: int


def documented(classification, held_keys):
    """Routed tickets that get a page, grouped by type, in stable order."""
    return {t: [x for x in classification.routed[t] if x.key not in held_keys] for t in TYPES}


def held_text(info) -> str:
    """Needs Review wording for a ticket whose type changed since its page was written (FR-27)."""
    text = f"type change: was {info.old_type}, now {info.new_type or 'not recognised'}; "
    text += f"old page {info.old_path} left unchanged"
    if info.new_type:
        text += "; new page not written; excluded from Fix Card grouping"
    if info.note:
        text += "; " + info.note
    return text


def review_entries(classification, held):
    """(key, text) for every Needs Review item, sorted by key."""
    entries = {}
    for item in classification.review:
        entries.setdefault(item.key, []).append(item.detail)
    for key, info in held.items():
        entries.setdefault(key, []).append(held_text(info))
    return [(k, entries[k]) for k in sorted(entries, key=natural_key)]


def summarize(classification, held, cards, total) -> Summary:
    docs = documented(classification, set(held))
    open_keys = [t.key for ts in docs.values() for t in ts if classification.views[t.key].state == "open"]
    return Summary(read=total, documented=sum(len(v) for v in docs.values()),
                   skipped=len(classification.skipped), review=len(review_entries(classification, held)),
                   open_blockers=len(open_keys), cards=len(cards))


def _blocker_lines(view, card_link):
    lines = ["", "## Blocker", "", f"- **State:** {STATE_LABELS[view.state]}"]
    if view.state in ("open", "verified"):
        lines += [f"- **System:** {or_nf(view.system)}", f"- **Error:** {or_nf(view.error)}"]
    if view.state == "verified":
        lines += [f"- **Fix Card:** {card_link}"]
    if view.state == "open":
        if view.missing:
            lines.append("- **Missing for verification:** " + ", ".join(view.missing))
        lines.append(f"- **Reason:** {esc(view.reason)}")
    return lines


def render_ticket(ticket, work_type, view, cards) -> RenderedFile:
    cid = view_card_id(view)
    link = f"[{cid}](../fixes/{cid}.md)" if cid in cards else ""
    heading = f"{ticket.key}: {esc(ticket.title)}" if ticket.title else ticket.key
    lines = [ticket_marker(ticket.key, work_type), f"# {heading}", "",
             f"- **Source key:** {ticket.key}", f"- **Type:** {work_type}",
             f"- **Work completed:** {esc(ticket.work_completed)}",
             f"- **Learning:** {esc(ticket.learning)}",
             f"- **Environment:** {esc(ticket.environment)}",
             f"- **Scenario:** {esc(ticket.scenario)}",
             f"- **Test data reference:** {ticket.test_data_ref}"]
    lines += _blocker_lines(view, link)
    return RenderedFile(f"{work_type}/{ticket.key}.md", "\n".join(lines) + "\n")


def render_card(card, type_of) -> RenderedFile:
    lines = [card_marker(card.card_id), f"# Verified Fix Card {card.card_id}", "",
             f"- **System:** {esc(card.system)}", f"- **Error:** {esc(card.error)}",
             f"- **Confirmed cause:** {esc(card.cause)}", "", "## Fix", ""]
    if card.fixes_differ:
        lines += ["**Needs Review: differing fixes.** Tickets sharing this card recorded different fixes. "
                  "Each is kept with its source ticket; none was chosen.", ""]
        lines += [f"- **{m.key}:** {esc(m.fix)}" for m in card.members]
    else:
        lines += [esc(card.members[0].fix), "", "Recorded by: " + ", ".join(m.key for m in card.members)]
    lines += ["", "## Verification", ""] + [f"- **{m.key}:** {esc(m.verification)}" for m in card.members]
    lines += ["", "## Linked tickets", ""]
    lines += [f"- [{m.key}](../{type_of[m.key]}/{m.key}.md)" for m in card.members]
    return RenderedFile(f"fixes/{card.card_id}.md", "\n".join(lines) + "\n")


def render_index(classification, held, cards, info: RunInfo) -> RenderedFile:
    docs = documented(classification, set(held))
    s = summarize(classification, held, cards, info.total)
    lines = [INDEX_MARKER, "# QA Knowledge Index", "",
             f"- **Input:** {esc(info.input_name)} (sha256 {info.sha256[:12]})"]
    if info.scope:
        lines.append(f"- **Scope:** {esc(info.scope)}")
    lines += [f"- **Tickets read:** {s.read}", f"- **Documented:** {s.documented}",
              f"- **Skipped (not Done):** {s.skipped}", f"- **Needs Review:** {s.review}",
              f"- **Open blockers:** {s.open_blockers}", f"- **Fix Cards:** {s.cards}"]
    for work_type in TYPES:
        lines += ["", f"## {work_type.capitalize()}", ""]
        rows = [f"- [{t.key}]({work_type}/{t.key}.md)" + (f": {esc(t.title)}" if t.title else "")
                for t in docs[work_type]]
        lines += rows or ["- none"]
    lines += ["", "## Needs Review", ""]
    entries = review_entries(classification, held)
    lines += [f"- {key}: {'; '.join(esc(x) for x in texts)}" for key, texts in entries] or ["- none"]
    lines += ["", "## Skipped (not Done)", ""]
    lines += [f"- {t.key}: status {esc(t.status)}" for t in classification.skipped] or ["- none"]
    lines += ["", "## Open blockers", ""]
    open_rows = [f"- {t.key} ({wt}): {or_nf(classification.views[t.key].error)}"
                 for wt in TYPES for t in docs[wt] if classification.views[t.key].state == "open"]
    lines += open_rows or ["- none"]
    lines += ["", "## Fix Cards", ""]
    card_rows = []
    for cid, card in cards.items():
        flag = " **Needs Review: differing fixes**" if card.fixes_differ else ""
        card_rows.append(f"- [{cid}](fixes/{cid}.md): {esc(card.system)} / {esc(card.error)}; "
                         f"tickets {', '.join(m.key for m in card.members)}{flag}")
    lines += card_rows or ["- none"]
    return RenderedFile("index.md", "\n".join(lines) + "\n")


def render_all(classification, held, cards, info: RunInfo) -> list:
    """Write order: Fix Cards, ticket pages, then index.md last."""
    docs = documented(classification, set(held))
    type_of = {t.key: wt for wt in TYPES for t in docs[wt]}
    files = [render_card(card, type_of) for card in cards.values()]
    for work_type in TYPES:
        for ticket in docs[work_type]:
            files.append(render_ticket(ticket, work_type, classification.views[ticket.key], cards))
    files.append(render_index(classification, held, cards, info))
    return files
