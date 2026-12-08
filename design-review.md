# Design Review: QA Ticket-to-Knowledge Sync

**Status:** Findings and decisions approved by the user on 2026-12-07 with the clarifications recorded below (revision 2). The aligned documents were approved by the user on 2026-12-07.
**Reviewed artifact:** `architecture.md` (revised Stage 3 draft) against `requirements.md` @ `aa828a8`, plus amendment A1 (FR-27 to FR-29; clarifications to FR-06, FR-20, FR-22; approved 2026-12-07).
**Method:** static review of the written design by the main assistant. No separate reviewer subagent was run for this pass (user decision), and no code exists yet. Findings are reasoned from the design and the bundled fixtures, not from executed tests.
**Test status:** every acceptance test named here (DR-T01 to DR-T37) is **planned, not written and not run**.
**Rule for this stage:** `architecture.md` changes only for approved decisions. The approved edits are listed in section 4 and have been applied to `architecture.md`.

## 1. Priority summary

| # | Priority | Finding | Area | Status |
|---|---|---|---|---|
| F1 | High | A ticket that changes work type silently gets a second page | idempotency / provenance | Approved 2026-12-07 |
| F2 | High | A corrected cause moves a ticket between cards; the old card can be left behind and look active | wrong matches / provenance | Approved 2026-12-07 |
| F3 | High | Placeholder values ("N/A", "TBD", "unknown") would count as a confirmed cause or fix | wrong matches | Approved 2026-12-07 |
| F4 | Medium | Credential masking is best effort, which the docs don't say | redaction | Approved 2026-12-07 |
| F5 | Medium | Card ID hash input and text normalization can collide or split | wrong matches | Approved 2026-12-07 |
| F6 | Medium | Wrong-typed fields (number, list, null) and oversized input are not handled | malformed input | Approved 2026-12-07 |
| F7 | Medium | Write must be byte-exact (LF) on Windows or idempotency breaks | idempotency | Approved 2026-12-07 |
| F8 | Medium | Masking order relative to grouping and hashing is unspecified | redaction / matches | Approved 2026-12-07 |
| F9 | Medium | Provenance of generated files is only the ticket key | provenance | Approved 2026-12-07 |
| F10 | Low | `--out` could point at a sensitive or source directory | safe paths | Approved 2026-12-07 |
| F11 | Low | Leftover temp files after a crash or failed cleanup | partial writes | Approved 2026-12-07 |
| F12 | Low | Two simultaneous runs on one output directory | partial writes | Document only |
| F13 | Info | No API failure mode exists in the MVP | API failures | Verify by test |

## 2. Decisions you asked for

### 2.1 F1: Work-type change (your decision 1) — APPROVED, sub-choices (a) and (b) both approved
**Problem.** Page paths are `<type>/<KEY>.md`. If `DEMO-2` was `automation` and the next snapshot says `manual`, the design writes `manual/DEMO-2.md` and leaves `automation/DEMO-2.md` in place: two pages for one ticket, the exact duplicate the story wants to avoid.

**Approved decision (now FR-27).**
- During `plan`, for each Done ticket look for an existing *generated* page (valid marker) for the same key under the other type folders; also when the ticket is now Needs Review. Handwritten files in those folders are not ours and are ignored.
- **(a) Hold:** a found page makes the ticket held. The new page is not created and the old page is never deleted or edited.
- **(b) Exclude from grouping:** a held ticket takes no part in Fix Card grouping in that run.
- Report: the ticket appears in the CLI summary and `index.md` under Needs Review with old type, new type and old page path, plus the **affected card**: the card its key would map to, and that card's remaining members or its stale status. This is computed from the current snapshot and a disk scan, not by parsing old cards.
- The handwritten-file refusal (FR-17) still applies at the new path.
- Manual resolution (documented, not performed by the tool): **archive the old generated page outside the managed output directory**, then re-run; deleting also works. Archiving is preferred because it keeps the evidence.
- Warning only: exit 0. Keys absent from the snapshot are not flagged.

