# Requirements: QA Ticket-to-Knowledge Sync

**Status:** Approved by the user on 2026-12-07
**Amendment A1 (Stage 3, approved by the user on 2026-12-07):** adds FR-27 to FR-29 and clarifies FR-06, FR-20 and FR-22. Everything else is as committed in `aa828a8`.
**Source story:** `docs/USER-STORY.md` — approved by the user in chat as the working story (2026-12-07). No Jira/Confluence/Word copy exists; the approval is recorded here only.
**Stack:** Python 3.10+ standard library, `unittest`. Windows/PowerShell.

## 1. Purpose
Convert completed Manual, Automation and Performance Jira tickets (from one synthetic JSON snapshot) into traceable local Markdown entries, and store each verified blocker resolution once in a shared Verified Fix Card library so the team can reuse a proven fix.

## 2. Scope
**In scope**
- Read one synthetic Jira-style JSON snapshot from a local file.
- Route Done tickets by explicit type to Manual / Automation / Performance; flag unknown types; skip non-Done tickets.
- Generate one Markdown page per ticket and one Fix Card per verified fix; generate an index and a run summary.
- Preview by default (no writes); local apply only with an explicit flag.
- Idempotent upsert; refuse to overwrite handwritten files.
- Offline Markdown export is a rehearsal for Confluence-ready content.

**Out of scope**
- Any call to Jira, Confluence, qTest, GitHub APIs or other live service; any real credentials, tokens, account numbers, raw logs or internal tickets.
- Proof of Jira/Confluence integration (would need a separate adapter, a separately approved sandbox and its own evidence).
- Fuzzy/semantic matching of errors; attachments, comments, multi-snapshot history; a GUI; third-party dependencies.

## 3. Definitions
- **Ticket page:** `<out>/<type>/<KEY>.md`, identified by stable key + type.
- **Fix Card:** `<out>/fixes/FIX-<hash>.md`, identified by hash of (system, normalized error, confirmed cause).
- **Verified blocker:** blocker with status `verified` and non-empty system, error, cause, fix and verification.
- **Normalized error:** error text trimmed, case-folded, internal whitespace collapsed.
- **Handwritten file:** an existing target file lacking the tool's generated-file marker.
- **Required fields:** `key` and `status`. **Optional fields:** `title`, `work_completed`, `learning`, `environment`, `scenario`, `test_data_ref` and the whole `blocker`. `work_type` is routing data: missing or unrecognised values go to Needs Review (FR-04).
- **Identity fields:** blocker `system`, `error` and `cause`, the three values that decide Fix Card membership.
- **Held ticket:** a Done ticket whose type changed since a previous generated page was written (FR-27). It gets no new page and no card membership in that run.
- **Stale Fix Card:** an existing generated card file whose ID is not in the current run's card set (FR-28).
- **Complete snapshot:** one snapshot containing every ticket in the scope being documented. Cards and cross-run checks assume this.

## 4. Functional requirements

