# Changelog

All notable changes to this project. Dates are 2026-12-07 unless stated. Based on commit `77c61b7`.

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
