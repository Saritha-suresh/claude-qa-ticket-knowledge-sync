# Code review (Stage 6)

Status: CR-01..CR-05 approved by the user on 2026-12-07; the 64-character key limit approved as FR-21 amendment A2.
Scope: `qa_sync/` and `tests/` as committed in `a895525`, plus the Stage 6 fixes (committed in the Stage 6-7 commit).
Baseline before review: 99 test methods = 98 passed / 1 skipped (Stage 5). After fixes and the FR-21 boundary test: 109 methods = 108 passed / 1 skipped.

## How this review was done (and what it was not)

- Method: a single-reviewer static read of the code against `requirements.md` (FR-01..FR-29, NFR-01..NFR-10), followed by
  targeted experiments through the real CLI and a field-type fuzz test.
- No separate reviewer agent, skill, hook or connector was used. This is the same session that wrote the code, so it is
  not an independent review. An independent read is still recommended before submission.
- "Dependency checks actually run": none against third-party packages, because the project has none (Python standard
  library only). No `pip`, vulnerability scanner or linter was run. What was run is listed in `verification.md`.

## Findings (all confirmed by reproduction, all fixed)

| ID | Severity | File | Problem | Fix | Regression test |
|----|----------|------|---------|-----|-----------------|
| CR-01 | High (crash, traceback instead of exit 2; violates FR-21/NFR error handling) | `qa_sync/intake.py` | A JSON file with a 5,000-digit number or very deep nesting raised `ValueError`/`RecursionError` that was not caught. | Catch `(ValueError, RecursionError)` and raise `InputError` ("cannot be parsed safely"), exit 2, nothing written. | `test_CR_01_huge_number_and_deep_nesting_are_clean_input_errors` |
| CR-02 | Medium (crash) | `qa_sync/classify.py` | Natural-sort key converted the ticket number with `int()`, which fails for very long digit strings. | `natural_key` now compares `(prefix, len(digits), digits, number)` with leading zeros stripped; no `int()`. | `test_CR_02_very_long_keys_do_not_crash_sorting` |
| CR-03 | Medium (data handling, FR-22 allowlist/masking) | `qa_sync/validate.py` | `status` text was kept as-is, so a secret-looking value in `status` could reach output unmasked. | `status` now goes through `clean_text` (masking, truncation). | `test_CR_03_status_text_is_masked_before_it_reaches_output` |
| CR-04 | Medium (crash) | `qa_sync/validate.py` | Text containing a lone surrogate could not be encoded to UTF-8 on write. | `clean_text` first round-trips with `encode("utf-8","replace")`. | `test_CR_04_lone_surrogate_text_is_replaced_not_fatal` |
| CR-05 | Low-Medium (unsafe path/robustness) | `qa_sync/validate.py`, `qa_sync/plan.py` | An extremely long key produced a path beyond the Windows limit and a failure mid-apply. | Keys limited to `MAX_KEY_LEN = 64`; plan refuses targets over `MAX_PATH_CHARS = 240` before any write. | `test_CR_05_overlong_key_is_rejected_before_any_write`, `test_CR_05_path_longer_than_the_windows_limit_is_refused_in_the_plan` |

Also added: `test_every_field_with_junk_values_never_raises_unexpectedly` and `test_wrong_root_types_never_raise_unexpectedly`
(field-type fuzz; no further defect found), and a mock-only symlink logic test in `tests/test_plan.py`.

### Requirement amendment A2

`MAX_KEY_LEN = 64` (CR-05) was not in FR-21. The user approved it on 2026-12-07 and FR-21 now states it: keys up to 64
characters; longer keys are rejected with exit 2 before any write and are never truncated. Boundary tests at 64 and 65.

## Requirements traceability result

Every FR and NFR was checked against code and tests; the full matrix is in `verification.md`. No requirement was found
unimplemented. Two items are only partly verifiable here (see "Unverified" below).

## Accepted observations (not defects, no change made)

