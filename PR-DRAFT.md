# PR draft: QA Ticket-to-Knowledge Sync (offline Markdown MVP)

Status: DRAFT. Not pushed; no remote exists and no PR is open. Based on commit `77c61b7`.
Proposed head branch: `feature/qa-ticket-knowledge-sync-mvp`. Proposed base branch: `main`.

## Summary

Adds `qa_sync`, an offline tool that turns one synthetic Jira-style JSON snapshot into local Markdown knowledge
pages. Done tickets are routed by explicit type to Manual, Automation or Performance pages. Verified blockers become
one shared Fix Card per system + error + confirmed cause, linked from every matching ticket. Unverified blockers stay
Open. The default is a read-only preview; `--apply` writes only inside `--out` and never overwrites handwritten files.

Out of scope: live Jira or Confluence access, publishing, and any network call. Python standard library only.

## Changes Made

- `qa_sync/`: intake, validate (allowlist and best-effort masking), classify, grouping, render, plan (read-only
  comparison and safety checks), publish (the only writer), CLI.
- `fixtures/`: synthetic snapshots only (before/after, edge cases, split and moved cause, type change, partial,
  envelope, one handwritten file).
- `tests/`: 109 unit and CLI integration tests.
- Documents: requirements (with amendments A1 and A2), architecture, design review, implementation plan, code review,
  verification, session evidence, user story (`.md` and `.docx`), `CHANGELOG.md`.
- Stage 6 review fixes CR-01..CR-05, each with a regression test; FR-21 amended to a 64-character key limit.

## Test Evidence

| Interpreter | Command | Result |
|-------------|---------|--------|
| Python 3.13.7 | `python -m unittest discover -s tests` | 109 run: **108 passed, 1 skipped** |
| Python 3.14.6 | `python -m unittest discover -s tests` | 109 run: **108 passed, 1 skipped** |

The skipped test is `test_IT_23_symlink_target_is_refused_when_symlinks_are_permitted` (the local account cannot
create symlinks, WinError 1314). Demos were run through the real CLI (preview, apply, idempotent re-apply, split/moved,
partial rejection, handwritten refusal, type change, mid-apply failure, edge cases); transcripts are local only
(`demo-output/` is git-ignored). Details: `verification.md`.

**Pending CI verification (not passed, not run):**
- Python 3.10 (minimum supported version; not installed locally).
- Real symlink refusal (IT-23) on a runner with symlink permission.

## Known Limitations

- Credential masking is best effort; the field allowlist and synthetic-only input are the real controls.
- Partial snapshots are rejected; only complete snapshots are supported.
- A failure part-way through `--apply` is reported but not rolled back; re-running converges.
- Generated Markdown was not checked in a Confluence or other viewer; `USER-STORY.docx` was not opened in Word.
- The Stage 6 review was a single-session review, not independent. No linter, type checker, coverage tool or
  dependency scanner was run (the project has no third-party dependencies).
- Ticket keys are limited to 64 characters (FR-21, A2).
- No live Jira or Confluence integration; no performance target (1,000-ticket timing is a future enhancement).

## Reviewer Checklist

- [ ] Reviewed requirements (`requirements.md`, amendments A1 and A2), the actual diff and `verification.md`.
- [ ] CI shows the suite green on Python 3.10 (pending) and on 3.13/3.14.
- [ ] Real symlink refusal test (IT-23) runs and passes on a runner that permits symlinks.
- [ ] Fixtures contain only synthetic data (the `EXAMPLE-NOT-REAL` strings in `tickets-edge-cases.json` are fake).
- [ ] Commit author metadata is acceptable to publish (see the pre-push check).
- [ ] Confirmed there is no network or live-service code (`qa_sync/` uses the standard library only).

---

## Addendum: QA Knowledge Hub (`qa_hub`) and live verification (local only, not pushed)

Status: still DRAFT. Nothing pushed; no PR open. This addendum covers the `qa_hub` layer added after `77c61b7`. The
`qa_sync` CLI is unchanged. Live identifiers (site host, cloud ID, space key, page ID) are redacted here and kept only
in the local run database.

