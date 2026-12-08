# Implementation Plan: QA Ticket-to-Knowledge Sync

**Status:** DRAFT for human approval (Stage 4). Nothing in this plan has been implemented, created or run. No code, tests or fixtures exist yet.
**Sources read:** `requirements.md` @ `920ff46` (FR-01..FR-29, NFR-01..NFR-10), `architecture.md` and `design-review.md` @ `738f5d6`. The working copies were confirmed identical to those commits.
**Test status:** every test named here is **planned, not written, not run**. Expected results below describe what must be true when the tests are eventually run; none has been observed.

## 0. Correction to earlier counts
`design-review.md` says "forty tests, DR-T01 to DR-T40". The document actually defines **39** distinct IDs: **DR-T33 was never defined** (the numbering jumps from T32 to T34). I did not catch this when I wrote the review. This plan maps all 39 and does not invent a DR-T33. The 39 DR tests are design-level; they do not by themselves cover every requirement (for example plain preview, plain handwritten-file refusal, routing). So the plan adds **implementation tests IT-01..IT-37**, derived from the acceptance criteria in `requirements.md`, to give each FR/NFR at least one test (NFR-06). IT tests are likewise planned, not run. Decision needed from you in section 11.

## 1. Approach
- Four checkpoints, each a small vertical increment that ends with a runnable command, a shown diff and your approval. Within a checkpoint the order is: write the tests and fixtures for a task, then the code, then run that task's tests.
- Checkpoint order follows data dependencies: validated data (CP1) feeds routing/grouping (CP2), which feeds rendering/plan/preview (CP3), which feeds guarded writes (CP4).
- A thin CLI exists from CP1 so exit-code tests (exit 2, no writes) can run end to end from the start; later checkpoints extend it.
- I will show the actual `git diff` for each checkpoint. I will not commit, push or open a PR without your explicit approval for that action. The scratch file `stage3-amendments.diff` and the starter files are left alone and unstaged.
- Python 3.10+ standard library and `unittest` only (NFR-01). Modules stay near or under ~300 lines (NFR-09). If `validate.py` approaches that, the sanitizing helper moves to `sanitize.py`, still inside validate's responsibility in `architecture.md`; I will record that in `code-review.md`.

## 2. Proposed file layout (to be created across checkpoints)
```
qa_sync/   __init__.py  __main__.py  cli.py  models.py  intake.py  validate.py
           classify.py  grouping.py  render.py  plan.py  publish.py
tests/     __init__.py  helpers.py  test_intake.py  test_validate.py  test_cli_input.py
           test_classify.py  test_grouping.py  test_render.py  test_plan.py
           test_cli_preview.py  test_publish.py  test_apply_integration.py
           test_meta.py
fixtures/  tickets-before.json  tickets-after.json  (existing, unchanged)
           tickets-edge-cases.json  tickets-envelope-complete.json  tickets-partial.json
           tickets-type-change.json  tickets-cause-split.json  tickets-cause-moved.json
           handwritten/manual/DEMO-1.md
README.md  (commands, limitations; created in CP3, finalized in CP4)
```
`demo-output/` is generated and already gitignored.

## 3. Synthetic fixtures (all new ones are created in the checkpoint that first needs them)
Everything is synthetic and obviously fake; credential-like strings use `EXAMPLE-NOT-REAL` values.