**Planned acceptance tests (not run).**
- DR-T01: Run A with DEMO-2 `automation` and apply; run B with DEMO-2 `manual`. Expect: no `manual/DEMO-2.md`; `automation/DEMO-2.md` bytes unchanged; summary contains "Type change: DEMO-2"; exit 0.
- DR-T02: After DR-T01, move `automation/DEMO-2.md` to an archive folder **outside `--out`** and re-run. Expect `manual/DEMO-2.md` created, no warning, and the archived copy untouched.
- DR-T03: A handwritten `manual/DEMO-2.md` (no marker) exists and run B routes DEMO-2 to `manual`: expect Refused (exit 1) per FR-17, with nothing written.
- DR-T04: DEMO-2 changes from `automation` to `unknown`: old page untouched, ticket listed once under Needs Review, no new page.
- DR-T05: Type change in preview: same warning text, nothing written.
- DR-T34: With DEMO-2 and DEMO-3 sharing card X and only DEMO-2 changing type: DEMO-2 is held and excluded from grouping; X is rewritten listing only DEMO-3; the report names X as DEMO-2's affected card with DEMO-3 as remaining member. Repeat with both held: the report states X is stale (no current members), X unchanged on disk.

### 2.2 F2: Corrected cause moves a ticket to a different card (your decision 2) — APPROVED
**Problem.** Cards are derived from the snapshot. If DEMO-4's cause changes, it joins a different card. The card it left must stop listing it, and if it was the only member, the card must not appear active.

**Approved decision (now FR-28).**
- Cards are rebuilt from the current snapshot on every run. A still-active old card (at least one remaining member) is re-rendered without the moved ticket (an Update).
- `plan` scans `fixes/FIX-*.md` for generated files (valid marker) whose ID is not in the current card set. Each is **stale**: **left untouched on disk**, never deleted or modified, **excluded from `index.md`**, and **reported** in the CLI summary. Warning only, exit 0. No banner is added, so the set of files the tool writes always equals the current card set.
- **Complete-snapshot rule.** Regrouping is only valid for a complete synthetic snapshot of the same ticket scope.
  - Input explicitly marked partial (`{"partial": true, ...}`) is rejected before any write (exit 2); a non-boolean `partial` is also rejected.
  - A bare list carries no marker, so completeness cannot be detected. The caller must supply a complete snapshot, and partial exports are unsupported. This is documented and repeated as a known limitation.
  - Optional `scope` text is recorded in `index.md` for provenance only; it is not compared across runs, because comparing it would require trusting a free-text label.
- Ticket pages link only to current cards, because pages come from the same model.

**Planned acceptance tests (not run).**
- DR-T06: `tickets-before` then `tickets-after` as shipped: DEMO-4 gains a card (1 to 2 cards); no stale card; the DEMO-4 page is updated in place (FR-13).
- DR-T07: Card X has members A and B. The next snapshot moves B to card Y. Expect X rewritten listing only A; Y created listing B; no stale report; both pages updated.
- DR-T08: Card X has only member A. A's cause changes. Expect X absent from `index.md`; X bytes unchanged; X reported stale; new card Y created; exit 0.
- DR-T09: Re-run DR-T08 unchanged: same stale report, zero created/updated, no file deleted.
- DR-T35 (split): apply `tickets-before` (card X: DEMO-2 and DEMO-3). Then apply a fixture where **only DEMO-2's cause changes** and DEMO-3 stays. Expect X rewritten listing only DEMO-3 (same ID), DEMO-2 on new card Y, no stale report.
- DR-T36 (full move): then apply a fixture where **DEMO-3's cause also moves** (to the same new cause as DEMO-2, so both are on Y). Expect X reported stale, X's bytes identical to its state after DR-T35, X absent from `index.md`, X file still present, Y lists both tickets, exit 0.
- DR-T37 (partial input): `{"partial": true, "tickets": [...]}` and `{"partial": "yes", ...}` each exit 2 with zero files written; a bare list and `{"partial": false, ...}` are accepted.
Planned fixtures for these: `fixtures/tickets-cause-split.json` and `fixtures/tickets-cause-moved.json` (synthetic, derived from the bundled set).

