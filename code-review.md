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