| Fixture | Content | Used for | Created in |
|---|---|---|---|
| `tickets-edge-cases.json` | About a dozen `EDGE-n` tickets: extra non-allowlisted fields (`raw_log`, `assignee`, `api_token`); `test_data_ref: prod-db-7`; placeholder cause `TBD`; two tickets with cause `unknown`; two tickets whose `error` differ only by a fake `token=` value; a masked token inside `fix`; missing `work_type`; `learning: 42`; `<script>` / link / "ignore previous instructions" text; two tickets with same system+error+cause but different `fix` | DR-T10, T11, T14 to T16, T26, T39, T40; IT-05, IT-13, IT-16, IT-21 | CP1 |
| `tickets-envelope-complete.json` | `{"partial": false, "scope": "demo", "tickets": [...]}` with the six DEMO tickets | DR-T37 (accepted case), IT-01 | CP1 |
| `tickets-partial.json` | `{"partial": true, "scope": "demo", "tickets": [...]}` (a subset) | DR-T37 (rejected, exit 2, no writes) | CP1 |
| `tickets-type-change.json` | Same as `tickets-before.json` but DEMO-2 `work_type` is `manual` | DR-T01 to T05, T34 | CP4 |
| `tickets-cause-split.json` | Same as `tickets-before.json` but **only DEMO-2's cause** is changed (new synthetic cause); DEMO-3 unchanged | DR-T35 | CP4 |
| `tickets-cause-moved.json` | Same as `tickets-before.json` but **DEMO-2 and DEMO-3** both carry the same new cause as in the split fixture | DR-T36 | CP4 |
| `handwritten/manual/DEMO-1.md` | A short synthetic handwritten page with no generated marker, copied into a temp output directory by the test | IT-32 (handwritten refusal), DR-T03 | CP4 |

Created at test time in a temp directory, not stored: malformed inputs (missing, empty, invalid JSON, wrong root, non-object entry, duplicate key, blank/non-string `status`, BOM file, 6 MB file, 5,000-character field, `partial: "yes"`), the pre-existing temp file (DR-T31), and the mid-apply failure state.

**Mid-apply failure (IT-34, IT-35, DR-T30).** Two forms, both planned: (1) a unit test replaces `os.replace` with a stub that raises `PermissionError` on the Nth call; (2) a real Windows integration test applies `tickets-before`, marks one existing generated page read-only, applies `tickets-after`, and expects `os.replace` to fail on that page. The test restores write permission in cleanup. Form 2 is Windows-specific and is skipped with a stated reason elsewhere. No test hook or environment switch is added to production code.

## 4. Checkpoint 1: Input validation and masking (with a thin CLI)
**Goal:** a snapshot is read, validated, allowlisted and masked, or rejected with exit 2, before anything else exists.

| Task | Files | Requirements | Test |
|---|---|---|---|
| 1.1 Package skeleton and frozen dataclasses | `qa_sync/__init__.py`, `models.py`, `tests/__init__.py`, `tests/helpers.py` | NFR-09 | import smoke test inside IT-07 |
| 1.2 Intake: UTF-8 (BOM tolerated), 5 MB cap, JSON parse, clear errors | `intake.py`, `tests/test_intake.py` | FR-01, FR-20, NFR-07 | IT-01, IT-03, IT-08, DR-T22, DR-T23 |
| 1.3 Root forms (list or `{partial?, scope?, tickets}`), `partial` check | `validate.py`, `tests/test_validate.py`, fixtures `tickets-envelope-complete.json`, `tickets-partial.json` | FR-20, FR-28 | DR-T37 |
| 1.4 Required fields: key regex, duplicates, non-blank string `status` | `validate.py` | FR-06, FR-20, FR-21 | IT-03, IT-04, DR-T38 |
| 1.5 Allowlist projection | `validate.py` | FR-05, FR-22 | DR-T10 |
| 1.6 Optional fields: `Not Found`, wrong-type warnings, malformed `blocker`, 4,000-char truncation, `test_data_ref` rule | `validate.py`, `tickets-edge-cases.json` | FR-06, FR-22 | IT-02, IT-05, DR-T20, DR-T21, DR-T24 |
| 1.7 Best-effort credential masking and per-identity-field "masked" flag | `validate.py` (or `sanitize.py`) | FR-22, FR-29 | DR-T11, DR-T12 (`test_masking_is_best_effort`) |
| 1.8 CLI skeleton: `--input`, `--out`, `--apply`, `--help`, exit 2 on validation or usage error, no writes | `cli.py`, `__main__.py`, `tests/test_cli_input.py` | FR-23, FR-20 | IT-06, and the exit-code assertions of IT-03, DR-T23, DR-T37, DR-T38 |
| 1.9 Stdlib-only and 3.10-compat static check | `tests/test_meta.py` | NFR-01 | IT-07 |

