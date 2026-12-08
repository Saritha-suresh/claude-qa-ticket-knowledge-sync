# Architecture: QA Ticket-to-Knowledge Sync

**Status:** Stage 2 draft, revised in Stage 3 for decisions approved by the user on 2026-12-07 (see `design-review.md`).
**Based on:** `requirements.md` @ `aa828a8` plus amendment A1 (FR-27..FR-29 and clarifications to FR-06, FR-20, FR-22; amendment A1 approved by the user on 2026-12-07). Covers FR-01..FR-29, NFR-01..NFR-10.
**Scope reminder:** offline, local Markdown only. No Jira, Confluence, qTest or any network access. A live adapter is a future, separately approved sandbox project (requirements section 7a).

## 1. Architectural approach
A linear, one-way pipeline of small pure stages. Each stage takes plain data in and returns plain data out. Only the last stage touches the output directory, and the stage before it only *reads* the disk. This separation is what makes "validate everything before any write" (NFR-05) a structural property and not a convention.

```
intake -> validate -> classify -> group -> render -> plan -> publish
 (read)   (allowlist,  (route,    (Fix     (pure,   (read-only  (the only
           redact)      blocker    Cards)   text)     disk check) writer)
                        state)
```

## 2. Component diagram

```mermaid
flowchart LR
    CLI["cli.py<br/>args, mode, exit codes"]
    subgraph IN["Untrusted input zone"]
        JSON[("Snapshot JSON<br/>fixtures/*.json")]
    end
    subgraph CORE["Pure processing (no disk writes, no network)"]
        INTAKE["intake.py<br/>read + parse file"]
        VALID["validate.py<br/>schema, key check,<br/>allowlist, redaction"]
        CLASS["classify.py<br/>Done filter, routing,<br/>blocker state"]
        GROUP["grouping.py<br/>Fix Card keys,<br/>fix-difference flag"]
        RENDER["render.py<br/>ticket, card, index<br/>-> path : text"]
    end
    subgraph IO["Disk boundary"]
        PLAN["plan.py<br/>read-only comparison,<br/>handwritten-file guard,<br/>path safety,<br/>type-change + stale scan"]
        PUB["publish.py<br/>LocalMarkdownPublisher<br/>atomic per-file writes"]
        OUT[("Output directory<br/>--out, default demo-output")]
    end
    FUT["Future adapter (out of scope)<br/>Jira / Confluence"]:::future

    JSON --> INTAKE --> VALID --> CLASS --> GROUP --> RENDER --> PLAN
    PLAN -- "preview: print plan, stop" --> CLI
    PLAN -- "--apply and plan clean" --> PUB --> OUT
    PLAN -. "reads existing files" .-> OUT
    CLI --> INTAKE
    PUB -. "same Publisher interface" .- FUT
    classDef future stroke-dasharray: 5 5,color:#888;
```

Shared `models.py` holds the immutable dataclasses passed between stages (`Ticket`, `Blocker`, `FixCard`, `RenderedFile`, `PlanItem`, `RunReport`). It has no logic.

## 3. Data flow