| ID | Requirement | Acceptance criteria (measurable) |
|---|---|---|
| FR-01 | Load a snapshot JSON file from a path given on the CLI. | Valid fixture loads; the run summary reports total tickets read (6 for each bundled fixture). |
| FR-02 | Process only tickets with `status == "Done"`; others are skipped and listed. | With `tickets-before.json`: DEMO-5 appears as skipped and no page is generated for it. |
| FR-03 | Route Done tickets by explicit `work_type` (`manual`, `automation`, `performance`, case-insensitive) to the matching section. No inference from title or text. | DEMO-1→manual, DEMO-2/3→automation, DEMO-4→performance. A ticket titled "automation…" with type `manual` lands in manual (test). |
| FR-04 | Done tickets with unknown, missing or unsupported `work_type` go to a Needs Review list and get no type page. Needs Review is a warning, not a failure: it is shown in the output summary and the run still exits 0 if everything else succeeds. | DEMO-6 listed under Needs Review with reason in the CLI summary and in `index.md`; zero files for it in type folders; a run on `tickets-before.json` exits 0. |
| FR-05 | Each ticket page keeps the Jira key and exactly these fields: work completed, learning, blocker, environment, scenario, synthetic dataset reference (`test_data_ref`). | Every generated page contains its key in title and a source-key field; no other ticket fields are rendered. |
| FR-06 | Only **optional** fields (section 3) render as `Not Found` when missing, empty or of the wrong type (the wrong-type case also raises a per-ticket warning naming the key and field). `Not Found` is never used to cover an invalid **required** field: a missing, blank, non-string or invalid `key`, or a missing, blank or non-string `status` follows the validation rules in FR-20/FR-21 (fatal, exit 2, no writes). A missing or unrecognised `work_type` is not fatal and routes to Needs Review (FR-04). `title` falls back to the key in the page heading. | A ticket lacking `learning` shows `Not Found`; `learning: 42` shows `Not Found` plus a warning and other tickets are still processed; a ticket with no `status`, or a blank or non-string one, exits 2 with zero files written. |
| FR-07 | Distinguish blocker states: **No blocker (declared)** (`no_blocker: true`), **Blocker not recorded** (neither key present), **Open**, **Verified**. | DEMO-1 shows "No blocker (declared)"; a ticket with neither field shows "Blocker not recorded"; the two never render identically. |
| FR-08 | Create a Fix Card only for a verified blocker (system, error, cause, fix and verification all non-empty). | Before snapshot: exactly 1 Fix Card (shared by DEMO-2/3); DEMO-4 produces none. |
| FR-09 | Group by exact match of normalized system + normalized error + normalized cause. Same error with a different cause creates a separate card. | DEMO-2/3 link to the same card ID. Test: same system+error, different cause → 2 cards. |
| FR-10 | Each Fix Card lists all linked ticket keys; each linked ticket page links back to its card. | Card for DEMO-2/3 lists both keys; both pages link the card; links resolve to existing files. |
| FR-11 | Blockers not meeting FR-08 (status `open`, or verified-but-incomplete) stay **Open**: the page shows system and error, states what is missing, and gets no Fix Card. | Before snapshot: DEMO-4 shows Open, and no card with its error exists. A "verified" blocker missing `fix` is rendered Open. |
| FR-12 | Fix Card IDs are deterministic and stable across runs. | Two runs on identical input produce identical card IDs and bytes. |
| FR-13 | Correction flow: re-running with `tickets-after.json` updates DEMO-4's existing page in place (same path), from Open to Verified with a new Fix Card, with no duplicate page. | After before→after: `performance/DEMO-4.md` is the only DEMO-4 page; it says Verified and links a card; the card count goes 1→2. |
| FR-14 | Default mode is preview: print the plan (create/update/unchanged/refused/skipped counts and per-file action) and write nothing. | A run without `--apply` leaves the output directory absent or byte-identical (test compares file listing + hashes). Exit code 0. |
| FR-15 | `--apply` writes only inside the configured output directory. | After apply, all files exist under `--out`; none elsewhere (test scans the project tree). |
| FR-16 | Upsert is idempotent: a second `--apply` on identical input reports 0 created, 0 updated and leaves all file hashes unchanged. | Test compares hashes between runs. |
| FR-17 | Generated files carry a marker (e.g., a first-line HTML comment with source key and type). A target that exists without the marker is never overwritten; it is reported as Refused and the run exits 1. Conflicts are detected before any write, so no file at all is written in that run. | Test pre-creates handwritten `manual/DEMO-1.md`; after apply its bytes are unchanged, the run reports 1 refused, and no other file was created. |
| FR-18 | Generate `index.md` listing tickets by type, Needs Review, Skipped, Open blockers and Fix Cards, plus a run summary with counts. | The index lists all 6 fixture tickets with correct classification; counts equal the plan counts. |
| FR-19 | Ticket text is data: it is never executed, evaluated or interpreted as instructions, and Markdown/HTML in fields is escaped or neutralized in output. | Test with a field containing `<script>`, a Markdown link and "ignore previous instructions" → rendered inert as literal text. |
| FR-20 | Invalid input fails safely: missing file, empty file, invalid JSON, a root that is neither a list nor an object with a `tickets` list, non-object entries, missing/duplicate/ill-formed `key`, missing, blank (empty or whitespace-only) or non-string `status`, input over 5 MB. Clear message, no traceback, no writes. The accepted root forms are a bare list (as in the bundled fixtures) or an object `{"partial": bool, "scope": str, "tickets": [...]}` where `partial` and `scope` are optional (see FR-28). | Each case has a test: exit code 2, zero files written. An empty list `[]` succeeds with 0 tickets and a notice. |
| FR-21 | Ticket keys must match `^[A-Z][A-Z0-9]+-\d+$` and be at most 64 characters; keys and types are validated before use in any path. A key longer than 64 characters is rejected with exit 2 before any write and is never truncated. (Length limit added by the user on 2026-12-07, Stage 6 amendment A2.) | Key `../../x` is rejected; no path escapes `--out` (test). Keys of exactly 64 characters are accepted; 65 are rejected with exit 2 and nothing written (test). |
| FR-22 | Protect test data with an allowlist: only the approved output fields (FR-05) are read and rendered; all other input fields are dropped and never appear in output. Obvious credential patterns inside permitted free-text fields are also masked. `test_data_ref` is accepted only if it is a valid synthetic reference matching `^SYN-[A-Za-z0-9-]+$`; otherwise it renders `Not Found` plus a warning. Input is synthetic only. Masking is **best effort**: it will not catch every secret. The field allowlist and synthetic-only input are the mandatory controls, cannot be disabled, and are what the tool relies on; masking is only a backstop and the tool never claims input is "scrubbed". | A non-allowlisted field (e.g., `raw_log`, `assignee`) in a test ticket is absent from output. A free-text field containing a credential-like pattern (e.g., `password=…`, `Bearer …`, key-like strings) appears as `[REDACTED]`. `test_data_ref` values `SYN-QA-1` pass; `prod-db-7`, empty and `SYN-` alone render `Not Found`. Test fixtures use obviously fake values. |
| FR-23 | Provide a single CLI with `--input`, `--out`, `--apply`; unknown flags error. | `python -m qa_sync --help` documents the flags; exit code 2 on bad usage. |
| FR-24 | Include a demo fixture set covering Manual, Automation, Performance, two tickets sharing a verified build fix, an access issue Open→Verified, a skipped ticket and an unknown type; add extra fixtures (same error with a different cause, empty/malformed inputs, handwritten collision) as needed. | Bundled fixtures cover all listed cases; new fixtures are synthetic and listed in the verification report. |
| FR-25 | Publication is separated from rendering so a future adapter can be added. This project ships only the local-Markdown publisher; no network code. | No `socket`/`urllib`/`http` imports in source (checked by a test or grep recorded in verification). |
| FR-26 | If tickets share a Fix Card (FR-09) but record different verified `fix` text (compared after whitespace/case normalization), the card keeps each fix attributed to its source ticket key and is flagged **Needs Review: differing fixes**. No fix is silently chosen (not "first ticket wins"). The flag appears on the card, in `index.md` and in the CLI summary as a warning (exit 0). Identical fixes are shown once, with all keys listed. Each ticket's `verification` text is always shown per ticket key and does not by itself trigger the flag. |
| FR-27 | **Work-type change.** If a ticket that routes to type T now has an existing *generated* page (valid marker) for the same key under a different type folder, it is a held ticket: no new page is written, the old page is left untouched and never deleted, and the ticket is excluded from Fix Card grouping for that run. It is listed under Needs Review (CLI summary and `index.md`) with old type, new type and old page path, and the report names the card it would have joined and that card's remaining members or stale status. A Done ticket that changes to an unrecognised type is reported the same way. Warning only (exit 0). A handwritten file at the new path is still Refused (FR-17). The documented manual resolution is to **archive the old generated page outside the managed output directory** and re-run; deleting it also works. Keys absent from the snapshot are not flagged. | Planned tests DR-T01 to DR-T05 and DR-T34 (design-review.md): after a type change no second page exists, the old page's bytes are unchanged, the held ticket is in Needs Review with the affected-card report, and exit is 0. After the old page is archived outside `--out` and the run repeated, the new page is created. |
| FR-28 | **Stale Fix Cards and complete snapshots.** Cards are rebuilt from the current snapshot only. A card with remaining members is re-rendered without moved tickets. A generated card file (valid marker) whose ID is not in the current card set is **stale**: it is left unchanged on disk and never deleted, excluded from `index.md`, and reported in the CLI summary (warning, exit 0). Regrouping assumes a **complete synthetic snapshot of the same ticket scope**. An input explicitly marked partial (`"partial": true`) is rejected before any write (exit 2); a non-boolean `partial` is also rejected. Completeness cannot otherwise be detected (a bare list carries no marker), so the caller must supply a complete snapshot and partial exports are **unsupported**; a ticket absent from a later snapshot disappears from card membership. `scope`, if given, is recorded in `index.md` for provenance only and is not compared across runs. | Planned tests DR-T06 to DR-T09, DR-T35 to DR-T37: (1) apply `tickets-before`; (2) DEMO-2 changes cause, DEMO-3 stays: the original card is rewritten listing only DEMO-3 and DEMO-2 gets a new card; (3) DEMO-3 also moves: the original card is reported stale, its bytes are unchanged from step 2, and it is absent from `index.md`. `partial: true` exits 2 with no writes. |
| FR-29 | **Identity-field integrity.** Values of `system`, `error`, `cause`, `fix` or `verification` whose normalized form is a placeholder (`n/a`, `na`, `none`, `unknown`, `tbd`, `todo`, `-`, `?`) or empty count as missing, so the blocker stays Open and names the field. If masking changed any identity field (`system`, `error` or `cause`), the ticket is not grouped: its blocker is shown Open with the reason "identity field contained masked content", it is listed in Needs Review, and no card is created or joined, so tickets are never merged on a redaction placeholder. Warning only (exit 0). | Planned tests DR-T14 to DR-T16, DR-T26: cause `TBD` stays Open with no card; two tickets whose `error` differ only by a masked token do not share a card and both appear in Needs Review; a cause that merely contains the word "unknown" within a longer sentence still counts. | Test: two tickets with same system/error/cause but different fixes → one card listing both fixes with their keys, the flag present in card, index and summary, exit 0. Before-snapshot DEMO-2/3 have the same fix text and no flag; their differing `verification` text is shown per ticket. |