**DR tests in this checkpoint (10):** DR-T10, T11, T12, T20, T21, T22, T23, T24, T37, T38.
**IT tests (8):** IT-01 valid fixtures load with 6 tickets each; IT-02 missing/empty optional fields show `Not Found`; IT-03 file-level errors (missing file, empty file, invalid JSON, wrong root, non-object entry, duplicate key) exit 2 with no traceback; IT-04 key regex rejects `../../x`, `demo-1`, whitespace; IT-05 `test_data_ref` `SYN-QA-1` accepted, `prod-db-7`, empty and `SYN-` become `Not Found` with a warning; IT-06 `--help` documents the flags and an unknown flag exits 2; IT-07 imports are stdlib-only (`sys.stdlib_module_names`) and a deny-list of 3.11+ constructs (`tomllib`, `ExceptionGroup`, `typing.Self`, `datetime.UTC`, `except*`, `Path.walk`) is absent; IT-08 error messages name the file or key but do not echo raw field content.
**Test command:** `python -m unittest tests.test_intake tests.test_validate tests.test_cli_input tests.test_meta -v`
**Expected result:** all listed tests pass; each invalid-input case exits 2; no file is created in any output directory. The test count will be recorded from the real run, not assumed here.
**Caveat:** "no writes" is trivially true in this checkpoint because no writer exists; CP4 re-runs the same invalid inputs with `--apply` (IT-33).
**Exit gate:** show `git diff`/`git status`, run the command above, wait for your approval. A commit only if you authorize it.

## 5. Checkpoint 2: Ticket routing and Fix Card grouping
**Goal:** from validated tickets, produce routing decisions, blocker states and Fix Cards (pure functions, no disk).

| Task | Files | Requirements | Test |
|---|---|---|---|
| 2.1 Done filter and Skipped list | `classify.py`, `tests/test_classify.py` | FR-02 | IT-09 |
| 2.2 Routing by explicit `work_type`; Needs Review with reasons (incl. missing `work_type`) | `classify.py` | FR-03, FR-04 | IT-10, IT-11, DR-T39 |
| 2.3 Blocker states: declared none, not recorded, Open, Verified | `classify.py` | FR-07, FR-11 | IT-12, IT-13 |
| 2.4 Placeholder-as-missing; masked identity field makes a blocker "not groupable" | `classify.py` | FR-29 | DR-T14, DR-T15, DR-T16, DR-T26 (classification part), DR-T40 |
| 2.5 Normalization (NFKC, trim, case-fold, collapse) and JSON-encoded-triple hash ID | `grouping.py`, `tests/test_grouping.py` | FR-09, FR-12 | DR-T17, DR-T18, DR-T19, IT-14, IT-15 |
| 2.6 Card build, member list, per-ticket fix/verification, differing-fix flag | `grouping.py` | FR-08, FR-10 (model), FR-26 | IT-13, IT-16 |
| 2.7 Held-ticket exclusion and affected-card report (in memory) | `grouping.py` | FR-27 (unit level) | IT-17 |

**DR tests in this checkpoint (9):** DR-T14, T15, T16, T17, T18, T19, T26, T39, T40.
**IT tests (9):** IT-09 DEMO-5 skipped and listed; IT-10 DEMO-1 manual, DEMO-2/3 automation, DEMO-4 performance, case-insensitive types, title ignored; IT-11 DEMO-6, a missing type and `"Manual QA"` go to Needs Review with a reason; IT-12 the four blocker states render distinct values; IT-13 `tickets-before` gives exactly 1 card, DEMO-4 Open, a "verified" blocker missing `fix` is Open naming the field; IT-14 same system+error with a different cause gives 2 cards while DEMO-2/3 share one ID; IT-15 IDs are identical across repeated calls; IT-16 differing `fix` text is flagged with each fix kept under its key, identical fixes are not, DEMO-2/3 are not flagged; IT-17 held keys are excluded and the affected-card report names remaining members or "stale".
**Test command:** `python -m unittest tests.test_classify tests.test_grouping -v`
**Expected result:** all listed tests pass. DR-T26 and DR-T40 are completed end to end in the CLI only if a later checkpoint exposes them; here they assert the classification and grouping outcome. Placeholders and masked identity fields never produce a card.
**Exit gate:** show diff, run the command, wait for approval.