1. Masking is best effort (decided in Stage 3). The field allowlist and synthetic-only input are the real controls.
   A plain passphrase is not masked; documented by DR-T12.
2. After a mid-apply write failure there is no rollback (FR as approved). The report lists written, failed and
   not-attempted files; a re-run converges (demo 50-52).
3. `design-review.md` says "40 tests"; only 39 DR IDs exist (DR-T33 was never defined). Recorded in `impl-plan.md`;
   the approved history is not rewritten.
4. Generated pages are LF; Git on this machine warns it may convert to CRLF in the working copy. Idempotence is
   judged on file bytes written by the tool, which the tests check.
5. `tests/test_robustness.py` docstring originally said CR-01..CR-03; corrected to CR-01..CR-05.

## Unverified

- Python 3.10: not installed here, so 3.10 compatibility is unverified. A text search of `qa_sync/` found no `tomllib`, `ExceptionGroup`, `except*` or `match` statement
  (3.11+/3.10-only syntax); this is a search, not a run on 3.10.
- Real symlink refusal (IT-23): `os.symlink` fails with WinError 1314 (privilege not held), so the real test is skipped.
  Only the mock-based logic test ran.
- Independent human or agent review: not done.

## Decisions recorded

User approved CR-01..CR-05 and amendment A2; NFR-02 left unchanged.

---

## Independent QA review of the qa_hub sync path (read-only subagent, then fixes)

Scope: approval gate, same-card update, separate-card creation and dashboard history in `qa_hub/` and `tests/`.
Method: one read-only review subagent (no edits, no Jira or Confluence calls, no server started, no publish). It read
the code and tests and ran the offline unit tests. Its findings were checked by reading the code before any fix.
This is the first independent read of the `qa_hub` layer; the `qa_sync` CRs above were written in the same session.

### Reviewer findings and status