### 2.3 F4: Masking is best effort (your decision 3) — APPROVED (now part of FR-22)
**Approved decision.** State plainly, in `architecture.md` (trust boundaries, known limitation) and later in README, verification and PR Known Limitations:
- Credential masking is **best effort** pattern matching. It will not catch every secret, encoded value or secret that does not look like one.
- **Synthetic-only input** and the **field allowlist** are mandatory controls and the real protection; masking is a backstop.
- The tool never claims input is "safe" or "scrubbed".
- Allowlist projection runs before masking, so non-approved fields are never even masked: they are gone.
- No code path may skip or relax the allowlist (no flag to disable it).

**Planned acceptance tests (not run).**
- DR-T10: A ticket with extra fields (`raw_log`, `assignee`, `api_token`) yields output with none of those names or values.
- DR-T11: Free-text patterns (`password=x`, `Bearer abc.def`, `AKIA...`-style fake key, long hex string) are masked.
- DR-T12: A test that documents the limit: an unrecognised secret-like string such as a space-separated passphrase is **not** masked. The test is named `test_masking_is_best_effort`, so the limit stays visible and nobody assumes more.
- DR-T13: The README and architecture contain the "best effort" wording (checked in verification by grep).

## 3. Other findings and decisions (F3 to F13 approved 2026-12-07 with the clarifications noted)

### F3 (High): placeholder values count as confirmed — APPROVED (FR-29)
`cause: "N/A"`, `"TBD"`, `"unknown"`, `"-"`, `"?"` pass the non-empty test in FR-08, so two unrelated tickets with the same system and error and cause "unknown" would share a "Verified" card. That is a false match.
**Decision.** Treat values whose normalized form is in a small fixed list (`n/a`, `na`, `none`, `unknown`, `tbd`, `todo`, `-`, `?`, empty) as missing for system/error/cause/fix/verification. The blocker stays Open and names the field. List lives in one constant and is unit tested.
**Planned tests (not run).** DR-T14: cause `TBD` stays Open, no card. DR-T15: same system+error with causes `unknown` on two tickets creates no card. DR-T16: a real cause containing the word "unknown" inside a longer sentence still counts.

### F5 (Medium): card ID input and normalization
Joining fields with a plain separator is ambiguous (`("a b","c")` vs `("a","b c")`). Case-folding and whitespace collapsing are right, but visually identical Unicode forms could split.
**Decision.** Normalize with NFKC, then trim, case-fold, collapse whitespace. Hash the JSON encoding of the 3-item list, not a joined string. Do not strip digits, punctuation or words (so `HTTP 401` and `HTTP 403` stay separate); this is the conservative direction.
**Planned tests (not run).** DR-T17: the ambiguous pair above yields different IDs. DR-T18: `HTTP 401` and `HTTP 403` give two cards. DR-T19: fullwidth/ASCII variants of the same text give one card.

### F6 (Medium): wrong-typed fields and oversized input
A free-text field that is a number, list, object or null, a `blocker` that is not an object, or a huge file can crash or inject odd text.
**Decision (clarified by the user; amends FR-06/FR-20).**
- **Required** fields are `key` and `status`. Structural problems (root not a list or `tickets` object, entry not an object, bad/duplicate `key`, missing, blank or non-string `status`) are fatal, exit 2, no writes. `Not Found` is never used to cover an invalid required field.
- `work_type` is routing data, not an optional text field: missing or unrecognised goes to Needs Review (FR-04).
- **Optional** fields are `title` (heading falls back to the key), `work_completed`, `learning`, `environment`, `scenario`, `test_data_ref` and the whole `blocker`. A missing, empty or wrong-typed optional field becomes `Not Found`, with a per-ticket warning naming key and field when the type was wrong. One bad optional field must not block other tickets. A malformed `blocker` object is treated as "Blocker not recorded" with a warning.
- Read the file as UTF-8, tolerating a BOM. Reject input over 5 MB (fatal). Free-text values over 4,000 characters are truncated with a visible `[truncated]` marker and a warning, never silently.
- Assumption to confirm: `title` is treated as optional. If you want it required, say so.
**Planned tests (not run).** DR-T20: `learning: 42`, `learning: ["x"]`, `learning: null` each give `Not Found` (+ warning for the wrong types), other tickets processed. DR-T21: `blocker: "oops"` gives Blocker not recorded + warning. DR-T22: BOM file loads. DR-T23: 6 MB file exits 2, nothing written. DR-T24: 5,000-char field shows the marker and a warning. DR-T38: a ticket with missing `status`, one with `status: "  "` and one with `status: 5`, each exit 2 with zero files written. DR-T39: missing `work_type` goes to Needs Review, not `Not Found` and not fatal.