## 6. Checkpoint 3: Rendering, plan and preview
**Goal:** `python -m qa_sync --input ... --out ...` prints a full preview plan and writes nothing.

| Task | Files | Requirements | Test |
|---|---|---|---|
| 3.1 Ticket page and Fix Card rendering, marker, escaping, byte-exact LF | `render.py`, `tests/test_render.py` | FR-05, FR-10, FR-19, FR-26, NFR-03 | IT-18, IT-19, IT-21, IT-25 |
| 3.2 `index.md` (input base name, hash prefix, `scope`, held tickets in Needs Review, stale excluded) | `render.py` | FR-18, FR-27, FR-28 | IT-20, DR-T28 |
| 3.3 `plan.py`: path containment, `--out` guard, Create/Update/Unchanged/Refused | `plan.py`, `tests/test_plan.py` | FR-14, FR-15, FR-17, FR-21, NFR-04 | IT-23, IT-24, DR-T29 |
| 3.4 Held and Stale scans, temp-file report (read-only) | `plan.py` | FR-27, FR-28 | IT-27 |
| 3.5 Wire the pipeline into the CLI; summary with counts, warnings, review items | `cli.py`, `tests/test_cli_preview.py` | FR-04, FR-14, FR-18, FR-23 | IT-22, IT-26 |
| 3.6 README with the one preview and one test command, limitations stub | `README.md` | NFR-02 | IT-28 |

**DR tests in this checkpoint (2):** DR-T28, DR-T29. (DR-T10 and DR-T26 are re-checked here against rendered output, but their primary checkpoints are CP1 and CP2.)
**IT tests (11):** IT-18 pages contain the key, a source-key field and exactly the six approved fields; IT-19 page-to-card links resolve both ways; IT-20 the index lists all 6 fixture tickets correctly and its counts equal the plan counts; IT-21 `<script>`, a Markdown link and "ignore previous instructions" render inert; IT-22 **no-write preview**: the output directory is not created (or is byte-identical by listing plus hashes when it exists) and exit is 0; IT-23 `plan` marks a handwritten file, a marker for another key, a directory and (if permitted) a symlink as Refused; IT-24 a path resolving outside `--out` is rejected; IT-25 rendering twice gives identical bytes with no timestamps; IT-26 CLI preview on `tickets-before.json` exits 0 and shows Needs Review DEMO-6 and Skipped DEMO-5; IT-27 plan-level stale and held scans detect only generated files; IT-28 the README preview command is the documented one and runs with a temp `--out`.
**Test commands:** `python -m unittest tests.test_render tests.test_plan tests.test_cli_preview -v` and the preview: `python -m qa_sync --input fixtures\tickets-before.json --out demo-output`
**Expected result:** tests pass; the preview prints counts (6 read, 1 skipped, 1 Needs Review, 1 Fix Card) and per-file actions, exits 0, and `demo-output` does not exist afterwards. Those counts are derived from the fixture and must be confirmed by the real run.
**Notes:** symlink tests may need privileges and are skipped with a stated reason if the OS refuses; the skip is reported, not hidden.
**Exit gate:** show diff and the preview output, wait for approval.

## 7. Checkpoint 4: Guarded apply and failure reporting
**Goal:** `--apply` writes only validated, conflict-free plans, atomically per file, with honest failure reports.