### Changes
- `qa_hub/`: read-only Jira source (GET only; credentials from environment variables, never printed), Confluence
  targets (local sandbox by default; live writes only with `--live --approve`), SQLite run history, local dashboard.
- Dashboard and terminal links: API-gateway URLs (`api.atlassian.com`) are rewritten to the browser site URL
  (`<site>/wiki/spaces/<SPACE>/pages/<PAGE_ID>/...`). API requests keep the gateway. Existing stored runs are repaired at
  display time, and the stored data is not modified. Without a usable site URL the dashboard shows text, not a dead link.
- Regression tests: `BrowserLinkRegressionTests` in `tests/test_hub.py` (6 tests). Test fixtures use synthetic
  identifiers only.
- Run history: `runs.planned_cards` records what the plan intended to write, separate from `cards` (completed
  actions). A failed write is stored as a `failed` run page. Status is `ok`, `partial` (some writes completed before the
  failure) or `error` (none did). Messages state that earlier writes were not rolled back. Older databases are migrated
  on their next writable open; planned count falls back to the completed count for old rows.
- Read-only preview: `preview`, `demo`, sync planning and the dashboard open SQLite read-only (`mode=ro`) and never
  create or migrate the database.
- Failure handling: `apply_plan` records a known failure (`PublishError`, or `OSError` from the local sandbox) and stops
  at the failing card. Other exceptions are programming errors and propagate unchanged.
- Sandbox page files: a corrupt, non-UTF-8 or incomplete page file is reported as a sandbox failure (exit 5, one line,
  no traceback). It stops planning before any write, so no run is recorded. The dashboard `/page/` route returns 500 for
  the same file.
- Local `sync` command: preview, then publish only after an explicit `y`; the plan is re-checked before writing
  (`qa_hub/sync.py`).

### Test evidence (hub layer)
| Command | Result |
|---------|--------|
| `python -m unittest discover -s tests` (repo) | 137 run, OK, 1 skipped (the existing symlink skip) |
| Same, after extracting the rebuilt ZIP to a clean folder | 137 run: 136 passed, 1 skipped; demo script ran clean |
| `python -m unittest discover -s tests -t .` (current, this branch) | 184 run, 183 passed, 1 skipped (IT-23 symlink, pre-existing) |
| `tests/test_history.py` | 20 run, OK: first-write failure, failure after one success, OS error, programming-error propagation, corrupt sandbox page, read-only preview, older-database migration, dashboard `/page/` over HTTP |

### Live verification (Confluence test parent, synthetic KAN tickets)
- **Run 1 (publish):** one Fix Card created under the Confluence test parent; both synthetic tickets linked.
- **Run 2 (publish, verification changed on one ticket):** the same page was updated to version 2. No duplicate page.
- **Dashboard restart:** the dashboard was restarted on the live-demo database with the site URL set. It shows runs #2 and #1,
  with run #2 as the latest. The only page link is the browser URL form. No gateway URL appears in the output.
- **Not done:** no new Confluence write for this addendum.
- **Logged-in browser check: VERIFIED.** The Fix Card was opened in a logged-in Confluence browser session (the link produced by the dashboard fix). It shows the card title, both linked synthetic Jira tickets, the shared System and Cause, and the updated Verification on the second ticket. Live identifiers stay redacted.

### Known limitations (qa_hub, after this change)
- Live Confluence 409 conflicts and stale-version updates are not exercised offline; only fake transports and the
  sandbox were run. The sandbox ignores the version it is given on update and can reuse a page id after a deletion
  (`code-review.md`, QR-04 and QR-05).
- A read failure during planning is not recorded in history, because no publish was attempted.
- A changed cause at hub level, and the dashboard HTTP handler beyond the corrupt-page route, are not covered by tests.
- No lock between concurrent publishes; a Ctrl+C during a write is not handled specially.
- Earlier writes are not rolled back after a failure. A re-run converges.

### Open items before merge
- Python 3.10 CI and the IT-23 symlink test (as listed above).
- Logged-in browser check of the Fix Card link: done (see Live verification).
- Decide whether the `qa_hub` live path ships in this PR or in a separate sandbox-approved PR.
- The live `sync` publish has not been run; it needs approved live credentials and a parent page.