## 5. Non-functional requirements

| ID | Requirement | Acceptance criteria |
|---|---|---|
| NFR-01 Portability | Python 3.10+, standard library only, Windows 11/PowerShell. | No third-party imports; no `requirements.txt` deps; tests pass on installed Python 3.14.6; code avoids 3.11+-only syntax/APIs. |
| NFR-02 Reproducibility | One Windows command for preview, one for tests, documented in README. | Preview: `python -m qa_sync --input fixtures\tickets-before.json --out demo-output`; tests: `python -m unittest discover -s tests -v`. Both run from the repo root exit 0. |
| NFR-03 Determinism | Output is byte-stable for identical input; no timestamps in generated files; sorted ordering; UTF-8, LF newlines. | Two runs produce identical SHA-256 per file. |
| NFR-04 Safety | Writes are limited to `--out`; no symlink/`..` escape; no network access; no secrets read from env or disk. | Path-safety tests (FR-21); no network imports (FR-25). |
| NFR-05 Partial-write safety | Validation errors and handwritten-file conflicts are detected for the whole plan and stop the run **before any write**. Each file is written atomically (temp file + replace), but per-file atomicity does **not** guarantee whole-run rollback. If a disk or permission error occurs during apply, the run stops, exits 2, and reports which files were written, which failed and which were not attempted; it does not claim rollback. | Tests: (a) validation error → zero files written; (b) handwritten collision → zero files written, including for non-colliding tickets; (c) injected write failure on the Nth file → report lists the N-1 written files, the failed file and the remaining unattempted files, exit 2, no `.tmp` files left behind. |
| NFR-06 Testability | Unit tests per component plus CLI integration tests via subprocess; line coverage not enforced, but each FR has ≥1 test. | A traceability table in verification.md maps every FR/NFR to a test or manual check; 0 unmapped. |
| NFR-07 Clarity of errors | Messages name the cause and the offending ticket key/file, without echoing raw field content beyond the key. | Spot-checked in tests for FR-20 cases. |
| NFR-08 Performance | No performance target in MVP acceptance. A 1,000-ticket timing goal (≤5 s preview) is a **future enhancement**, not required or claimed. | n/a for MVP; recorded under Future enhancements. |
| NFR-09 Maintainability | Separate modules for intake, validation, grouping, rendering, publication, CLI; no module over ~300 lines; functions documented. | Review in code-review.md. |
| NFR-10 Evidence integrity | Stage documents record only actual runs, approvals and tools used. | Verified at Stages 6–8; reference-demo code/evidence is not copied. |