### F7 (Medium): byte-exact output on Windows
Writing in text mode on Windows converts `\n` to `\r\n`; comparing to disk would then say "Update" every run and break idempotency and NFR-03.
**Decision.** Render to `str`, encode as UTF-8 with `\n`, write and compare as **bytes**. Never use text-mode writes.
**Planned tests (not run).** DR-T25: after apply, a file read in binary mode contains no `\r\n`; second apply reports 0 updates.

### F8 (Medium): masking order and identity fields — APPROVED, revised by the user (FR-29)
**Decision.** Pipeline order is allowlist, then masking, then normalization, hashing and rendering, so raw secrets never reach a card ID, a log message or the output. **Revised rule:** if masking changed an identity field (`system`, `error` or `cause`), the ticket is **not grouped**. Its blocker is shown Open with the reason "identity field contained masked content", it is listed in Needs Review, and it neither creates nor joins a card. Tickets are never merged on a redaction placeholder. (My earlier draft merged them; that was wrong for the conservative-matching goal.) Masking in non-identity fields (`fix`, `verification`, free text) just masks the output.
**Planned tests (not run).** DR-T26: two tickets whose `error` differ only by `token=aaa` vs `token=bbb` do **not** share a card, both appear in Needs Review with the reason, and no raw token appears in any file or in CLI output. DR-T40: a masked token inside `fix` is masked in the card and does not stop grouping.

### F9 (Medium): provenance
Ticket pages and cards carry the source key, but nothing says which snapshot produced a run.
**Decision.** Ticket pages and cards stay free of snapshot identifiers, so editing one ticket doesn't rewrite every file. `index.md` records the input file's base name (no directory) and a SHA-256 prefix of its bytes, alongside the counts. Cards show per-ticket `fix` and `verification` attributed to keys (already FR-26).
**Planned tests (not run).** DR-T27: changing one ticket's text changes only that page, its card if any, and the index. DR-T28: the index contains the base name and hash prefix but no directory path.

