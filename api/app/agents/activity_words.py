"""Why a step of a workflow run ended as it did, in the person's words (Activity, agents A14),
from the codes its row stores: a website's `reason`, a hiring panel's `failed`, an application's
end and the first sentence of its agent's report, a reading's count. Never from matching free
text. The sentences are those the person reads on the page of the thing itself: the search's
summary (web `features/jobs/helpers/labels.ts`, SOURCE_PROBLEMS, which
`test_a14_activity_says_why.py` keeps in step with this file), the panel's line
(`components/shared/documents/panel-panel.tsx`) and the job page's application line
(`features/apply/helpers/apply-state.ts`, `statusLine`).
"""

import re
from collections.abc import Iterable

# What each `reason` of a website (a sweep's source) means for the person.
SOURCE_PROBLEMS: dict[str, str] = {
    "layout_changed": "The page looked different from what the app knows, so nothing was kept "
    "from it.",
    "browser_busy": "Your browser was in use, so this site waits for the next search.",
    "lease_ended": "You took your browser back, so this site stopped. What was read is kept, "
    "the rest comes at the next search.",
    "time_budget": "The search ran out of time. What was read is kept.",
    "lease_budget": "The browser's time for this site ran out. What was read is kept, the rest "
    "comes at the next search.",
    "store_failed": "What this site found could not be saved, so it stopped there. Postings "
    "saved before are kept.",
    "page_failed": "A page did not load. What was read before is kept.",
    "browser_unavailable": "The browser could not be reached.",
    "not_started": "Not read this time, it comes at the next search.",
    "not_found": "This board was not found on its ATS. Check its address in Find jobs.",
    "blocked": "The ATS refused to answer for this board.",
    "rate_limited": "The ATS asked the app to slow down, so its other boards wait for the next "
    "search.",
    "host_rate_limited": "Its ATS asked the app to slow down earlier in this search, so this "
    "board waits for the next one.",
    "upstream_error": "The ATS answered with an error. The board is read again at the next search.",
    "timeout": "The ATS did not answer in time.",
    "network": "The ATS could not be reached.",
    "too_large": "The board's answer was too large to read.",
    "invalid_response": "The ATS answered something the app could not read.",
    "no_titles": "Add a title you want in Find jobs: a company board is never read whole.",
    "store_refused": "What this board found could not be saved, so it stopped there. Postings "
    "saved before are kept.",
    "linkedin_off": "LinkedIn is off for you, so it was not searched.",
    "linkedin_paused": "LinkedIn showed a security check, so all LinkedIn work is paused for a "
    "week. It was not searched.",
    "linkedin_daily": "LinkedIn had already been searched that day, so it was not searched.",
    "linkedin_signin": "LinkedIn needs you to sign in. Nothing else was opened on LinkedIn.",
    "linkedin_checkpoint": "LinkedIn showed a security check, so all LinkedIn work is paused "
    "for a week.",
    "linkedin_rate_limited": "LinkedIn asked the app to slow down, so its search stopped for "
    "this time. Postings saved before are kept.",
    "linkedin_searched_once": "LinkedIn was searched once through its public job search for "
    "all your LinkedIn addresses.",
    "linkedin_page_refused": "LinkedIn showed a sign in page or asked to slow down on its "
    "public job search page, so its search stopped for this time. Postings saved before are "
    "kept.",
    "permission_unavailable": "Searching this website needs your permission for it, so it was "
    "not opened. Tick it in Find jobs and save to give it.",
    "permission_revoked": "Your permission for this website was turned off during the search, "
    "so it stopped. What was read is kept.",
    "permission_checkpoint": "This website showed a security check, so it is paused for a "
    "week. It was not searched further.",
    "platform_daily": "This website had already been searched that day, so it was not searched.",
    "platform_signin": "This website needs you to sign in. Use Sign in beside it in Find jobs, "
    "then search again. Nothing else was opened on it.",
    "finding_persistence_pending": "Postings were read on this website, but saving them came "
    "with a later update.",
    "unsupported_interaction": "The website asked for something the app does not do, so the "
    "app refused it. Postings saved before are kept.",
    "guard_failed": "The browser could not take back a page outside this website, so the "
    "search of it stopped. Postings saved before are kept.",
    "browser_memory": "The browser ran short of memory again and again on this website, so its "
    "search stopped. Postings saved before are kept.",
    "unsupported_criteria": "Your search uses settings this website search does not take yet, "
    "so it was not opened.",
    "no_job_list": "This website showed no list of jobs, only a count or a prompt to create an "
    "account. Use Sign in beside it in Find jobs, then search again.",
    "cookie_wall": "A cookie banner on this website could not be declined, so it was not searched.",
    "signin_wall": "This website shows its jobs only to people signed in. Use Sign in beside it "
    "in Find jobs, then search again.",
    "no_search_box": "The assistant found no search box on this website, so it was not searched.",
    "search_refused": "The app refused the search on this website.",
    "security_check": "The website showed a security check the app's browser could not pass.",
    "nothing_reported": "The assistant read this website but reported no job and no reason. "
    "Postings saved before are kept.",
    "web_search_failed": "The web search failed twice in a row, so the searches planned were "
    "not all made. Postings saved before are kept.",
    "plan_unfinished": "The assistant stopped before it made every search planned, even after "
    "the app asked it twice to go on. What it found is kept.",
    "no_credential": "Add your model access in Account to search this website.",
    "agent_failed": "The assistant stopped before the end. Postings saved before are kept.",
    "agent_cancelled": "You cancelled the search of this website. Postings saved before are kept.",
    "page_budget": "The app read as many pages of this website as it may this time. What was "
    "read is kept.",
    "token_budget": "The assistant used all it may read on this site this time. What was read "
    "is kept.",
}
# A website whose code this file does not know, by its outcome: never the code itself.
SOURCE_PARTIAL = "It stopped before the end. What it found is kept."
SOURCE_FAILED = "It could not be searched this time."