## 6. Assumptions
- Snapshot schema follows the bundled fixtures (`key`, `status`, `work_type`, `title`, `work_completed`, `learning`, `environment`, `scenario`, `test_data_ref`, `no_blocker`, `blocker{status,system,error,cause,fix,verification}`).
- `title` is used only for the page heading, not for routing.
- Matching is exact after normalization; near-duplicates intentionally don't merge (conservative over helpful).
- The input is a complete synthetic snapshot of the ticket scope (FR-28). The tool cannot verify completeness of a bare list; that is the caller's responsibility.
- Fix/verification text is never merged or chosen automatically: each ticket's recorded text stays attributed to its key, and differences are flagged for review (FR-26).

## 7. Decisions recorded (user, 2026-12-07)
1. **Data protection:** field allowlist plus credential masking in permitted free text; `test_data_ref` only valid `SYN-` references else `Not Found`; synthetic input only (FR-22).
2. **Exit codes:** 0 = success, including Needs Review warnings (shown in summary); 1 = refused overwrite of a handwritten file (stops before any write); 2 = malformed input, usage error or other fatal error. Validation errors and conflicts write nothing; a disk/permission error during apply may leave some files written and is reported file by file (NFR-05).
3. **Layout:** `qa_sync/` package at repo root, `tests/` directory, extra synthetic fixtures under `fixtures/`.
4. **Performance:** timing target dropped from MVP acceptance (NFR-08).

