"""Publication: the only module that writes files (FR-15, FR-25, NFR-05).

Each file is written atomically (temp file, then os.replace). The run as a whole is NOT atomic:
if a write fails, earlier files stay on disk and the failure report says exactly which.
"""
from __future__ import annotations

import os
from pathlib import Path

from .models import PublishReport
from .plan import check_target


class Publisher:
    """Interface so a future, separately approved adapter can be added. Only the local one ships."""

    def publish(self, items, out_root) -> PublishReport:  # pragma: no cover - interface
        raise NotImplementedError


class GuardChangedError(OSError):
    """A target stopped being safe to write between planning and writing."""


def _marker_of(content: bytes) -> str:
    return content.split(b"\n", 1)[0].decode("utf-8")


class LocalMarkdownPublisher(Publisher):
    def publish(self, items, out_root) -> PublishReport:
        out_root = Path(out_root)
        todo = [i for i in items if i.action in ("create", "update")]
        written, cleanup_failures = [], []
        for index, item in enumerate(todo):
            try:
                self._write_one(out_root, item, cleanup_failures)
            except OSError as exc:
                return PublishReport(written=tuple(written),
                                     failed=(item.path, type(exc).__name__, str(exc)),
                                     not_attempted=tuple(i.path for i in todo[index + 1:]),
                                     cleanup_failures=tuple(cleanup_failures))
            written.append(item.path)
        return PublishReport(written=tuple(written), cleanup_failures=tuple(cleanup_failures))

    @staticmethod
    def _write_one(out_root: Path, item, cleanup_failures) -> None:
        action, reason = check_target(out_root, item.path, _marker_of(item.content), item.content)
        if action == "refused":
            raise GuardChangedError(f"target no longer safe to write: {reason}")
        target = out_root / item.path
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.parent / f".{target.name}.qa_sync.tmp"
        try:
            with open(temp, "wb") as handle:
                handle.write(item.content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
        except BaseException:
            try:
                if temp.exists():
                    temp.unlink()
            except OSError:
                cleanup_failures.append(temp.relative_to(out_root).as_posix())
            raise
