# Verification (Stage 7)

Status: fixes CR-01..CR-05 and FR-21 amendment A2 approved by the user; committed locally in the Stage 6-7 commit (see git log). Date of runs: 2026-12-07, Windows 11, PowerShell.
Everything below was actually run in this session unless it is listed under "Unverified". Raw transcripts are in
`demo-output\evidence\` (git-ignored, regenerable with the commands below).

## 1. Test results

| Run | Command | Result |
|-----|---------|--------|
| Stage 5 baseline (commit `a895525`) | `python -m unittest discover -s tests -v` | **98 passed / 1 skipped** (99 test methods) |
| After Stage 6 fixes + FR-21 boundary test, Python 3.14.6 | same | Ran 109, OK (skipped=1), exit 0 |
| Same, Python 3.13.7 | same | Ran 109, OK (skipped=1), exit 0 |

109 = 99 (Stage 5) + 9 in `tests/test_robustness.py` (including the FR-21 64/65 boundary test) + 1 mock-only symlink logic test in `tests/test_plan.py`.
So the current count is **108 passed / 1 skipped** (earlier in Stage 6, before the boundary test: 107 passed / 1 skipped of 108). The "99 passed" figure is not used anywhere: 99 was the number of
methods, 98 of which passed.

The one skip is `test_IT_23_symlink_target_is_refused_when_symlinks_are_permitted`: `os.symlink` raises WinError 1314
(this account lacks the privilege).

### Test-ID reconciliation (runner vs. plan in `impl-plan.md`)

- Planned IDs: 39 defined DR IDs (DR-T01..DR-T40 except DR-T33, which was never defined) + 37 IT IDs (IT-01..IT-37) = 76.
- Checked against the verbose runner output and the test sources: IT-01..IT-37 all appear in a test method name; every
  defined DR ID appears in a method name, a method docstring, or a module docstring range (DR-T12 only in a
  docstring: "DR-T12: documents the limit"). DR-T33 appears nowhere, as intended.
- One method may cover several IDs (for example `test_IT_29_DR_T06_...`), so runner methods (109) do not equal IDs (76).
  The 17 extra methods that carry no plan ID are the Stage 6 additions and a few helper-level cases; an exact
  per-method table is in the verbose transcript `tests-verbose.txt`.
- Caveat: this reconciliation is a text match, not an automated coverage tool. It shows each ID is referenced by a
  test, not that each test fully proves the requirement.

## 2. Demos run through the real CLI

All commands were run from the repo root (`python -m qa_sync ...`). Output directories are under `demo-output\`.

| # | Scenario | Result |
|---|----------|--------|
| 01 | Preview `tickets-before.json --out demo-output\main` | exit 0, plan create 6; `demo-output\main` not created |
| 02 | Apply same | exit 0, create 6 |
| 03/04 | Preview/apply `tickets-after.json` | exit 0, create 1 / update 2 / unchanged 4 |
| 05 | Apply again | exit 0, create 0 / update 0 / unchanged 7 (idempotent) |
| 06 | Preview with `--out demo-output` (literal NFR-02 form) | exit 0, create 6, nothing written |
| 07 | Preview with default `--out` | exit 0, create 6 |
| 10-12 | Split then moved-cause fixtures | exit 0 each; original card kept for the remaining ticket; old card stale, unchanged |
| 20 | `tickets-partial.json --apply` | exit 2 ("partial snapshots are unsupported"), no output folder |
| 30 | Apply over handwritten `manual\DEMO-1.md` | exit 1, nothing written, handwritten file hash unchanged |
| 40/41 | Type change fixture | exit 0; new-type page held (not created), old page untouched, reported |
| 50-52 | Read-only target mid-apply | exit 2 with "NOT rolled back" report; re-run after clearing read-only: exit 0, create 0 / update 2 / unchanged 5 |
| 60 | `tickets-edge-cases.json` (EDGE-1..17) | exit 0, create 20 |
| 70 | 5,000-digit JSON number | exit 2, clean message, no traceback |

Main demo output tree (7 files): `index.md`, `automation\DEMO-2.md`, `automation\DEMO-3.md`,
`fixes\FIX-228b5835a583baa0.md`, `fixes\FIX-db725f4d2d375cd7.md`, `manual\DEMO-1.md`, `performance\DEMO-4.md`.
`git status --short demo-output` lists nothing (ignored).

### Output-content review (done 2026-12-07, by reading the files)

Read `demo-output\main\automation\DEMO-2.md`, `fixes\FIX-228b5835a583baa0.md`, `index.md` (and the Blocker section of
`performance\DEMO-4.md`), generated from `fixtures\tickets-after.json`, and compared them with the input JSON.
- Ticket page DEMO-2: every field (work completed, learning, environment, scenario, test data reference SYN-QA-2,
  blocker system and error) equals the input text; marker on line 1; links to its Fix Card; no extra input fields appear.
- Fix Card: one card for DEMO-2 and DEMO-3 (same system, error and cause). Fix text equals the input; each ticket's own
  verification line is kept and attributed to DEMO-2 and DEMO-3; both tickets are linked and the links resolve to
  `../automation/DEMO-n.md`.
- Index: counts are consistent with the input (6 read = 4 documented + 1 skipped DEMO-5 "In Progress" + 1 Needs Review
  DEMO-6 with `work_type` unknown); 0 open blockers; 2 Fix Cards listed with member tickets; links relative and correct.
- Wording: clear and stable. Observations (no change made): the ticket page shows the blocker state, system, error and
  card link but not the confirmed cause (the cause is on the Fix Card, as designed); the index shows the input file
  name and a short hash but no timestamp (by design, NFR-03).
- Not checked: how the Markdown renders in a Confluence or other Markdown viewer.


## 2b. Other checks requested on 2026-12-07

- **FR-21 amendment A2:** `requirements.md` FR-21 now allows keys up to 64 characters; longer keys are rejected with
  exit 2 before any write and never truncated. Tested at 64 and 65 characters (above).
- **DR-T12 is really tested:** `tests/test_validate.py::test_masking_is_best_effort` (docstring begins "DR-T12") runs
  `clean_text` on a plain passphrase and asserts it is not flagged as changed and still appears in the output. It
  passes in the verbose run. Its method name carries no ID, so a name-only search misses it.
- **docs/USER-STORY.docx:** it did not exist. Created now (2026-12-07, during Stage 6-7, not in Stage 1) by converting
  `docs/USER-STORY.md` with a throwaway standard-library script kept outside the project. Read back: the zip tests
  clean, `word/document.xml` parses, and its 4 paragraphs match the Markdown (title, "Proposed story, pending human
  approval.", story, minimum acceptance). Not opened in Microsoft Word, so Word compatibility is unverified. The
  "pending human approval" line is copied unchanged from the source.

## 3. NFR-02 output-path wording versus README

`requirements.md` NFR-02 (approved) shows the preview command as `... --out demo-output`. The README and demos use
`--out demo-output\main` because you directed that the main demo go to `demo-output/main` (impl-plan approval).
Both forms were run (demos 01 and 06) and both exit 0 with identical plans and no writes, so the NFR-02 acceptance
criterion (one documented preview command that exits 0) holds either way. NFR-02 is left unchanged by the user's decision.

## 4. Traceability (requirement -> where verified)

Per-ID test names are in `impl-plan.md`; modules below are the test files that cover each group.

| Requirement | Verified by |
|-------------|-------------|
| FR-01, FR-20, FR-21, FR-23 | `test_intake.py`, `test_validate.py`, `test_cli_input.py`, `test_robustness.py`; demos 20, 70. FR-21 (amended, A2): `test_FR_21_key_length_boundary_64_accepted_65_rejected_through_the_cli` (64 accepted; 65 exits 2 in apply and preview, nothing written) and `test_CR_05_overlong_key_is_rejected_before_any_write` |
| FR-02..FR-04 | `test_classify.py`; demos 01-02 (skipped DEMO-5 listed) |
| FR-05, FR-06, FR-22, FR-29 | `test_validate.py`, `test_render.py`; edge-case demo 60 |
| FR-07, FR-08, FR-11 | `test_classify.py`, `test_grouping.py` |
| FR-09, FR-10, FR-12, FR-26 | `test_grouping.py`, `test_render.py`; demos 10-12 |
| FR-13 | `test_apply_integration.py`; demos 02-04 |
| FR-14, FR-15 | `test_cli_preview.py`, `test_apply_integration.py`; demos 01, 06 |
| FR-16, FR-17 | `test_apply_integration.py`, `test_publish.py`; demos 05, 30 |
| FR-18, FR-19 | `test_render.py` (escaping, index) |
| FR-24 | fixtures present (`tickets-before/after`, edge, type-change, split, moved, partial, envelope, handwritten) |
| FR-25 | `test_meta.py` (no network imports); text search of `qa_sync/` found no socket/urllib/http/subprocess/environ use |
| FR-27, FR-28 | `test_plan.py`, `test_apply_integration.py`; demos 10-12, 40-41 |
| NFR-01 | imports are standard library only (static check); suite passes on 3.14.6 and 3.13.7; **3.10 unverified** |
| NFR-02 | section 3 above |
| NFR-03 | `test_render.py`, `test_apply_integration.py` (byte-identical reruns, LF, no timestamps); demo 05 |
| NFR-04 | `test_plan.py`, `test_publish.py`, `test_robustness.py`; **real symlink refusal unverified** (mock logic test only) |
| NFR-05 | `test_publish.py`; demos 30 and 50-52 |
| NFR-06 | each FR has at least one test (text-matched, section 1 caveat) |
| NFR-07 | `test_cli_input.py` message checks; demos 20, 70 |
| NFR-08 | n/a by approval (future enhancement, no claim made) |
| NFR-09 | Modules: largest is `render.py` at 171 lines, under the ~300 limit (`wc -l`) |
| NFR-10 | This file and `session-evidence.md` list only runs and tools that actually occurred |

## 5. Dependency and static checks actually run

- No third-party dependencies exist, so no dependency or vulnerability scan was applicable and none was run.
- Run: import listing of `qa_sync/` (stdlib only), text search for network/env/subprocess use (none in the package),
  text search for 3.11+-only syntax (none), `git status`/`git diff --stat`.
- Not run: linter, type checker, coverage tool, `pip audit`, secret scanner.

## 6. Unverified

1. Python 3.10 (not installed; `py -0p` lists only 3.14 and 3.13). PR check.
2. Real symlink refusal (IT-23 skipped; needs Developer Mode or an elevated shell). PR check.
3. Rendering of the Markdown in a real viewer, and opening USER-STORY.docx in Word.
4. Independent code review (single-session review only).

## 7. Remaining submission evidence

- PR checks: run the suite on Python 3.10, and run IT-23 with symlink privilege.
- Stage 8: `CHANGELOG.md` and `PR-DRAFT.md` (no remote exists, so no PR).
- Optional: run the suite on a real Python 3.10 and with symlink privilege, then update section 1 and 6.
- Session evidence: `session-evidence.md`.