| Task | Files | Requirements | Test |
|---|---|---|---|
| 4.1 `Publisher` interface and `LocalMarkdownPublisher`: binary write to `.<name>.qa_sync.tmp`, `os.replace`, fixed order (cards, pages, index), only Create/Update items | `publish.py`, `tests/test_publish.py` | FR-15, FR-25, NFR-03, NFR-05 | IT-30, IT-36, DR-T25 |
| 4.2 Abort-before-write on validation errors and Refused items; per-write guard re-check | `cli.py`, `publish.py` | FR-17, NFR-05 | IT-32, IT-33, DR-T03 |
| 4.3 Failure report: written / failed / not attempted, temp cleanup, exit 2, no rollback claim | `publish.py`, `cli.py` | NFR-05 | IT-34, IT-35, DR-T30, DR-T31 |
| 4.4 Upsert and idempotence | `publish.py`, `plan.py` | FR-13, FR-16 | IT-29, IT-31, DR-T27 |
| 4.5 Type-change hold end to end | `plan.py`, `classify.py`, fixture `tickets-type-change.json` | FR-27 | DR-T01, DR-T02, DR-T03, DR-T04, DR-T05, DR-T34 |
| 4.6 Stale cards and card rebuild end to end | `plan.py`, `render.py`, fixtures `tickets-cause-split.json`, `tickets-cause-moved.json` | FR-28 | DR-T06, DR-T07, DR-T08, DR-T09, DR-T35, DR-T36 |
| 4.7 Fixture-coverage check, network-import check, README finalization | `tests/test_meta.py`, `README.md`, `fixtures/handwritten/manual/DEMO-1.md` | FR-24, FR-25, NFR-02 | IT-37, DR-T32, DR-T13 |

**DR tests in this checkpoint (18):** DR-T01, T02, T03, T04, T05, T06, T07, T08, T09, T13, T25, T27, T30, T31, T32, T34, T35, T36.
**IT tests (9):** IT-29 `tickets-before` then `tickets-after` updates `performance/DEMO-4.md` in place, Open to Verified, cards 1 to 2, no duplicate page (the access-issue demo); IT-30 apply writes only under `--out` (a tree scan outside it finds nothing new); IT-31 a second apply reports 0 created and 0 updated with unchanged hashes; IT-32 the handwritten `manual/DEMO-1.md` stays byte-identical, exit 1, no other file created; IT-33 each invalid input from CP1 with `--apply` writes nothing; IT-34 stubbed `os.replace` failure on the Nth write gives the three-part report, no temp files and exit 2; IT-35 real read-only-page failure on Windows gives the same report, and after permission is restored a re-run converges; IT-36 only the local publisher exists and Held/Stale items are never passed to it; IT-37 the fixture set contains every case required by FR-24.
**Test commands:** `python -m unittest tests.test_publish tests.test_apply_integration tests.test_meta -v`, then the full suite `python -m unittest discover -s tests -v`
**Expected result:** all tests pass and the full suite is green. Applying `tickets-before` creates the Manual, Automation and Performance pages, one shared Fix Card (DEMO-2 and DEMO-3) and `index.md`. Applying `tickets-after` then updates DEMO-4 in place and adds its card. A repeat apply changes nothing. Specific file counts will be taken from the real run.
**Exit gate:** show diff, full suite output, apply output, wait for approval.

## 8. Mapping of all 39 DR tests to checkpoints
No test below has been run. "Primary" is the checkpoint where the complete test can first run end to end.

