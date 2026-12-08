"""Command line entry point: orchestrates intake -> validate -> classify -> group -> render -> plan -> publish.

Exit codes: 0 success (warnings allowed), 1 refused overwrite of a handwritten file,
2 invalid input, usage or other fatal error (including a write failure during --apply).
"""
from __future__ import annotations

import argparse
import dataclasses
import re
import sys

from . import plan as planner
from .classify import classify
from .grouping import build_cards, held_card_report
from .intake import InputError, read_snapshot
from .models import TYPES
from .publish import LocalMarkdownPublisher
from .render import RunInfo, held_text, render_all, review_entries, summarize
from .validate import validate_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qa_sync",
        description="Convert a synthetic Jira JSON snapshot into local Markdown knowledge pages. "
                    "Preview by default; nothing is written unless --apply is given.")
    parser.add_argument("--input", required=True, help="path to the synthetic snapshot JSON file")
    parser.add_argument("--out", default="demo-output", help="output directory (default: demo-output)")
    parser.add_argument("--apply", action="store_true",
                        help="write files into --out (default is preview: nothing is written)")
    return parser


def emit(line: str = "", stream=None) -> None:
    stream = stream or sys.stdout
    encoding = getattr(stream, "encoding", None) or "utf-8"
    stream.write(line.encode(encoding, "replace").decode(encoding, "replace") + "\n")


def flat(value) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


def _print_summary(args, raw, snapshot, cls, held, cards, plan, out_root):
    mode = "APPLY" if args.apply else "PREVIEW (nothing is written)"
    s = summarize(cls, held, cards, snapshot.total)
    emit(f"QA Ticket-to-Knowledge Sync - {mode}")
    emit(f"Input:  {flat(raw.name)} ({snapshot.total} tickets read)")
    emit(f"Output: {out_root}")
    docs = {t: sum(1 for x in cls.routed[t] if x.key not in held) for t in TYPES}
    emit("Routed: " + ", ".join(f"{t} {docs[t]}" for t in TYPES))
    emit(f"Skipped (not Done): {s.skipped}")
    for t in cls.skipped:
        emit(f"  - {t.key} (status: {flat(t.status)})")
    emit(f"Needs Review: {s.review}")
    for key, texts in review_entries(cls, held):
        emit(f"  - {key}: {flat('; '.join(texts))}")
    emit(f"Open blockers: {s.open_blockers}")
    for t in TYPES:
        for ticket in cls.routed[t]:
            view = cls.views[ticket.key]
            if view.state == "open" and ticket.key not in held:
                emit(f"  - {ticket.key}: {flat(view.error or 'Not Found')}")
    emit(f"Fix Cards: {s.cards}")
    for cid, card in cards.items():
        flag = "  ** Needs Review: differing fixes **" if card.fixes_differ else ""
        emit(f"  - {cid}: tickets {', '.join(m.key for m in card.members)}{flag}")
    emit(f"Stale Fix Cards (left unchanged, not in the index): {len(plan.stale)}")
    for item in plan.stale:
        emit(f"  - {item.card_id} ({item.path})")
    warnings = list(snapshot.warnings)
    warnings += [f"leftover temp file {t} (not deleted)" for t in plan.temp_files]
    emit(f"Warnings: {len(warnings)}")
    for text in warnings:
        emit(f"  - {flat(text)}")
    emit("Plan: " + ", ".join(f"{a} {plan.count(a)}" for a in ("create", "update", "unchanged", "refused")))
    for item in plan.items:
        reason = f" ({item.reason})" if item.reason else ""
        emit(f"  {item.action:<9} {item.path}{reason}")


def _print_failure(report) -> None:
    path, error, _ = report.failed
    emit("ERROR: a write failed during --apply. The run was NOT rolled back.", sys.stderr)
    emit(f"  Written ({len(report.written)}): {', '.join(report.written) or 'none'}", sys.stderr)
    emit(f"  Failed: {path} ({error})", sys.stderr)
    emit(f"  Not attempted ({len(report.not_attempted)}): {', '.join(report.not_attempted) or 'none'}", sys.stderr)
    for leftover in report.cleanup_failures:
        emit(f"  Could not remove temp file: {leftover}", sys.stderr)
    emit("  Files listed under Written remain on disk. Fix the cause and re-run; the output is "
         "deterministic, so a re-run converges.", sys.stderr)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        raw = read_snapshot(args.input)
        snapshot = validate_snapshot(raw.data)
        out_root = planner.resolve_out(args.out, args.input)
    except InputError as exc:
        for message in exc.messages:
            emit(f"error: {message}", sys.stderr)
        return 2
    except planner.OutError as exc:
        emit(f"error: {exc}", sys.stderr)
        return 2

    cls = classify(snapshot.tickets)
    held = planner.scan_type_changes(out_root, cls)
    cards = build_cards(cls, frozenset(held))
    notes = held_card_report(cls, [k for k in held if k in cls.views], cards)
    held = {k: dataclasses.replace(v, note=notes.get(k, "")) for k, v in held.items()}
    info = RunInfo(raw.name, raw.sha256, snapshot.scope, snapshot.total)
    rendered = render_all(cls, held, cards, info)
    plan = planner.build_plan(out_root, rendered, planner.scan_stale(out_root, set(cards)),
                              planner.scan_temp_files(out_root))
    _print_summary(args, raw, snapshot, cls, held, cards, plan, out_root)

    if plan.count("refused"):
        emit("REFUSED: at least one target is a handwritten or foreign file and is never overwritten. "
             "Nothing was written.", sys.stderr)
        return 1
    if not args.apply:
        return 0
    report = LocalMarkdownPublisher().publish(plan.items, out_root)
    if not report.ok:
        _print_failure(report)
        return 2
    emit(f"Applied: {len(report.written)} file(s) written.")
    return 0
