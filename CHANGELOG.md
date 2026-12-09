# Changelog

All notable changes to this project. Dates are 2026-12-07 unless stated. Based on commit `77c61b7`.

## [qa_hub] - Unreleased (local branch, not pushed)

### Added
- `python -m qa_hub sync`: live preview, then publish only the previewed creates and updates after an explicit `y`.
  The plan is re-checked before writing; a changed plan is shown again and asks again.
- `python -m qa_hub demo`: read-only live preview from the gitignored local profile, then the dashboard on port 8766.
- Run history: `planned_cards` stored separately from completed `cards`; `failed` run pages; `partial` and `error`
  statuses with a message that says earlier writes were not rolled back.
- Read-only SQLite access for preview, demo, sync planning and the dashboard.
- Tests: `tests/test_history.py` (20), `tests/test_demo.py` (16), `tests/test_sync.py` (8).

### Fixed
- A corrupt, non-UTF-8 or incomplete sandbox page file exits 5 with one line naming the file, instead of a traceback.
- Preview and demo no longer create or migrate the SQLite database.
- A failed publish no longer records "0 card(s)" for a run that planned several cards.
- Jira `/browse/<KEY>` links use the Jira browser site, not the API gateway.

### Known limitations
- Live 409 conflicts and concurrent publishes are not exercised offline; there is no lock.
- Earlier writes are not rolled back after a failure; a re-run converges.
- A read failure during planning is not recorded in history.
- Sandbox: stale-version updates are not detected and page ids can be reused after deletion (QR-04, QR-05).

Test counts at this entry: 184 run, 183 passed, 1 skipped (IT-23, pre-existing symlink skip).

## [0.1.0] - Unreleased (first reviewable version)

### Added
- `qa_sync` package (Python standard library only): reads one synthetic Jira-style JSON snapshot and writes Markdown.
  - Routes Done tickets by explicit `work_type` to Manual, Automation or Performance pages; unknown type goes to
    Needs Review; non-Done tickets are skipped and listed.
  - Creates one Verified Fix Card per system + normalized error + confirmed cause, linking every matching ticket;
    unverified blockers stay Open.
  - Preview by default (writes nothing); `--apply` writes only inside `--out`; idempotent upsert; refuses to
    overwrite handwritten files; type changes and stale Fix Cards are held and reported, never deleted.
  - Field allowlist and best-effort credential masking; ticket text is treated as data and escaped.
  - Exit codes: 0 success, 1 refused overwrite, 2 invalid input, usage, unsafe path or write failure.
- Synthetic fixtures (`fixtures/`), including edge-case, split/moved-cause, type-change, partial and handwritten-file
  cases.
- Test suite (`python -m unittest discover -s tests -v`): 109 tests.
- Project documents: `requirements.md`, `architecture.md`, `design-review.md`, `impl-plan.md`, `code-review.md`,
  `verification.md`, `session-evidence.md`, `docs/USER-STORY.md` and `docs/USER-STORY.docx`.

### Changed (requirements)
- Amendment A1 (Stage 3): FR-27..FR-29 (type change, stale cards and complete snapshots, identity-field integrity).
- Amendment A2 (Stage 6): FR-21 now limits ticket keys to 64 characters; longer keys are rejected with exit 2
  before any write and are never truncated.

### Fixed (Stage 6 code review, all with regression tests)
- CR-01: huge numbers or deep nesting in the input no longer crash; clean exit 2.
- CR-02: very long ticket keys no longer crash sorting.
- CR-03: `status` text is now masked like other text.
- CR-04: lone surrogate characters no longer crash writing.
- CR-05: over-long keys and target paths beyond the Windows limit are refused before any write.

### Not included
- No live Jira or Confluence access or publishing. Offline Markdown export only.