1. **intake** reads the file given by `--input` as UTF-8 (a BOM is tolerated), rejects files over 5 MB and parses JSON. Missing/empty/invalid JSON stops here (FR-20, exit 2).
2. **validate** accepts a root that is a list, or an object `{partial?, scope?, tickets}`. If `partial` is present it must be a boolean, and `true` is rejected (FR-28, exit 2, before anything else happens). It checks each entry is an object, validates each `key` against `^[A-Z][A-Z0-9]+-\d+$`, rejects duplicates, and requires a non-blank string `status` (FR-20, FR-21, FR-06). It then **projects each ticket onto the allowlist** (FR-22): fields outside the approved set are dropped here and cannot reach any later stage. Only then does it mask credential-like text in permitted free-text fields (best effort), records for each identity field (`system`, `error`, `cause`) whether masking changed it, and accepts `test_data_ref` only if it matches `^SYN-[A-Za-z0-9-]+$`, else `Not Found` with a warning. A missing, empty or wrong-typed **optional** field becomes `Not Found` (wrong type also warns); free-text over 4,000 characters is truncated with a visible `[truncated]` marker and a warning. An invalid **required** field is never turned into `Not Found`; any such error ends the run with exit 2 and no writes.
3. **classify** applies the `Done` filter (FR-02), routes by explicit `work_type` only (FR-03), sends unknown/missing types to Needs Review (FR-04), and derives the blocker state: No blocker (declared), Blocker not recorded, Open, Verified (FR-07, FR-11). Placeholder or empty `system`/`error`/`cause`/`fix`/`verification` values count as missing (FR-29), so the blocker stays Open. A blocker whose identity field was changed by masking is marked **Open, not groupable** and listed in Needs Review (FR-29).
4. **grouping** builds Fix Cards from Verified, groupable blockers only (FR-08), keyed by the NFKC-normalized, trimmed, case-folded, whitespace-collapsed triple system + error + cause (FR-09). The ID is `FIX-` plus the first 16 hex characters of SHA-256 over the JSON encoding of that triple (FR-12). Within a card it records each ticket's `fix` and `verification` under its source key and flags differing fixes (FR-26). Held tickets (FR-27) are passed in as excluded and take no part in grouping; grouping still reports which card each held ticket's key would map to.
5. **render** is a pure function from the processed model to `{relative_path: text}` for ticket pages, Fix Cards and `index.md` (FR-05, FR-10, FR-18). It escapes ticket text so Markdown/HTML in fields stays inert (FR-19), adds the generated-file marker (FR-17) and uses sorted ordering, LF newlines and no timestamps (NFR-03).
6. **plan** validates every target path (inside `--out`, no `..`, no symlink escape; `--out` may not be a filesystem root or the project's `qa_sync`, `tests`, `fixtures` or `docs` folders), reads each existing target, and labels it Create / Update / Unchanged / Refused (handwritten). It also performs two read-only scans of existing generated files: **type-change** (a generated page for the same key under another type folder, giving a Held item, FR-27) and **stale cards** (generated `fixes/FIX-*.md` whose ID is not in the current card set, giving a Stale item, FR-28). Held and Stale items are reported, never written. It also reports leftover `.*.qa_sync.tmp` files. It writes nothing.
7. **cli** prints the plan summary (including review warnings). With no `--apply` it stops (FR-14). With `--apply` and a clean plan, it passes the plan to **publish**.
8. **publish** writes the changed files atomically, in a fixed order, and returns a report.

## 4. Module responsibilities

| Module | Responsibility | Does not |
|---|---|---|
| `cli.py` | Parse `--input`, `--out`, `--apply`; run the pipeline; print summary; map outcomes to exit codes 0/1/2. | Parse tickets, build text or touch files directly. |
| `intake.py` | Read and JSON-parse the snapshot file. | Judge content. |
| `validate.py` | Root-form and partial-flag check, structure and key checks, required vs optional fields, allowlist projection, best-effort credential masking (with a per-identity-field "masked" flag), `test_data_ref` rule, `Not Found` for optional fields, size limits. Includes the single shared text-sanitizing helper. | Route or group. |
| `classify.py` | Done/skip, type routing, Needs Review, blocker state, placeholder-as-missing rule, masked-identity "not groupable" rule. | Create Fix Cards. |
| `grouping.py` | Normalize match key (NFKC), hash card ID, link tickets, detect differing fixes, skip held tickets and report the card each would map to. | Render text; look at the disk. |
| `render.py` | Pure model-to-Markdown, escaping, marker, byte-exact UTF-8/LF output, index (input base name, SHA-256 prefix, `scope`, Needs Review incl. held tickets; stale cards excluded) and summary tables. | Read or write disk. |
| `plan.py` | Path safety, handwritten-file guard, compare rendered bytes to disk, type-change scan (Held), stale-card scan (Stale), temp-file report, produce the action list. | Write anything; delete or modify any file. |
| `publish.py` | `Publisher` interface plus `LocalMarkdownPublisher`: binary write to `.<target>.qa_sync.tmp` then `os.replace`, ordered writes, failure reporting. Writes only Create/Update items. | Decide what to write; re-validate content; touch Held or Stale files. |
| `models.py` | Frozen dataclasses. | Behavior. |

Each module is meant to stay under ~300 lines (NFR-09). Network modules are never imported (FR-25); a test will assert this.

## 5. How the key behaviours work

### 5.1 Routing Manual / Automation / Performance
`classify` lowercases `work_type` and looks it up in a fixed mapping `{manual, automation, performance}`. A hit gives the path `<type>/<KEY>.md`. Anything else (`unknown`, empty, absent, `"Manual QA"`) goes to Needs Review with a reason and gets no ticket page. Title and description are never inspected, so a ticket titled "automation..." with type `manual` goes to manual. Non-Done tickets are listed as Skipped before routing happens.

### 5.2 Grouping verified blockers into shared Fix Cards
- A blocker is **Verified** only if `status == "verified"` and system, error, cause, fix and verification are all present: non-empty and not a placeholder (`n/a`, `na`, `none`, `unknown`, `tbd`, `todo`, `-`, `?`) after normalization (FR-29). Anything else stays **Open** with a list of what's missing, and creates no card. A cause that merely contains "unknown" inside a longer sentence is a real value.
- If masking changed `system`, `error` or `cause`, the blocker is not grouped (FR-29): it is Open with the reason "identity field contained masked content" and the ticket is listed in Needs Review. Tickets are therefore never merged on a redaction placeholder.
- Match key = `(norm(system), norm(error), norm(cause))`, where `norm` applies NFKC, trims, case-folds and collapses whitespace. It does not strip digits, punctuation or words, so `HTTP 401` and `HTTP 403` stay separate. Matching is exact on that tuple, so the same error with a different cause produces a different key and a different card.
- Card ID = `FIX-` + first 16 hex characters of SHA-256 over the JSON encoding of the normalized triple (not a delimiter-joined string, which can be ambiguous), so it is deterministic (FR-12). `grouping` asserts that no two distinct keys share an ID.
- Card membership comes only from the current snapshot, which is assumed complete (FR-28). A ticket absent from a later snapshot is not carried over.
- The card lists all linked keys; each linked ticket page links to `../fixes/<ID>.md` (FR-10).
- If linked tickets record different `fix` text (normalized comparison), the card shows each fix under its source key and carries a "Needs Review: differing fixes" flag, also surfaced in `index.md` and the CLI summary as a warning (FR-26). Nothing is picked silently. `verification` text is always shown per ticket.
- Correction flow (FR-13): ticket page paths depend only on type and key, so `tickets-after.json` rewrites `performance/DEMO-4.md` in place. Its blocker is now Verified, so a new card appears and the page links to it.

### 5.2a Type changes and stale cards (FR-27, FR-28)
**Type change.** Ticket page paths are `<type>/<KEY>.md`. For each Done ticket, `plan` looks for an existing generated page (valid marker) for the same key under the *other* type folders, and also when the ticket now needs review. If one exists the ticket is **held**:
- no new page is written and the old page is left byte-for-byte unchanged and never deleted;
- the ticket is excluded from Fix Card grouping for that run;
- it appears in Needs Review (CLI summary and `index.md`) with old type, new type, old page path, the card its key would map to, and that card's remaining members or its stale status;
- the run exits 0 (warning). A handwritten file at the new path is still Refused (exit 1, FR-17). Handwritten files in other type folders are ignored because they are not tool output.
- Resolution is manual and outside the tool: preferably **archive the old generated page outside the managed output directory** (deleting also works), then re-run; the new page is then created normally.
- Keys missing from the snapshot are not flagged.

**Stale cards.** Cards are always rebuilt from the current snapshot. A card with remaining members is simply re-rendered without a moved ticket (an Update). `plan` scans `fixes/FIX-*.md` for generated files whose ID is not in the current card set; each is **stale**: left unchanged on disk, never deleted or modified, excluded from `index.md`, and reported in the CLI summary (exit 0). Ticket pages link only to current cards.

**Complete-snapshot rule.** Regrouping is only meaningful for a complete snapshot of the same ticket scope. `validate` rejects input explicitly marked `"partial": true` (or a non-boolean `partial`) before any write (exit 2). A bare list cannot be checked, so the caller must supply a complete snapshot and partial exports are unsupported. `scope` is recorded in `index.md` for provenance only; it is not compared across runs.

Worked example (planned test DR-T35 to DR-T37): apply `tickets-before` (card X holds DEMO-2 and DEMO-3). Run 2 changes only DEMO-2's cause: X is updated to list only DEMO-3, and DEMO-2 gets new card Y. Run 3 also moves DEMO-3 to Y: X is now stale, unchanged on disk since run 2, absent from the index and reported.

### 5.3 Preview vs apply
Both modes run the identical pipeline through `plan`. They diverge only afterwards:

| | Preview (default) | `--apply` |
|---|---|---|
| validate / classify / group / render / plan | run | run |
| Plan summary printed | yes | yes |
| `publish` called | **never** | only if validation passed and the plan has no Refused items |
| Files created | none | Create/Update items only; Unchanged items are skipped |
| Output directory | not created | created if needed, only at publish time |

Because preview never reaches `publish`, "no-write preview" (FR-14) is guaranteed by control flow and verified by a hash comparison test.

### 5.4 Validation before writes
All checks that can fail on content (input shape, keys, duplicates, path safety, handwritten-file conflicts) happen in stages before `publish`. `publish` receives only a plan that already passed them. Consequence (NFR-05): a validation error exits 2 and a conflict exits 1, each with **zero** files written, including files for tickets that had no problem.

### 5.5 Handwritten-file guard
Every generated file starts with a marker comment containing the tool name and the source key/type, for example `<!-- generated by qa_sync: ticket DEMO-4 (performance) -->`. During `plan`:
- target absent -> Create;
- target present, first line is a valid marker for the same key/type -> Update or Unchanged (compare bytes);
- target present without a valid marker, a marker for a different key/type, a directory, or a symlink -> **Refused**.

Any Refused item aborts apply before the first write (exit 1) and the refused paths are listed. The guard is run again immediately before each individual write; if it now fails (the file changed after planning), that file is treated as a write failure (5.6).

### 5.6 Write failure mid-run
Per-file atomicity: `publish` writes the bytes (UTF-8, `\n` newlines, never text mode) to `.<name>.qa_sync.tmp` in the destination directory, flushes, then `os.replace` onto the target, so a target is either its old content or its new content, never half-written. This does **not** make the run atomic. If removing a temp file after a failure also fails, the report says so; leftover temp files are reported by `plan` on the next run and never auto-deleted.

If an `OSError` (disk full, permission denied, locked file) occurs on the Nth file:
1. delete that file's temp file if present;
2. stop immediately and do not attempt the remaining files;
3. return a report listing files **written**, the **failed** file with its error class, and files **not attempted**;
4. `cli` prints that report and exits 2. It never says "rolled back".

No automatic rollback is attempted, because restoring the previous content could itself fail and hide the real state. Recovery is a re-run: output is deterministic and upserts are idempotent (FR-16), so after the cause is fixed a second `--apply` converges to the full set, rewriting only what differs.

Write order is fixed and sorted: Fix Cards first, then ticket pages, then `index.md` last. If a run is interrupted, no page links to a card that was never written, and the index (the summary) only appears once everything else exists.

## 6. Technology rationale

| Choice | Why | Trade-off accepted |
|---|---|---|
| Python 3.10+ standard library | Meets NFR-01 with no install step or dependency supply-chain risk; `json`, `pathlib`, `hashlib`, `re`, `argparse`, `dataclasses`, `os.replace` cover every need. Installed interpreter is 3.14.6. | No schema library; validation is hand-written and unit tested. |
| `unittest` | Stdlib, one command: `python -m unittest discover -s tests -v`. Supports subprocess CLI tests. | Less concise than pytest. |
| Local Markdown files | Confluence-ready, diffable, human-reviewable and offline, so it needs no credentials or services. Satisfies the story's "export local Markdown" without claiming integration. | It is a rehearsal only; it proves nothing about Jira/Confluence APIs. |
| Pure functions + frozen dataclasses | Easy to test each stage in isolation; deterministic output (NFR-03). | Slightly more boilerplate. |
| `Publisher` interface (single method over a plan) | Keeps publication separate (FR-25) so a future sandbox adapter can be added without touching earlier stages. Only the local implementation ships. | An interface with one implementation is minimal speculative structure; kept deliberately tiny. |
| Hash-based card IDs | Stable across runs and machines, with no ID registry file to corrupt. | IDs are not human-readable; the card title shows system and error. |

## 7. Trust boundaries

| Boundary | Untrusted side | Control |
|---|---|---|
| Snapshot file -> `intake`/`validate` | All ticket content (including text that looks like instructions) | Parsed as data only; never `eval`ed, executed or used to choose behavior. Allowlist projection and masking happen in `validate`, so later stages never see extra fields. |
| Ticket text -> rendered Markdown | Free-text fields | Escaped in `render`; credential patterns masked earlier. |
| Ticket key/type -> file path | Keys from input | Regex-validated; paths built from fixed folder names plus validated key; resolved path must remain inside `--out`. |
| `plan`/`publish` -> output directory | Existing files, possibly handwritten | Marker guard, symlink/directory refusal, writes only under `--out`. |
| Process -> network | n/a | No network imports or calls; test enforces. |
| Environment/secrets | n/a | No environment variables or credential files are read. |

**Credential masking is best effort.** It is pattern-based, catches obvious credentials, and will miss others (for example a plain passphrase). The mandatory controls are **synthetic-only input** and the **field allowlist**, which cannot be disabled by any flag or configuration. Masking is a backstop, and the tool never describes input as "scrubbed" or "safe". Order is allowlist first, then masking, then normalization and hashing, so raw secrets never reach a card ID, a message or an output file. This is carried into the README, `verification.md` and the PR's Known Limitations.

Other accepted limitations: two simultaneous runs on one output directory are not coordinated (no lock file), and the tool assumes a complete snapshot (FR-28).

## 8. Failure modes

| Failure | Detected in | Behavior | Exit | Writes |
|---|---|---|---|---|
| Missing / unreadable input file | intake | Clear message naming the file | 2 | none |
| Empty file, invalid JSON, non-list root, non-object entry | intake / validate | Message names the problem and ticket index/key | 2 | none |
| Empty list `[]` | validate | Notice: 0 tickets; valid | 0 | none needed |
| Missing, malformed or duplicate key; missing, blank or non-string `status` | validate | Names the offending entry | 2 | none |
| Input marked `"partial": true`, or non-boolean `partial` | validate | Rejected: partial snapshots unsupported | 2 | none |
| Input over 5 MB | intake | Rejected | 2 | none |
| Wrong-typed optional field | validate | `Not Found` + warning naming key and field | 0 | normal |
| Type change on an existing generated page | plan | Ticket held: no new page, old page untouched, excluded from grouping, Needs Review, affected-card report | 0 | none for that ticket |
| Generated Fix Card not in current set | plan | Stale: left unchanged, excluded from index, reported | 0 | none |
| Masking changed an identity field | classify | Blocker Open, not grouped, Needs Review | 0 | normal |
| Placeholder cause/fix/etc. (`TBD`, `unknown`) | classify | Treated as missing, blocker Open | 0 | normal |
| Leftover `.qa_sync.tmp` file | plan | Reported, not deleted | 0 | normal |
| `--out` is a filesystem root or a project source folder | plan | Rejected | 2 | none |
| Key containing `../` or separators | validate | Rejected before path building | 2 | none |
| Non-SYN `test_data_ref` | validate | Shown as `Not Found` + warning | 0 | normal |
| Credential-like text in free text | validate | Masked `[REDACTED]` | 0 | normal |
| Unknown / missing `work_type` | classify | Needs Review warning in summary and index | 0 | normal |
| Verified blocker missing a field | classify | Treated as Open, missing fields named | 0 | normal |
| Same error, different cause | grouping | Separate cards | 0 | normal |
| Same cause, different fix text | grouping | One card, fixes kept per ticket, review flag | 0 | normal |
| Handwritten file at a target | plan | Refused; list paths | 1 | **none** |
| `--out` escapes via symlink or `..` | plan | Fatal | 2 | none |
| Disk full / permission denied during apply | publish | Stop; report written / failed / not attempted | 2 | **partial** (reported) |
| Unknown or bad CLI flag | cli | Usage message | 2 | none |

## 9. Requirements-to-component map

| Requirement | Primary component(s) |
|---|---|
| FR-01, FR-20 | `intake`, `validate` |
| FR-02, FR-03, FR-04, FR-07, FR-11 | `classify` |
| FR-05, FR-06, FR-22 | `validate` (allowlist, masking, `test_data_ref`), `render` |
| FR-08, FR-09, FR-10, FR-12, FR-26 | `grouping`, `render` |
| FR-13, FR-16 | `render` (stable paths), `plan` (compare), `publish` |
| FR-14, FR-23 | `cli`, control flow before `publish` |
| FR-15, FR-21, NFR-04 | `validate` (key regex), `plan` (path containment) |
| FR-17 | `render` (marker), `plan` (guard), `publish` (re-check) |
| FR-18 | `render` (index + summary), `cli` |
| FR-19 | `render` (escaping), `validate` (sanitizer) |
| FR-27 | `plan` (type-change scan, Held item), `grouping` (exclusion and affected-card report), `render` (Needs Review) |
| FR-28 | `validate` (partial flag), `plan` (stale scan), `render` (index excludes stale), `publish` (never touches Stale) |
| FR-29 | `classify` (placeholders, masked identity), `validate` (masked flag), `grouping` |
| FR-24 | `fixtures/` (data incl. split/moved-cause cases), tests |
| FR-25 | `publish` (`Publisher` interface), import-check test |
| NFR-01, NFR-02 | stdlib-only code, README commands |
| NFR-03 | `render` (sorted, no timestamps, LF), hash-ID in `grouping` |
| NFR-05 | `plan` before `publish`; `publish` failure report |
| NFR-06, NFR-10 | `tests/`, later stage documents |
| NFR-07 | error types raised in `intake`/`validate`, formatted by `cli` |
| NFR-08 | none (future enhancement) |
| NFR-09 | module layout in section 4 |

## 10. Proposed repository layout
```
qa_sync/            __init__.py  __main__.py  cli.py  intake.py  validate.py
                    classify.py  grouping.py  render.py  plan.py  publish.py  models.py
tests/              one test module per component + test_cli_integration.py
fixtures/           tickets-before.json  tickets-after.json  + extra synthetic cases
demo-output/        generated (gitignored)
```
Commands (NFR-02): preview `python -m qa_sync --input fixtures\tickets-before.json --out demo-output`; tests `python -m unittest discover -s tests -v`.

## 11. Stage 3 outcome and accepted limitations
Decisions are recorded in `design-review.md`; the former open points are resolved as follows.
- **Orphan pages after a type change:** resolved by holding the new page (section 5.2a, FR-27). The tool never deletes files.
- **Stale cards:** reported, left unchanged, excluded from the index (FR-28).
- **Re-check race** between `plan` and `publish`: the guard is re-run immediately before each write; a failure there is reported as a write failure.
- Case-insensitive collisions (`DEMO-1` vs `demo-1`) are excluded by the uppercase key regex.

Accepted limitations (to be repeated in verification and the PR):
- Masking is best effort; synthetic-only input and the allowlist are the real controls.
- Partial snapshots are unsupported and completeness of a bare list cannot be detected.
- No locking for concurrent runs on one output directory.
- A held ticket stays held until its old generated page is archived or deleted by a person.
