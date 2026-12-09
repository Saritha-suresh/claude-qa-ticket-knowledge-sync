# QA Ticket-to-Knowledge Sync | Claude

1. Extract this ZIP and open this folder in **Claude Code**.
2. Open **START-HERE-PROMPT.md** and paste it into the assistant. The project root is the clean workspace for the separate assistant-led implementation.
3. See **CAPSTONE-CHECKLIST.md** for the eight stages and submission evidence.

A tested offline reference is bundled under **reference-demo/**. Follow its README if you want to run the demo immediately. It is deliberately excluded from Git, and is not evidence of work performed by your capstone assistant. Use the bundled synthetic fixtures only. No live Jira or Confluence connections are configured.

---

## Using the tool (added during implementation)

Offline and local only: it reads one **synthetic** Jira-style JSON snapshot and writes Markdown. It never contacts Jira, Confluence or any other service. Requires Python 3.10+ (standard library only; test suite run on Python 3.14.6 and 3.13.7; Python 3.10 itself is not yet verified, see verification.md).

**Preview (default, writes nothing):**

```powershell
python -m qa_sync --input fixtures\tickets-before.json --out demo-output\main
```

**Apply (writes into `--out` only):** add `--apply`.

```powershell
python -m qa_sync --input fixtures\tickets-before.json --out demo-output\main --apply
```

**Run the tests:**

```powershell
python -m unittest discover -s tests -v
```

Exit codes: `0` success (warnings such as Needs Review are allowed), `1` refused to overwrite a handwritten file (nothing written), `2` invalid input, bad usage, unsafe `--out`, or a write failure during `--apply`.

Use a separate `--out` per scenario, for example `demo-output\scenarios\split`, so runs do not affect one another. `demo-output/` is gitignored.

### What it does
- Done tickets are routed by explicit `work_type` to `manual/`, `automation/` or `performance/`. Unknown types go to Needs Review; tickets that are not Done are skipped.
- Verified blockers (system, error, confirmed cause, fix and verification all recorded) become one Fix Card in `fixes/`, linked from every matching ticket. Matching is exact on normalised system + error + cause. Placeholder values such as `TBD` or `unknown` do not count.
- Re-running updates the same files in place. A file without the tool's generated marker is never overwritten.

### Known limitations
- **Credential masking is best effort.** It catches obvious patterns only. The mandatory controls are the field allowlist and **synthetic-only input**; do not feed real tickets or credentials to this tool.
- **Complete snapshots only.** Input marked `"partial": true` is rejected. A bare list cannot be checked, so you must supply a complete snapshot; partial exports are unsupported.
- A ticket whose type changed since its page was written is **held** (no second page is created, the old page is untouched). Archive the old generated page outside the output folder, then re-run.
- A Fix Card no longer referenced is reported as **stale** and left on disk untouched; it is not deleted.
- A write failure during `--apply` is not rolled back; the report lists what was written. Re-running converges.
- No locking: do not run two applies against the same output folder at once.
- The Markdown export is an offline rehearsal. It is not evidence of any Jira or Confluence integration.

---

## QA Knowledge Hub (`qa_hub`) - Jira read, Confluence preview/publish, SQLite history, dashboard

Implements story **KAN-1** ("Sync verified QA fixes from Jira to Confluence"). It layers on top of `qa_sync` (validation, redaction, classification and Fix Card grouping are reused unchanged) and **does not alter the `python -m qa_sync` CLI**. Standard library only, Python 3.10+.

| Acceptance criterion | Where it is met |
|---|---|
| 1. Read two synthetic QA tickets and preview without writing to Confluence | `python -m qa_hub preview` (writes nothing: no Confluence, no SQLite, no files) |
| 2. After approval, publish one Fix Card linking both tickets under the approved parent | `python -m qa_hub publish --approve` (without `--approve`: exit 3, nothing written) |
| 3. A changed verification updates the same card, no duplicate | Card identity = system + error + cause; page found by title under the parent, then updated (version +1) |
| 4. Dashboard shows latest result and page link; SQLite history survives restarts | `python -m qa_hub dashboard` reads `hub.sqlite3` on every request |

### Quick start (offline, synthetic fixtures, local Confluence sandbox)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\hub_demo.ps1
python -m qa_hub dashboard --data-dir demo-output\hub-demo      # http://127.0.0.1:8765/
python -m unittest discover -s tests -v
```
Commands: `preview`, `publish [--approve]`, `history`, `dashboard [--port N] [--once file.html]`, `demo [--profile file]`, `sync [--profile file]`. Sources: `--jira-json fixtures\jira\jira-before.json` (offline) or `--jql "project = KAN"` (live read, GET only). Exit codes: 0 ok, 2 invalid input, 3 approval required, 4 live configuration missing, 5 read/publish failure.

### Live demo command (read-only preview, then dashboard)
`python -m qa_hub demo` reads the local profile `live-demo.local.json` (gitignored; start from `live-demo.example.json`). The profile holds only non-secret settings: `jql`, `jira_web_url`, `confluence_web_url`, `space`, `parent_id`, `data_dir`, `port` (default 8766). Credentials stay in the environment variables above and are never written to the profile or printed. Secret-like setting names or token-like values are refused.

```powershell
python -m qa_hub demo --profile live-demo.local.json
```

It runs a live, read-only preview and prints each Jira browser URL (`<jira_web_url>/browse/<KEY>`) and each Fix Card: an existing card shows its Confluence browser URL, a card that would be created shows `Not published yet`. It then prints the dashboard URL (`http://127.0.0.1:<port>/`) and serves the dashboard from the existing SQLite history in `data_dir`. Nothing is published, no browser is opened, and the Confluence target is find-only. Exit codes: 2 invalid profile, 4 credentials missing, 5 read failure or no existing history.

### Live sync (preview, then publish only after an explicit y)
`python -m qa_hub sync` uses `live-demo.local.json` by default (`--profile` to override). It fetches Jira and reads Confluence, prints the same preview as `demo`, then:
- **No creates or updates:** prints `No changes to publish.` and exits 0 without asking.
- **Creates or updates:** asks `Publish these changes to Confluence? [y/N]`. Only `y` or `yes` publishes. `n`, Enter, Ctrl+C or end of input publishes nothing.
- **After y:** fetches Jira and Confluence again. If the plan changed, it writes nothing, prints the new preview and asks again. Otherwise it writes only the previewed creates and updates, records the run in `hub.sqlite3` (`history` shows it) and prints one Confluence link per card.

Exit codes: 0 done, declined or no changes; 2 invalid profile or input; 4 credentials missing; 5 read or publish failure (the failed publish is recorded). `demo` stays read-only and never publishes.

### Synthetic Jira ticket convention
Facts live in the description as `Label: value` lines (Work type, Scenario, Environment, Test data, Work completed, Learning, Blocker status, System, Error, Cause, Fix, Verification); a `work-<type>` label also sets the type. See `fixtures/jira/`.

### Live mode (NOT exercised in this build - live verification pending)
Default target is a local sandbox folder (`<data-dir>/confluence-sandbox`). Live use needs environment variables (never stored or printed): `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` for `--jql`, and `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL`, `CONFLUENCE_API_TOKEN` plus `--live --space KEY --parent-id ID --approve` for Confluence writes. API base URLs may be `api.atlassian.com` gateways; browser links never use them: Confluence page links use `--web-url`/`CONFLUENCE_WEB_URL`, and Jira `/browse/<KEY>` links use `--jira-web-url`/`JIRA_WEB_URL` (ticket keys are plain text if no usable site URL exists). Live code paths are covered only by contract tests with fake transports. Use only an approved sandbox space and parent page, and synthetic tickets.

### Limits
Credential masking is best effort (see above); use synthetic data only. The local sandbox is a stand-in, not proof of Confluence behaviour. No locking between concurrent publishes.