# What a hiring panel's `failed` codes mean (documents.panel `_close`).
PANEL_FAILED: dict[str, str] = {
    "reviews": "No reviewer could read it.",
    "merge": "The list of mistakes could not be made.",
    "rebuild": "The rewrite did not finish.",
    "rebuild_busy": "The rewrite could not start while another change was running.",
    "posting_applied": "No rewrite: the posting was sent meanwhile, so the version sent stays.",
    "screen_after": "The screen could not read the new version.",
    "panel_error": "The panel stopped before its end.",
    "not_queued": "The panel could not start.",
}
PANEL_UNKNOWN = "The panel did not finish its review."
# The writer's first version stays the document whatever the panel did.
PANEL_KEPT = "The version written is kept."

# An application's end, as the job page says it, by its state and its `error_code`.
_FAILURES = {
    "documents_rendering": "your CV or letter was still being prepared after an hour",
    "interrupted": "it was interrupted",
    "internal_error": "something went wrong on our side",
    "form_changed": "the form changed while it was being filled",
    "code_shown": "the code you gave showed again, so the assistant stopped",
    # Apply A38: a browser lost under the assistant, after the retries when nothing was sent.
    "lease_ended": "the browser stopped working during it",
    "unavailable": "the browser could not be reached",
    "navigation_failed": "a page of the site did not load",
    "navigation_timeout": "a page of the site took too long to load",
}
_BLOCKED = {
    "documents_not_written": "Your CV or letter could not be written, so nothing was sent. The "
    "posting's documents say why: write them again there, then apply.",
    "no_documents": "This posting had no CV to send, so nothing was sent. Write one with the "
    "posting's documents, then apply.",
}
_BLOCKED_BY_RULE = "The last attempt was blocked by a rule. Nothing was sent."
_ENDS = {
    "refused_by_site": "The site showed errors after the click, so it did not accept the "
    "application. Check the screenshot, then try again.",
    "posting_closed": "The site says this posting is closed. Nothing was sent.",
}
_CANCELLED_BY_YOU = "cancelled_by_person"
_UNCONFIRMED = "We could not confirm this application. Look for a confirmation mail or on the site."
_STOPPED_AFTER_SEND = (
    "You stopped it after a send button had been clicked. Check the site or your mail."
)

# The end of a sentence: its mark, then a space or the text's end.
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")


def source(code: object, outcome: object) -> str | None:
    """Why a website ended partial or failed; None for one that worked."""
    if outcome not in ("partial", "failed"):
        return None
    said = SOURCE_PROBLEMS.get(code) if isinstance(code, str) else None
    return said or (SOURCE_PARTIAL if outcome == "partial" else SOURCE_FAILED)


def panel(codes: Iterable[str] | None) -> str:
    """Why a hiring panel did not end whole, from its `failed` codes."""
    said = list(dict.fromkeys(PANEL_FAILED.get(code, PANEL_UNKNOWN) for code in codes or ()))
    return " ".join([*(said or [PANEL_UNKNOWN]), PANEL_KEPT])


def first_sentence(text: object) -> str | None:
    """The first sentence of a free text (an agent's report), whitespace folded; None for none."""
    if not isinstance(text, str):
        return None
    folded = " ".join(text.split())
    if not folded:
        return None
    end = _SENTENCE_END.search(folded)
    return folded[: end.end()] if end else folded


def application(state: str, code: str | None, report: str | None = None) -> str | None:
    """Why an application ended as it did, as the job page says it, then the first sentence of
    its agent's report when it has one; None for one sent or still going."""
    if state == "failed":
        why = _FAILURES.get(code or "")
        said = f"The last attempt failed{': ' + why if why else ''}. Nothing was sent."
    elif state == "blocked":
        said = _BLOCKED.get(code or "", _BLOCKED_BY_RULE)
    elif state == "submit_unknown":
        said = _STOPPED_AFTER_SEND if code == _CANCELLED_BY_YOU else _UNCONFIRMED
    elif state in _ENDS:
        said = _ENDS[state]
    else:
        return None
    first = first_sentence(report)
    return f"{said} {first}" if first else said


def reading(saved: int, given: int, rated: bool) -> str:
    """What a reading run did with the postings it was given."""
    noun = "posting" if given == 1 else "postings"
    return f"{saved} of {given} {noun} {'rated' if rated else 'saved'}."