5. **Stage 3 decisions (user, 2026-12-07, amendment A1):** type change holds the new page and excludes the held ticket from grouping (FR-27); stale cards stay untouched, are excluded from the index and reported, with a complete-snapshot rule and rejection of explicitly partial input (FR-28); placeholder causes count as missing and masked identity fields are flagged for review, not merged (FR-29); masking is best effort with the allowlist and synthetic-only input mandatory (FR-22); `Not Found` only for optional fields, invalid required fields follow FR-20 (FR-06).

## 7a. Future enhancements (not MVP)
- 1,000-ticket snapshot previews in ≤5 s.
- Separate Jira/Confluence adapter, provable only in an explicitly approved sandbox.

## 8. Traceability to story acceptance
| Story minimum acceptance | Covered by |
|---|---|
| One snapshot across all three types | FR-03, FR-24 |
| Two build tickets share a verified Fix Card | FR-08, FR-09, FR-10, FR-26 |
| Access issue stays Open without cause/fix/verification | FR-11 |
| Corrections update the same ticket entry | FR-13, FR-16, FR-27, FR-28 |
| Preview writes nothing | FR-14 |
| No raw test data or credentials | FR-05, FR-22 |
| Local Confluence-ready Markdown export | FR-15, FR-18, FR-25 |
| Live Jira/Confluence needs separate authorization | Section 2 (out of scope) |