### F10 (Low): `--out` target
**Decision.** Resolve `--out` and refuse (exit 2) a filesystem root, the project's `qa_sync`, `tests`, `fixtures` or `docs` folders, and the input file's directory if it is the same as `--out`. Default stays `demo-output`. Windows reserved names and trailing dots are already excluded by the key regex.
**Planned tests (not run).** DR-T29: `--out .\qa_sync` and `--out C:\` exit 2 with no writes.

### F11 (Low): leftover temp files
**Decision.** Temp files are named `.<target>.qa_sync.tmp` in the destination folder. A failed write tries to remove its own temp file; if removal fails, the report says so. Plan reports any existing `*.qa_sync.tmp` as a warning and does not delete it.
**Planned tests (not run).** DR-T30: an injected failure on the Nth write leaves no temp file and prints the three-part report. DR-T31: a pre-existing temp file is reported and untouched.

### F12 (Low): concurrent runs
Two simultaneous applies on one directory can interleave. Out of scope for a single-user demo. **Decision:** document as a known limitation; no lock file in the MVP.

### F13 (Info): API and network failures
The MVP has no API calls, so no API-failure behaviour exists to design. **Decision:** verify by the import test (FR-25) that no network modules are used, and keep any adapter-related failure design for the future adapter. No change.
**Planned test (not run).** DR-T32: scan source imports for `socket`, `urllib`, `http`, `ftplib`, `smtplib`, `requests`.

## 4. `architecture.md` edits (applied)

| Section | Change |
|---|---|
| 3 data flow, steps 1 to 2 | BOM and 5 MB limit; root list or `{partial, scope, tickets}`; partial rejected; required vs optional fields; allowlist, then mask, with per-identity-field "masked" flag; 4,000-char truncation. |
| 3, steps 3 and 4 | Placeholder values count as missing; masked identity field means not groupable; held tickets skip grouping; NFKC and JSON-hash card ID. |
| 3, step 6 / 4 `plan.py` | `plan` also scans for type-change pages (Held), stale cards (Stale) and leftover temp files; still read-only; `--out` guard. |
| 4 `render.py`, `publish.py` | Byte-exact UTF-8/LF; index records input base name, hash prefix and `scope`, lists held tickets, excludes stale cards; temp name `.<target>.qa_sync.tmp`; Held/Stale never written. |
| 5.2 | Placeholder and masked-identity rules, NFKC and JSON-hash details, snapshot-is-complete assumption. |
| new 5.2a | "Type changes and stale cards", including the complete-snapshot rule and the DEMO-2/DEMO-3 worked example. |
| 5.6 | Binary writes and temp-file reporting. |
| 7 trust boundaries | Masking is best effort; synthetic-only input and the allowlist are mandatory and cannot be disabled. |
| 8 failure modes | Rows added for partial input, oversized input, wrong-typed optional field, type change, stale card, masked identity, placeholder, leftover temp file, bad `--out`. |
| 9 map | FR-27 to FR-29 added. |
| 11 | Replaced by "Stage 3 outcome and accepted limitations". |

### Requirements impact (resolved: amendment A1, approved 2026-12-07)
Decisions 1 and 2 add behaviour that was not in the committed `requirements.md` (`aa828a8`). Per your instruction they are now in the working copy of `requirements.md` as an amendment, not committed:
- **FR-27** type change (held ticket, exclusion from grouping, affected-card report, archive-outside-managed-output guidance).
- **FR-28** stale Fix Cards plus the complete-snapshot rule and partial-input rejection.
- **FR-29** placeholders count as missing; masked identity fields flagged for review.
- Clarified **FR-06** (`Not Found` only for optional fields), **FR-20** (root forms, `status` required, 5 MB limit) and **FR-22** (masking is best effort).
The amendment needs its own approval and commit; its diff against `aa828a8` is `git diff requirements.md`.

## 5. Acceptance test summary
Forty design-level tests, DR-T01 to DR-T40, are named above and are **planned, not written and not run**. They become entries in `impl-plan.md` (Stage 4), each tied to a requirement or finding. Mapping of the Stage 3 decisions:

| Requirement | Planned tests |
|---|---|
| FR-27 | DR-T01 to DR-T05, DR-T34 |
| FR-28 | DR-T06 to DR-T09, DR-T35 to DR-T37 |
| FR-29, FR-22 | DR-T10 to DR-T16, DR-T26, DR-T40 |
| FR-06, FR-20 | DR-T20 to DR-T24, DR-T38, DR-T39 |
| FR-09, FR-12 | DR-T17 to DR-T19 |
| NFR-03, NFR-05 | DR-T25, DR-T30, DR-T31 |
| FR-21, NFR-04 | DR-T29 |
| FR-25 | DR-T32 |

## 6. What this review did not cover
- No code, so nothing was executed. Findings are design reasoning.
- No dependency scan applies: the MVP has no third-party dependencies.
- Whitespace/Unicode normalization behaviour is specified but not yet tested against Python 3.10 vs 3.14 differences.
- No independent reviewer ran. If you want one for this stage, say so and I will start a read-only reviewer on the three documents and record its actual output separately.
