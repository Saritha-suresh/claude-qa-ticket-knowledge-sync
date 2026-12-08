"""Validation: structure, allowlist projection, best-effort masking (FR-06, FR-20..22, FR-28).

Only the approved fields are ever read from a ticket, so every other field is dropped
here and cannot reach a later stage. Credential masking is BEST EFFORT: the allowlist
and synthetic-only input are the mandatory controls.
"""
from __future__ import annotations

import re

from .intake import InputError
from .models import NOT_FOUND, Blocker, Snapshot, Ticket

KEY_RE = re.compile(r"[A-Z][A-Z0-9]+-[0-9]+", re.ASCII)
SYN_RE = re.compile(r"SYN-[A-Za-z0-9-]+", re.ASCII)
MAX_TEXT = 4000
MAX_KEY_LEN = 64  # keeps file names well inside Windows path limits (hardening beyond the FR-21 pattern)
TRUNCATED = " [truncated]"
MASK = "[REDACTED]"

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MASKERS = (
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|apikey|access[_-]?key)\b(\s*[=:]\s*)\S+"),
     r"\1\2" + MASK),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer " + MASK),
    (re.compile(r"\bAKIA[0-9A-Z]{12,}\b"), MASK),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), MASK),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), MASK),
)
_BLOCKER_FIELDS = ("system", "error", "cause", "fix", "verification")
_IDENTITY = ("system", "error", "cause")


def clean_text(value: str):
    """Sanitise control characters, mask credential-like text, truncate.

    Returns (text, masked_changed_text, truncated).
    """
    text = value.encode("utf-8", "replace").decode("utf-8")  # lone surrogates cannot be written or hashed
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CTRL.sub("", text)
    masked = text
    for pattern, replacement in _MASKERS:
        masked = pattern.sub(replacement, masked)
    changed = masked != text
    truncated = len(masked) > MAX_TEXT
    if truncated:
        masked = masked[:MAX_TEXT] + TRUNCATED
    return masked.strip(), changed, truncated


def _text(entry, name, label, warnings):
    """Read an optional free-text field. Returns (text or None, masked_changed)."""
    value = entry.get(name)
    if value is None:
        return None, False
    if not isinstance(value, str):
        warnings.append(f"{label}: field '{name}' has the wrong type; shown as {NOT_FOUND}")
        return None, False
    text, changed, truncated = clean_text(value)
    if truncated:
        warnings.append(f"{label}: field '{name}' was truncated to {MAX_TEXT} characters")
    if not text:
        return None, False
    return text, changed


def _blocker(entry, key, warnings):
    raw = entry.get("blocker")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        warnings.append(f"{key}: blocker is malformed; treated as not recorded")
        return None
    status = raw.get("status")
    if status is not None and not isinstance(status, str):
        warnings.append(f"{key}: blocker.status has the wrong type")
        status = None
    values, masked_identity = {}, False
    for name in _BLOCKER_FIELDS:
        text, changed = _text(raw, name, f"{key} blocker", warnings)
        values[name] = text
        if changed and name in _IDENTITY:
            masked_identity = True
    return Blocker(status=status.strip().casefold() if status else None,
                   identity_masked=masked_identity, **values)


def _ticket(entry, index, seen, errors, warnings):
    key = entry.get("key")
    if not isinstance(key, str) or len(key) > MAX_KEY_LEN or not KEY_RE.fullmatch(key):
        errors.append(f"entry #{index}: missing, invalid or too long 'key' (maximum {MAX_KEY_LEN} characters)")
        return None
    if key in seen:
        errors.append(f"entry #{index}: duplicate key {key}")
        return None
    seen.add(key)
    status = entry.get("status")
    status = clean_text(status)[0] if isinstance(status, str) else ""
    if not status:
        errors.append(f"{key}: 'status' is missing, blank or not a string")
        return None

    work_type = entry.get("work_type")
    if work_type is not None and not isinstance(work_type, str):
        warnings.append(f"{key}: field 'work_type' has the wrong type; routed to Needs Review")
        work_type = None
    title, _ = _text(entry, "title", key, warnings)
    fields = {}
    for name in ("work_completed", "learning", "environment", "scenario"):
        text, _ = _text(entry, name, key, warnings)
        fields[name] = text or NOT_FOUND

    ref = entry.get("test_data_ref")
    if ref is None:
        test_ref = NOT_FOUND
    elif isinstance(ref, str) and SYN_RE.fullmatch(ref.strip()):
        test_ref = ref.strip()
    else:
        test_ref = NOT_FOUND
        warnings.append(f"{key}: test_data_ref is not a valid synthetic reference; shown as {NOT_FOUND}")

    flag = entry.get("no_blocker")
    if flag is not None and not isinstance(flag, bool):
        warnings.append(f"{key}: field 'no_blocker' has the wrong type; ignored")
        flag = None
    blocker = _blocker(entry, key, warnings)
    if blocker is not None and flag:
        warnings.append(f"{key}: both a blocker and no_blocker were given; the blocker is used")
    return Ticket(key=key, status=status, work_type=(work_type or "").strip() or None,
                  title=title, no_blocker=bool(flag) and blocker is None, blocker=blocker,
                  test_data_ref=test_ref, **fields)


def validate_snapshot(data) -> Snapshot:
    """Validate a parsed snapshot. Raises InputError (exit 2) before anything is written."""
    warnings, scope = [], None
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        partial = data.get("partial")
        if partial is not None and not isinstance(partial, bool):
            raise InputError("'partial' must be true or false; partial snapshots are unsupported")
        if partial:
            raise InputError("snapshot is marked partial; partial snapshots are unsupported "
                             "(supply a complete snapshot)")
        entries = data.get("tickets")
        if not isinstance(entries, list):
            raise InputError("snapshot object must contain a 'tickets' list")
        raw_scope = data.get("scope")
        if isinstance(raw_scope, str):
            scope = clean_text(raw_scope)[0] or None
        elif raw_scope is not None:
            warnings.append("scope has the wrong type and was ignored")
    else:
        raise InputError("snapshot root must be a list of tickets or an object with a 'tickets' list")

    errors, seen, tickets = [], set(), []
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            errors.append(f"entry #{number}: not an object")
            continue
        ticket = _ticket(entry, number, seen, errors, warnings)
        if ticket is not None:
            tickets.append(ticket)
    if errors:
        raise InputError(errors)
    return Snapshot(tickets=tuple(tickets), scope=scope, warnings=tuple(warnings), total=len(entries))