| ID | Severity | File | Finding | Status |
|----|----------|------|---------|--------|
| QR-01 | High (misleading history) | `qa_hub/store.py`, `cli.py`, `sync.py` | On a failed publish `cards` was `len(partial results)`, so a 3-card publish that failed on the first write showed "0 card(s)" with no record of the 3 planned cards. No partial status existed. | Fixed. `planned_cards` is stored separately; `cards` counts completed actions only; a failed write is stored as a `failed` run page; status is `partial` when some writes completed, otherwise `error`. Tests: `tests/test_history.py` (first-write failure, failure after one success). |
| QR-02 | Medium (unrecorded failures) | `qa_hub/hub.py`, `confluence.py` | Known failures were not all recorded: a local `OSError` escaped without a run record and with a traceback. | Fixed for write-step failures: `PublishError` and `OSError` from `apply_plan` are recorded. Other exceptions are programming errors and still propagate unchanged (test: `test_programming_errors_stay_visible_...`). Still open: a read failure during planning (`find`) is not recorded because no publish was attempted; this is deliberate. |
| QR-03 | Medium (coverage) | `tests/` | No hub-level test for changed cause, 409 version conflict, stale update, non-`PublishError` failures, or the dashboard HTTP handler. | Partly fixed: first-write failure, failure after one success, `OSError`, programming-error propagation, and older-database migration are now tested. Open: changed cause at hub level, live 409 behaviour (needs a fake transport), and the `make_server` HTTP handler. |
| QR-04 | Low (sandbox only) | `qa_hub/confluence.py` `LocalSandbox.update` | Ignores the version it was given, so a concurrent sandbox edit is not detected. Live updates send version+1 and rely on Confluence to reject conflicts. | Open, not changed (outside this fix's scope). |
| QR-05 | Low (sandbox only, suspicion) | `qa_hub/confluence.py` `LocalSandbox.create` | Page id is `count+1`, so deleting an earlier page can make the next create overwrite an existing page file. Not reproduced. | Open, not changed (outside this fix's scope). |
| QR-06 | Low (suspicion) | `qa_hub/dashboard.py` `/page/` route | Serves stored body without escaping. Safe only because `render_body` escapes ticket text. Not exploited. | Open, not changed. |
| QR-07 | Low | `qa_hub/cli.py`, `demo.py` | Preview and demo opened the existing database through a writable `Store`, which runs schema statements and, on older databases, would migrate. | Fixed: preview, demo and sync planning open SQLite read-only (`mode=ro`) and never create or migrate. The dashboard also reads read-only. Test: `ReadOnlyPreviewTests`, including an older-schema database whose bytes must not change. |
| QR-08 | Low | `qa_sync/grouping.py` | Card-id collision check uses `assert`, which `python -O` removes. | Open, not changed (outside this fix's scope). |

Reviewer area verdicts (unchanged by the fixes): approval gate clean (no write without an explicit confirmed plan; the
plan is re-checked before writing); same-card update clean (unchanged decided by body hash and page id; updates
target the existing page at version+1); separate-card creation clean (card id from system, error and cause; an unfinished
ticket creates nothing).

### Checks run

| Check | Result |
|-------|--------|
| Reviewer: `python -m unittest discover -s tests -t .` | 164 run, OK, 1 skipped |
| Reviewer: `python -m unittest tests.test_sync` | 8 run, OK |
| Reviewer: `python -m unittest tests.test_hub` | 31 run, OK |
| Fix: `python -m unittest tests.test_history` | 12 run, OK |
| Fix: full offline suite `python -m unittest discover -s tests -t .` | 176 run, OK, 1 skipped (IT-23 symlink, pre-existing) |

Not run: live Jira or Confluence (out of scope), `python -O` behaviour, and the dashboard HTTP handler.
The migration test was checked by reasoning against the old writable open, not by running the old code.

### Follow-up: corrupt sandbox page files (second pass)

- Reproduced before the fix: a truncated `P0001.json` made `publish` and `preview` exit 1 with a Python traceback from
  `LocalSandbox.find` during planning.
- Fix: `qa_hub/confluence.py` `load_sandbox_page` is the single adapter-boundary reader. An unreadable, non-UTF-8,
  non-JSON or incomplete file becomes `PublishError` (exit 5, one line naming the file). Other exceptions still propagate.
  The dashboard `/page/` route uses the same reader and returns 500 for a corrupt file.
- Limitation kept on purpose: one corrupt page file stops planning for every card in that sandbox. It fails closed
  rather than guessing which page is current.
- Tests (`tests/test_history.py`, `CorruptSandboxPageTests`): truncated JSON on publish (exit 5, nothing written, no run
  recorded) and on preview (no writes); incomplete object; non-object JSON; non-UTF-8 bytes; a corrupt file after a good
  one; a programming error in the adapter still raises; the dashboard route over real HTTP returns 500 without a traceback.

Status of the review findings after both passes:

| ID | Status |
|----|--------|
| QR-01 card count on error runs | Fixed (planned vs completed; `failed` run page; `partial` status) |
| QR-02 unrecorded failures | Fixed for write-step failures; read failures during planning are deliberately not recorded |
| QR-03 coverage gaps | Partly fixed: first-write failure, failure after one success, OS error, programming errors, corrupt page file, older-database migration, `/page/` over HTTP. Open: changed cause at hub level, live 409, concurrent publishes |
| QR-04 sandbox stale version | Open (sandbox only) |
| QR-05 sandbox page id reuse | Open (sandbox only) |
| QR-06 unescaped `/page/` body | Open (suspicion; escaping relies on `render_body`) |
| QR-07 preview writes to SQLite | Fixed (read-only open; tests compare bytes, including an older-schema database) |
| QR-08 `assert` in grouping | Open (stripped under `python -O`) |

Checks, second pass: full offline suite `python -m unittest discover -s tests -t .`: 184 run, 183 passed, 1 skipped
(IT-23, pre-existing). `tests/test_history.py`: 20 run, OK.