| DR test | What it checks (short) | Primary CP | Requirement |
|---|---|---|---|
| T01 | Type change holds new page, old page unchanged | 4 | FR-27 |
| T02 | Old page archived outside `--out`, re-run creates new page | 4 | FR-27 |
| T03 | Handwritten page at new path is Refused, nothing written | 4 | FR-17, FR-27 |
| T04 | Change to unknown type: old page untouched, listed once | 4 | FR-27 |
| T05 | Type change in preview writes nothing | 4 | FR-14, FR-27 |
| T06 | before then after: DEMO-4 gains a card, updated in place | 4 | FR-13, FR-28 |
| T07 | B moves cards: old card keeps A, new card has B | 4 | FR-28 |
| T08 | Sole member moves: old card stale, unchanged, not in index | 4 | FR-28 |
| T09 | Re-run of T08 is idempotent, nothing deleted | 4 | FR-16, FR-28 |
| T10 | Extra fields never reach output | 1 | FR-22 |
| T11 | Credential patterns masked | 1 | FR-22 |
| T12 | `test_masking_is_best_effort` documents the limit | 1 | FR-22 |
| T13 | README and architecture state "best effort" | 4 | FR-22 |
| T14 | Cause `TBD` stays Open | 2 | FR-29 |
| T15 | Two `unknown` causes do not share a card | 2 | FR-29 |
| T16 | "unknown" inside a real sentence still counts | 2 | FR-29 |
| T17 | Ambiguous delimiter pair gives different IDs | 2 | FR-09, FR-12 |
| T18 | HTTP 401 vs 403 are two cards | 2 | FR-09 |
| T19 | Full-width/ASCII variants give one card | 2 | FR-09 |
| T20 | Wrong-typed optional fields give `Not Found` | 1 | FR-06 |
| T21 | Malformed `blocker` gives "not recorded" plus warning | 1 | FR-06 |
| T22 | BOM file loads | 1 | FR-20 |
| T23 | 6 MB input exits 2 | 1 | FR-20 |
| T24 | 5,000-char field truncated with marker and warning | 1 | FR-06 |
| T25 | Output is LF-only; second apply updates nothing | 4 | NFR-03, FR-16 |
| T26 | Tokens differing only in masked text are not grouped | 2 | FR-29 |
| T27 | One changed ticket rewrites only its page, card, index | 4 | FR-16 |
| T28 | Index has input base name and hash prefix, no directory | 3 | FR-18 |
| T29 | `--out` of `qa_sync` or `C:\` exits 2, no writes | 3 | NFR-04 |
| T30 | Injected Nth-write failure: report, no temp files | 4 | NFR-05 |
| T31 | Pre-existing temp file reported, untouched | 4 | NFR-05 |
| T32 | No network modules imported | 4 | FR-25 |
| T33 | **Not defined** (numbering gap) | n/a | n/a |
| T34 | Held ticket excluded from grouping, affected-card report | 4 | FR-27 |
| T35 | Split: DEMO-2 moves, DEMO-3 stays on original card | 4 | FR-28 |
| T36 | Full move: original card stale, unchanged, not in index | 4 | FR-28 |
| T37 | Partial snapshot rejected (exit 2); `false` and bare list accepted | 1 | FR-28 |
| T38 | Missing/blank/non-string `status` exits 2 | 1 | FR-06, FR-20 |
| T39 | Missing `work_type` goes to Needs Review | 2 | FR-04 |
| T40 | Masked token in `fix` is masked and does not block grouping | 2 | FR-29 |

Count by checkpoint: CP1 = 10, CP2 = 9, CP3 = 2, CP4 = 18, total **39**.

## 9. Requirement coverage (every FR/NFR has at least one planned test)
FR-01 IT-01 | FR-02 IT-09 | FR-03 IT-10 | FR-04 IT-11, IT-26, DR-T39 | FR-05 IT-18 | FR-06 IT-02, DR-T20/21/24/38 | FR-07 IT-12 | FR-08 IT-13 | FR-09 IT-14, DR-T17/18/19 | FR-10 IT-19 | FR-11 IT-13 | FR-12 IT-15 | FR-13 IT-29 | FR-14 IT-22 | FR-15 IT-30 | FR-16 IT-31 | FR-17 IT-23, IT-32 | FR-18 IT-20 | FR-19 IT-21 | FR-20 IT-03, DR-T22/23 | FR-21 IT-04, IT-24 | FR-22 IT-05, DR-T10/11/12 | FR-23 IT-06 | FR-24 IT-37 | FR-25 IT-36, DR-T32 | FR-26 IT-16 | FR-27 IT-17, DR-T01..T05/T34 | FR-28 IT-27, DR-T06..T09/T35..T37 | FR-29 DR-T14/15/16/26/40.
NFR-01 IT-07 | NFR-02 IT-28 | NFR-03 IT-25, DR-T25 | NFR-04 IT-24, DR-T29 | NFR-05 IT-33, IT-34, IT-35, DR-T30 | NFR-06 traceability table in `verification.md` (Stage 7) | NFR-07 IT-08 | NFR-08 none by design | NFR-09 reviewed in `code-review.md` (Stage 6), not a test | NFR-10 stage documents, checked in Stages 6 to 8.

## 10. Dependencies, blockers and risks
| # | Item | Effect | Handling |
|---|---|---|---|
| B1 | Only Python 3.14.6 is installed; 3.10 cannot be run here | NFR-01 "3.10+" cannot be proven by execution | IT-07 static deny-list; record in `verification.md` as unverified on 3.10 |
| B2 | Symlink tests may need Windows privileges | IT-23 symlink case may skip | Skip is reported with a reason |
| B3 | Real mid-apply failure test relies on Windows read-only-file semantics | IT-35 is platform specific | Stub-based IT-34 gives portable coverage |
| B4 | `python -m unittest discover -s tests` needs `tests/__init__.py` and cwd on `sys.path` | Test discovery could fail on first run | Confirmed in CP1 with the real command, not assumed |
| B5 | Git has no remote | No PR or push | Stage 8 will save `PR-DRAFT.md` unless you supply an approved remote |
| B6 | Commits need your per-action approval | Checkpoints are not committed automatically | I ask at each exit gate |
| D1 | CP2 depends on CP1 models/validate; CP3 on CP2; CP4 on CP3 | Order is fixed | Do not start a checkpoint before the previous one is approved |

## 11. Decisions needed from you
1. **Test count:** accept 39 DR tests plus 37 IT tests (the 40 in `design-review.md` was a counting error, and DR-T33 does not exist), or have me define a DR-T33 in a small amendment. I recommend leaving the gap and recording it.
2. **Early CLI:** accept a thin CLI in CP1 so exit-code tests are real from the start.
3. **Scenario outputs for the demo:** use `demo-output` for the main flow and `demo-output\scenarios\<name>` for the split, moved, refusal and failure runs, so scenarios never interfere. `demo-output/` is already gitignored.
4. **Commit cadence:** one local commit per approved checkpoint, each only with your approval.

## 12. Short demo and evidence checklist (Stage 5/7 evidence; all items are future, none done)
Demo runs, each with the exact command, exit code and observed counts captured:
- [ ] Preview `tickets-before` (no files created; Manual, Automation, Performance and Needs Review/Skipped visible).
- [ ] Apply `tickets-before`: one shared Fix Card for DEMO-2 and DEMO-3; DEMO-4 Open.
- [ ] Apply `tickets-after`: same DEMO-4 page now Verified with a card (access issue Open to Verified).
- [ ] Repeat apply: 0 created, 0 updated.
- [ ] Split then moved fixtures: original card rewritten, then reported stale, unchanged and absent from the index.
- [ ] `tickets-partial.json`: exit 2, nothing written.
- [ ] Handwritten `manual/DEMO-1.md` in the output folder: exit 1, file unchanged, nothing else written.
- [ ] Read-only page failure: exit 2 with a written / failed / not attempted report.

Evidence to collect for this project only (not mixed with any other assistant):
- [ ] Actual `git diff` for each checkpoint and my statement of which tools I really used (no subagent, skill or hook is claimed unless one actually ran).
- [ ] Test output per checkpoint and the final full-suite run with exit codes and counts.
- [ ] Your approvals, quoted from chat with dates, for each gate and commit.
- [ ] Generated documents inspected by hand, with notes.
- [ ] Known limitations carried forward: masking best effort; complete-snapshot assumption; no locking; held ticket needs manual resolution; Python 3.10 unverified; live Jira/Confluence out of scope.
- [ ] A hash listing before and after the preview to prove no write.
