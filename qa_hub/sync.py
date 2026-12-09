"""`python -m qa_hub sync`: live preview, then publish only the previewed changes after an explicit y.

The preview is read-only. Writes happen only if the plan has creates or updates, the user answers y, and a
fresh read of Jira and Confluence still produces the same plan. A changed plan is shown again and the user
is asked again. Any other answer (n, Enter, Ctrl+C, end of input) publishes nothing.
"""
from __future__ import annotations

from .confluence import LiveConfluence, PublishError, browser_url
from .demo import DEFAULT_PROFILE, ProfileError, load_profile, plan_live, print_preview
from .hub import apply_plan, record_publish
from .store import Store

PREVIEW_TITLE = "QA Knowledge Hub - SYNC PREVIEW (nothing is published unless you answer y)"


def _signature(issues, analysis, items):
    """Everything the write depends on: ticket keys, card ids, actions, body hashes and existing page versions."""
    keys = tuple(sorted(str(issue.get("key", "")) for issue in issues))
    cards = tuple((item.card_id, item.action, item.keys, item.sha256,
                   (item.existing.page_id, item.existing.version) if item.existing else None) for item in items)
    return (keys, analysis.tickets_read, cards)


def _pending(items):
    return [item for item in items if item.action in ("create", "update")]


def _confirm(ask) -> bool:
    try:
        answer = ask("Publish these changes to Confluence? [y/N] ")
    except (KeyboardInterrupt, EOFError):
        return False
    return answer.strip().lower() in ("y", "yes")


def run_sync(profile_path, env, out, err, ask=input) -> int:
    try:
        profile = load_profile(profile_path)
    except ProfileError as exc:
        err(f"error: {exc}")
        return 2
    planned = plan_live(profile, env, err, need_history=False)
    if isinstance(planned, int):
        return planned
    issues, analysis, items = planned
    print_preview(profile, issues, items, out, PREVIEW_TITLE)
    if not _pending(items):
        out("No changes to publish.")
        return 0

    while True:
        if not _confirm(ask):
            out("Not published. Nothing was written to Confluence.")
            return 0
        fresh = plan_live(profile, env, err, need_history=False)
        if isinstance(fresh, int):
            return fresh
        new_issues, new_analysis, new_items = fresh
        if _signature(new_issues, new_analysis, new_items) == _signature(issues, analysis, items):
            break
        out("The plan changed since the preview, so nothing was published. New preview:")
        print_preview(profile, new_issues, new_items, out, PREVIEW_TITLE)
        issues, analysis, items = new_issues, new_analysis, new_items
        if not _pending(items):
            out("No changes to publish.")
            return 0
    return _publish(profile, env, out, err, analysis, items)


def _publish(profile, env, out, err, analysis, items) -> int:
    """Writes exactly the items of the confirmed plan (unchanged items write nothing), then records the run."""
    source = f"jql: {profile['jql']}"
    data_dir = profile["data_dir"]
    data_dir.mkdir(parents=True, exist_ok=True)
    target = LiveConfluence(env["CONFLUENCE_BASE_URL"], env["CONFLUENCE_EMAIL"], env["CONFLUENCE_API_TOKEN"],
                            profile["space"], profile["parent_id"], allow_write=True,
                            web_base=profile["confluence_web_url"])
    store = Store(data_dir / "hub.sqlite3")
    try:
        try:
            results = apply_plan(items, target)
        except PublishError as exc:
            record_publish(store, target_kind="live", source=source, analysis=analysis, planned=len(items),
                           error=exc)
            err(f"error: publish failed: {exc}. Earlier writes were not rolled back; run sync again to converge.")
            return 5
        run_id = record_publish(store, target_kind="live", source=source, analysis=analysis,
                                planned=len(items), results=results)
    finally:
        store.close()
    out(f"Published. Recorded run #{run_id}.")
    out("Confluence links:")
    for result in results:
        page = result["page"]
        link = browser_url(page.url, profile["confluence_web_url"]) if page else None
        out(f"  {result['card_id']} [{result['action']}]: {link or '(no browser URL)'}")
    return 0


__all__ = ["run_sync", "DEFAULT_PROFILE"]
