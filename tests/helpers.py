"""Shared test helpers (standard library only)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def fixture_path(name: str) -> Path:
    return FIXTURES / name


def load_fixture(name: str):
    return json.loads(fixture_path(name).read_text(encoding="utf-8"))


def _force_remove(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


class CliResult:
    def __init__(self, completed):
        self.code = completed.returncode
        self.out = completed.stdout
        self.err = completed.stderr


def run_cli(*args) -> CliResult:
    """Run the real entry point: python -m qa_sync ... from the project root."""
    completed = subprocess.run([sys.executable, "-m", "qa_sync", *map(str, args)], cwd=str(ROOT),
                               capture_output=True, text=True, encoding="utf-8")
    return CliResult(completed)


def tree_hashes(directory) -> dict:
    """Relative posix path -> sha256 for every file under directory (empty if absent)."""
    base = Path(directory)
    if not base.exists():
        return {}
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(base.rglob("*")) if p.is_file()}


class TempDirCase(unittest.TestCase):
    def make_dir(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="qa_sync_test_"))
        self.addCleanup(shutil.rmtree, path, onerror=_force_remove)
        return path

    def write_input(self, directory: Path, name: str, content) -> Path:
        path = directory / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        elif isinstance(content, str):
            path.write_text(content, encoding="utf-8", newline="")
        else:
            path.write_text(json.dumps(content), encoding="utf-8", newline="")
        return path


def build(data, held=None):
    """Run the pure pipeline in-process: returns (snapshot, classification, cards, rendered)."""
    from qa_sync.classify import classify
    from qa_sync.grouping import build_cards
    from qa_sync.render import RunInfo, render_all
    from qa_sync.validate import validate_snapshot
    held = held or {}
    snapshot = validate_snapshot(data)
    cls = classify(snapshot.tickets)
    cards = build_cards(cls, frozenset(held))
    info = RunInfo("tickets-test.json", "ab" * 32, snapshot.scope, snapshot.total)
    return snapshot, cls, cards, render_all(cls, held, cards, info)


def rendered_map(rendered) -> dict:
    return {f.path: f.text for f in rendered}
