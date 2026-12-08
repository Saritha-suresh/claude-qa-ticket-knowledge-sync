"""Intake: read and JSON-parse the snapshot file. Judges no content (FR-01, FR-20)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .models import RawInput

MAX_BYTES = 5 * 1024 * 1024


class InputError(Exception):
    """Fatal input problem. Carries one or more safe messages (no raw field content)."""

    def __init__(self, messages):
        if isinstance(messages, str):
            messages = [messages]
        self.messages = list(messages)
        super().__init__("; ".join(self.messages))


def read_snapshot(path) -> RawInput:
    p = Path(path)
    if not p.exists():
        raise InputError(f"input file not found: {path}")
    if not p.is_file():
        raise InputError(f"input path is not a file: {path}")
    try:
        with open(p, "rb") as handle:
            raw = handle.read(MAX_BYTES + 1)
    except OSError as exc:
        raise InputError(f"cannot read input file {path}: {type(exc).__name__}")
    if len(raw) > MAX_BYTES:
        raise InputError(f"input file {path} is larger than {MAX_BYTES // (1024 * 1024)} MB")
    if not raw.strip():
        raise InputError(f"input file is empty: {path}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(f"input file {path} is not valid UTF-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"input file {path} is not valid JSON (line {exc.lineno}, column {exc.colno})")
    except (ValueError, RecursionError):  # e.g. a number with thousands of digits, or absurd nesting
        raise InputError(f"input file {path} cannot be parsed safely (oversized number or excessive nesting)")
    return RawInput(data=data, sha256=hashlib.sha256(raw).hexdigest(), name=p.name)
