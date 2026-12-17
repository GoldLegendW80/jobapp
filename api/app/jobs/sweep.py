"""Sweeps: search the job websites a user ticked in Find jobs and keep the new postings
(SPEC-jobs.md, Sweep). Runs in the worker (app/worker.py).

One sweep, `run_sweep(sweep_id)`:
1. Claim. The sweep row (made `running` by POST /api/jobs/sweeps, the first login wizard or a
   scheduled tick) is locked and checked: still running, never picked before (a row picked by
   a worker that then died is failed at once instead of half run again). The user comes from
   the row, never from the queue message. New runs use the search and skills frozen under the
   profile row lock at creation; pre-v1 rows without `stats.search_scope` explicitly retain
   claim-time profile reads. Without a ticked website, company board, alert e-mail or job feed,
   or with a search section that no longer validates, the sweep fails with a clear message.
2. Search, in two steps (owner, 2026-10-31: "Run sources in parallel"). First the sources that
   make no browser call run side by side (`_side_by_side`), each with its own time cap and
   politeness, all within SWEEP_TIMEOUT_S of the sweep's start: the alerts hook
   (app/mail/alerts/source.py, the job alert e-mails of every provider turned on, SPEC-mail.md),
   the feed hook (app/jobs/feeds, `FeedRunner`: Arbeitnow, Himalayas, Adzuna), and the `apis`
   hooks the worker gives (the company boards, app/jobs/boards/run.py, and LinkedIn's public
   job search, app/browser/sources `Runner.linkedin`). Then, once they all ended, the browser
   hook (app/browser/sources, `Runner.websites`) runs every ticked website through the
   interactive finder (app/browser/finder.py), one website after the other, as long as they
   take (B20, owner 2026-11-04): only BROWSER_SEARCH_MAX_S from the sweep's start, the guard
   against a dead process below arq's own timeout, and the run's Cancel end them. Then the
   postings this sweep stored are read by the posting reader (app/jobs/reader.py, jobs J19), then
   rated for career and culture (app/jobs/match.py `SweepRater`, jobs J52), each within its own
   bound, their failures never the sweep's. A source that failed is tried once more after
   the others' first attempt (browser B24, `_retry`, below). A hook that
   raises ends alone (logged, each one): the others run to their end, then the
   sweep fails as it did when that hook ran alone, and the websites do not start. A commit that
   does not settle lets go of the row (`Commits.unsettled`): the others stop at their next page,
   board, message or request (`abandoned`) instead of reading to their caps. Each source names
   itself in `current_board` when it starts and clears it when it ends only while it still names
   it (`release_board`).
3. Store. Each batch of findings the finder verified on its detail page is stored as it is
   reported (`Commits`, jobs J11 and J11b, below): scored against the user's skills, moved to
   `skipped` when a never apply rule matches, counted as a duplicate when the user has it. The
   sources running side by side store through the same `Commits`, one commit at a time, so two
   of them finding the same posting at the same moment make one row.
4. Progress. The sweep row's `stats` is rewritten as the run goes, so GET /api/jobs/sweeps/{id}
   and its event stream show it live; `heartbeat_at` moves with it. Each source writes its own
   entry of `stats.sources`; a write takes a copy of the whole stats on the event loop and
   writes it under the commits' lock, so concurrent sources never clobber one another. Big
   answers (a company board, a job feed page, a LinkedIn page) are parsed one at a time per
   sweep (`Plan.parsing`, `parse_one`), whatever source they come from.
5. End. `done` with the duration, or `failed` with a short error (time limit, cancellation, a
   bug); the row is never left running by a sweep that returns.

Company job boards are back (owner, 2026-10-30, reversing "Delete it" of 2026-10-28), rebuilt
in app/jobs/boards: the person's `company_boards`, read through their ATS's public API before
the websites (worker.run_sweep gives app/jobs/boards/run.py's hook among the `apis`),
one source of the frozen scope and of `stats.sources` per board (`mode` "api", `kind` "board").
The freelance feeds and the fixed browser readers stay deleted (owner, 2026-10-28), and the old
`boards` key of the profile stays dropped on the next read or save (app/profile/schemas.py). A
sweep row written before keeps its stats as stored (`boards_*`, the feed and reader entries of
`sources`), and the history reads them; new rows still write `boards_total` and the other board
counters, at zero (the boards are counted in `sources`), so an older release reads every row.

never_apply rules are free text in the profile. A rule's terms are what follows its first colon,
split on commas and semicolons, remarks in parentheses removed: "No cybersecurity roles: cyber,
security, pentest, threat (Harald, 2026-10-06)" has the terms cyber, security, pentest, threat.
They use apply's shared matcher (`jobs.never_apply`) on the company and title: case, accents,
compatibility forms, hidden characters and lookalike letters are folded, and terms match whole
words, optional plurals and the start or end of a glued word. A rule without a colon has no
terms and matches nothing. The person's own rules are the only ones: the app adds no rule of its
own about a kind of role (owner, 2026-11-05).

Stale sweeps: a running sweep beats every HEARTBEAT_S (`heartbeat_at`), whatever its websites do.
One picked by a worker whose heartbeat is older than STALE_AFTER (the worker died), or one never
picked within NOT_PICKED_AFTER of its start (the worker is down, or the message was lost), is
failed by `reap_stale`: the worker runs it every minute and at start, the api before it starts a
new sweep for the user. A worker crash therefore blocks a user's next sweep for about two
minutes at most, and a sweep waiting behind other users' sweeps is not failed for waiting.
Schedules (app/jobs/schedule.py): automatic sweeps are off unless the user enables
`search.sweep_schedule`, or a saved search's own schedule (jobs J32). `scheduled_due` lists the
(user, slot) pairs a worker tick must start, `start_scheduled` starts one under an advisory lock,
recording the slot in the sweep's stats, so each slot fires once; a slot that meets the person's
running sweep waits in the line (app/jobs/searches.py), which `start_next` starts when that
sweep ends.

Nothing here logs posting texts.
"""

import asyncio
import contextlib
import contextvars
import copy
import dataclasses
import hashlib
import json
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker, undefer

from app import queue as queues
from app.agents.runs import WorkflowRef
from app.identity.models import User
from app.jobs import (
    criteria_badge,
    languages,
    posting_titles,
    schedule,
    scoring,
    searches,
    service,
    signals,
    text_marks,
)
from app.jobs import slug as slugs
from app.jobs.boards import catalog as boards
from app.jobs.importer import kind
from app.jobs.models import (
    ContractType,
    Job,
    JobEvent,
    JobEventKind,
    JobStatus,
    SavedSearch,
    Sweep,
    SweepRequest,
    SweepStatus,
    SweepTrigger,
)
from app.jobs.never_apply import NeverApplyRule
from app.jobs.visible_text import visible, visible_line
from app.opportunities import pay as pays
from app.profile import matching
from app.profile.models import Profile
from app.profile.schemas import SearchSection, SkillsSection, SweepSchedule

logger = logging.getLogger("app.sweep")

SWEEP_TZ = ZoneInfo("Europe/Paris")
HEARTBEAT_S = 15.0
STALE_AFTER = timedelta(minutes=2)
NOT_PICKED_AFTER = timedelta(minutes=20)
# The sources that make no browser call, from the sweep's start (each has its own cap within).
SWEEP_TIMEOUT_S = 15 * 60
# B20 (owner, 2026-11-04): the job websites read in the browser run as long as they take; the
# whole sweep's bound from its start, below the sweep job's (arq's timeout, worker.py), only ends
# a dead process.
BROWSER_SEARCH_MAX_S = 24 * 60 * 60
DESCRIPTION_CHARS = 300  # engine: description=text[:300]
POSTING_TEXT_MAX = 200_000
NEW_JOBS_LISTED = 200

CRASHED = "The worker stopped during this sweep. Start it again."
NOT_PICKED = "The worker did not pick up this sweep. Start it again."
# A sweep whose every source ended failed or not attempted (browser B25, owner 2026-11-17: a
# search run tells the truth): Failed, not Done; each source's line says its reason.
NO_SOURCE_WORKED = "No website of this search worked. Each one says why below."
# The outcomes of a source that count as working (`finish_source`).
WORKING = frozenset({"complete", "no_matches", "partial"})
TIMED_OUT = "The sweep took too long and was stopped."
INTERRUPTED = "The sweep was interrupted (the worker restarted). Start it again."
INTERNAL = "The sweep failed because of an internal error."
NO_WEBSITES = "Tick at least one job website or job feed in Find jobs, then start the search again."
SEARCH_INVALID = (
    "The search section of your profile no longer passes the checks. "
    "Open the Search tab of your profile and save it again."
)
QUEUE_DOWN = "The sweep could not be queued. Try again in a minute."
# `started_by` of the frozen scope of the first sweep, started at the end of onboarding.
ONBOARDING = "onboarding"


# --- filters ------------------------------------------------------------------------------------


def never_apply_rules(search: SearchSection) -> list[NeverApplyRule]:
    return [NeverApplyRule.parse(text) for text in search.never_apply]


def check_terms(search: SearchSection) -> None:
    """Raise re.error when a stored term list no longer compiles.

    The profile refuses such lists (schemas.check_joined compiles them exactly as
    matching.compile_terms does), so a sweep never sees one. Should one get through anyway (a
    regex engine that changed between the save and the sweep), `claim` fails the sweep with
    SEARCH_INVALID rather than search with a weakened exclude list."""
    for terms in (
        search.title_include,
        search.title_exclude,
        search.location,
        search.location_exclude,
    ):
        matching.compile_terms(list(terms.terms), terms.advanced_regex)


@dataclass(frozen=True)
class Posting:
    """One posting a job website showed, as a new job row takes it."""

    title: str
    location: str
    url: str
    published: str  # YYYY-MM-DD, "" when the page states no date
    text: str


def published_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


# --- what a sweep reads -------------------------------------------------------------------------


class InvalidSearchError(ValueError):
    """The stored search section does not pass the profile's checks any more."""


def load_search(
    db: Session, user_id: uuid.UUID, saved: SavedSearch | None = None
) -> SearchSection | None:
    """The user's search section, None when there is none; with `saved`, that saved search's
    criteria over the person's settings (jobs J32). Raises InvalidSearchError when the stored one
    no longer validates (never with its contents)."""
    sections = db.execute(
        sa.select(Profile.sections).where(Profile.user_id == user_id)
    ).scalar_one_or_none()
    raw = (sections or {}).get("search")
    if saved is not None:
        raw = searches.merged(raw if isinstance(raw, dict) else None, saved.criteria)
    if not isinstance(raw, dict):
        return None
    try:
        return SearchSection.model_validate(raw)
    except ValueError:
        raise InvalidSearchError("the stored search section does not validate") from None


def user_search(db: Session, user_id: uuid.UUID) -> SearchSection | None:
    """load_search for read-only views: a section that does not validate reads as none."""
    try:
        return load_search(db, user_id)
    except InvalidSearchError:
        return None


def has_websites(search: SearchSection | None) -> bool:
    return bool(search and any(site.enabled for site in search.interactive_sites))


def has_web(search: SearchSection | None) -> bool:
    """Whether a sweep of `search` searches the whole web ("Anywhere on the web", jobs J21)."""
    return bool(search and getattr(search, "web_search", True))


WEB_KEY = "anywhere"


def web_entry() -> dict[str, Any]:
    """The frozen source of "Anywhere on the web" (jobs J21): its stats entry, mode "web"."""
    return {"source_id": _source_id("web", WEB_KEY), "mode": "web", "kind": "web", "host": "web"}


def alert_keys(search: SearchSection | None) -> list[str]:
    """The providers whose job alert e-mails the person turned on (app/mail/alerts)."""
    if search is None:
        return []
    return [key for key, on in search.alert_emails.model_dump().items() if on]


def alert_entry(key: str) -> dict[str, Any]:
    """The frozen source of one provider's alert e-mails: its stats entry is "mail:<key>"."""
    return {
        "source_id": _source_id("mail", key),
        "mode": "mail",
        "kind": "alerts",
        "host": f"mail:{key}",
    }


def has_sources(search: SearchSection | None) -> bool:
    """Whether a sweep of `search` has something to read: an enabled website, an enabled company
    board, the alert e-mails of a provider (app/mail/alerts), or a ticked job feed (app/jobs/feeds,
    owner 2026-10-30)."""
    return (
        has_websites(search)
        or has_web(search)
        or bool(boards.enabled_boards(search))
        or bool(alert_keys(search))
        or bool(search and search.job_feeds)
    )


def linkedin_mode(search: SearchSection | None) -> str:
    """The mode a ticked LinkedIn runs in: `api` (LinkedIn's public job search, the default) or
    `llm_browser` (the finder agent in the person's browser), from `search.linkedin_search`."""
    if search is not None and getattr(search, "linkedin_search", "api") == "browser":
        return "llm_browser"
    return "api"


def _site_mode(search: SearchSection, site: Any) -> str:
    return linkedin_mode(search) if site.effective_platform == "linkedin" else site.mode


def _source_id(mode: str, *key: str) -> str:
    encoded = json.dumps([mode, *key], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:24]


def freeze_scope(
    profile: Profile | None,
    trigger: SweepTrigger,
    now: datetime,
    saved: SavedSearch | None = None,
) -> dict[str, Any]:
    """Private v1 intent, captured under the profile lock before the queue can see the run.

    Permissions are not frozen authority. Browser guards still read current server state.
    Old rows without search_scope retain the explicit claim-time legacy path below.
    `websites_only` is always true: the release before the deletion of the boards (owner,
    2026-10-28) reads it, and a row it claims after a rollback then reads no board either.
    With `saved` (jobs J32), its criteria over the person's settings, and its id and name, so
    the history keeps the name after a rename or a delete (`saved_search`).
    """
    sections = copy.deepcopy(profile.sections or {}) if profile else {}
    raw = sections.get("search")
    if saved is not None:
        raw = searches.merged(raw if isinstance(raw, dict) else None, saved.criteria)
    sources: list[dict[str, Any]] = []
    try:
        search = SearchSection.model_validate(raw) if isinstance(raw, dict) else None
    except ValueError:
        search = None  # a direct internal start still fails closed when claimed
    if search is not None:
        raw = search.model_dump(mode="json")
        # The release before LinkedIn's public job search refuses the key, and a sweep it
        # claims after a rollback would fail: the default is left out (the sweep reads the mode
        # from the frozen sources below, never from `search`), only "browser" is kept.
        if raw.get("linkedin_search") == "api":
            del raw["linkedin_search"]
        # The same for "Anywhere on the web" (J21): its default (on) is left out.
        if raw.get("web_search") is True:
            del raw["web_search"]
        # No board saved, or none listed: the key is not frozen at all. The release before the
        # company boards refuses it (extra="forbid"), so a queued run it claims after a
        # rollback stays valid unless the person really saved boards (SPEC-jobs, Company job
        # boards, the one way door).
        if not raw.get("company_boards"):
            raw.pop("company_boards", None)
        # No feed ticked: no key, as the profile stores it, so a sweep queued before a rollback
        # still validates under the release before, which refuses the key.
        if not raw.get("job_feeds"):
            raw.pop("job_feeds", None)
        # Every alert e-mail off: no key either, as the profile stores it (profile/service.py).
        alerts = raw.get("alert_emails")
        if isinstance(alerts, dict) and not any(alerts.values()):
            raw.pop("alert_emails", None)
    if search is not None:
        sources.extend(
            {
                **site.model_dump(mode="json"),
                "mode": _site_mode(search, site),
                "platform": site.effective_platform,
                "source_id": _source_id(_site_mode(search, site), site.url),
                "host": urlsplit(site.url).hostname,
            }
            for site in search.interactive_sites
            if site.enabled
        )
        # "Anywhere on the web" (jobs J21), run after the websites (`Runner.websites`).
        if has_web(search):
            sources.append(web_entry())
        # The ticked alert e-mails (app/mail/alerts). The entries keep this order; the sources
        # that make no browser call are read side by side (run_sweep).
        sources.extend(alert_entry(key) for key in alert_keys(search))
        # The ticked job feeds (app/jobs/feeds), in their own order.
        from app.jobs import feeds

        sources.extend(
            feeds.scope_entry(name) for name in feeds.FEED_NAMES if name in search.job_feeds
        )
        # The company boards (app/jobs/boards/run.py `entry_of`, the same identity), read before
        # the websites.
        sources.extend(
            {
                "source_id": _source_id("api", board.ats, board.board),
                "mode": "api",
                "kind": "board",
                "host": boards.api_host(board.ats, board.board),
                "query": f"{board.ats}:{board.board}",
                "company": board.company,
            }
            for board in boards.enabled_boards(search)
        )
    scope = {
        "version": 1,
        "profile_revision": profile.revision if profile else 0,
        "created_at": now.isoformat(),
        "trigger": trigger.value,
        "websites_only": True,
        "search": raw,
        "skills": sections.get("skills"),
        "sources": sources,
    }
    if saved is not None:
        scope["saved_search"] = {
            "id": str(saved.id),
            "name": saved.name,
            "revision": saved.revision,
        }
    return scope


def initial_sources(scope: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [
        {
            **{
                key: source[key]
                for key in ("source_id", "mode", "host", "query", "location", "company")
                if key in source
            },
            "kind": source.get("kind", source.get("platform", "")),
            "phase": "pending",
            "outcome": "not_attempted",
            "reason": None,
        }
        for source in (scope or {}).get("sources", [])
    ]


# --- stats --------------------------------------------------------------------------------------


@dataclass
class Stats:
    # The board counters stay, at zero: the release before the deletion of the boards (owner,
    # 2026-10-28) and the history read them on every row.
    boards_total: int = 0
    boards_done: int = 0
    boards_ok: int = 0
    boards_failed: list[dict[str, str]] = field(default_factory=list)
    current_board: str | None = None
    seen: int = 0
    matched: int = 0
    new: int = 0
    duplicates: int = 0
    skipped_by_rule: int = 0
    # Jobs J30: the new postings kept with a badge, outside the search's criteria.
    outside: int = 0
    # Jobs J31: the new postings kept from a card of a list, and those whose page a source read
    # after (their card's text replaced).
    listed: int = 0
    listed_read: int = 0
    invalid: int = 0
    duration: float | None = None
    picked_at: str | None = None
    heartbeat_at: str | None = None
    # The slot of a scheduled sweep (schedule.Slot.key), kept for its whole life: what makes
    # a slot fire once.
    schedule_slot: str | None = None
    # One entry per frozen selected source; pre-v1 rows retain reader-only entries.
    sources: list[dict[str, Any]] = field(default_factory=list)
    # The reading of the postings this sweep stored (jobs J19, reader.SweepReader): read,
    # refused, failed, left, and why it stopped (`skipped`); empty when nothing was to read.
    reading: dict[str, Any] = field(default_factory=dict)
    # Jobs J52: the career and culture rating of those postings (match.SweepRater): rated, left
    # (for the backlog), and why it stopped (`skipped`); empty when nothing was to rate.
    rating: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return asdict(self)

    def copy(self) -> "Stats":
        """An independent copy, taken on the event loop: what a write carries to its thread
        while the sources go on updating these stats."""
        return Stats(**copy.deepcopy(self.as_json()))


# The source ids the hook running in this task bound (`bind_source`): a retry goes to that hook.
_BOUND: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar("bound", default=None)


def bind_source(
    stats: Stats, mode: str, key: Sequence[str], entry: dict[str, Any]
) -> dict[str, Any]:
    """Reuse the frozen slot; pre-v1 readers keep their original unbound entry format."""
    source_id = _source_id(mode, *key)
    bound = _BOUND.get()
    if bound is not None:
        bound.add(source_id)
    for selected in stats.sources:
        if selected.get("source_id") == source_id:
            # A retry (B24) keeps what the first attempt stored: its postings count as any others.
            carried = (
                {name: selected[name] for name in SOURCE_COUNTERS if name in selected}
                | {"attempt": 2}
                if selected.get("first_attempt") is not None
                else {}
            )
            selected.update(entry, phase="running", outcome=None, reason=None)
            selected.update(carried)
            return selected
    stats.sources.append(entry)
    return entry


def finish_source(entry: dict[str, Any]) -> None:
    if not entry.get("source_id"):
        return
    error = entry.get("error")
    found = entry.get("found", 0)
    if error == "not_started":
        outcome = "not_attempted"
    elif error:
        outcome = "partial" if found else "failed"
    else:
        outcome = "complete" if found else "no_matches"
    entry.update(phase="done", outcome=outcome, reason=error)


def release_board(stats: Stats, source_id: str | None) -> None:
    """A source that ends clears `current_board` only while it still names that source: the
    sources running side by side each set it when they start, so another one may be reading."""
    if source_id is not None and stats.current_board == source_id:
        stats.current_board = None


def abandoned(plan: Any) -> bool:
    """True once the run let go of the row (`Commits.unsettled`): nothing it reads can be
    stored any more, so the sources running side by side stop at their next page, board,
    message or request instead of reading to their caps."""
    return getattr(getattr(plan, "commits", None), "unsettled", False) is True


# --- duplicates ---------------------------------------------------------------------------------

# The company of a posting a job website showed without naming its employer (jobs J11): stated
# as unknown, never the website's name, and only its address makes it a duplicate (two such
# postings with the same title are two employers).
UNKNOWN_EMPLOYER = "Employer not stated"
_UNNAMED_KEY = slugs.PostingKey.of(UNKNOWN_EMPLOYER, "", "", None).identity[0]


def _identity(key: slugs.PostingKey) -> tuple[str, str, str] | None:
    """The company, title and location rule's key, None for an unknown employer."""
    return None if key.identity[0] == _UNNAMED_KEY else key.identity


class Known:
    """The user's postings as duplicate keys and slugs, loaded once per sweep and kept up to date
    with what the sweep adds (slug.py rules; dict lookups instead of a scan per posting)."""

    def __init__(self, db: Session, user_id: uuid.UUID) -> None:
        self.urls: set[str] = set()
        self.identities: set[tuple[str, str, str]] = set()
        self.slugs: set[str] = set()
        # Which job a key is and the sources it names (browser B10: one posting found by two
        # sources is one row naming both). Filled by the constructor and `add`.
        self.jobs: dict[str | tuple[str, str, str], uuid.UUID] = {}
        self.sources: dict[uuid.UUID, str] = {}
        # Jobs J25: one job across boards (posting_titles.cross_key), the job and the day it
        # was found, read from the stored rows as they are (their titles cleaned to compare).
        self.cross: dict[tuple[str, str, str], tuple[uuid.UUID, date]] = {}
        # Jobs J31: the jobs seen only in a list, their own page not read (`Job.list_url`).
        self.listed: set[uuid.UUID] = set()
        # Jobs J36: the jobs this sweep stored or found again from a card, new or a duplicate.
        self.carded: set[uuid.UUID] = set()
        rows = db.execute(
            sa.select(
                Job.company, Job.title, Job.location, Job.url, Job.slug, Job.id, Job.source,
                Job.found_on, Job.list_url,
            )
            .where(Job.user_id == user_id)
            .order_by(Job.created_at)
        )  # fmt: skip
        for company, title, location, url, slug, job_id, source, found_on, listed in rows:
            self.add_stored(company, title, location, url, slug, job_id, source)
            self.add_cross(_stored_cross(company, title, location), job_id, found_on)
            if listed is not None:
                self.listed.add(job_id)

    def add(
        self,
        key: slugs.PostingKey,
        slug: str | None,
        job_id: uuid.UUID | None = None,
        source: str | None = None,
    ) -> None:
        if key.url is not None:
            self.urls.add(key.url)
        identity = _identity(key)
        if identity is not None:
            self.identities.add(identity)
        if slug:
            self.slugs.add(slug)
        if job_id is not None:
            if key.url is not None:
                self.jobs.setdefault(key.url, job_id)
            if identity is not None:
                self.jobs.setdefault(identity, job_id)
            self.sources[job_id] = source or ""

    def add_stored(
        self,
        company: str,
        title: str,
        location: str | None,
        url: str | None,
        slug: str | None,
        job_id: uuid.UUID,
        source: str | None,
    ) -> None:
        """A stored row's keys: as it was written, and as J25 writes a new finding (the title
        cleaned, the company the title names when none is stated), so a row stored before J25
        with "Data Scientist H/F" is still the same posting by its employer, title and location.
        The row itself is never edited."""
        self.add(slugs.PostingKey.of(company, title, location, url), slug, job_id, source)
        known = posting_titles.stated(company)
        cleaned = posting_titles.clean(title, known, location)
        named = known or cleaned.company or UNKNOWN_EMPLOYER
        self.add(slugs.PostingKey.of(named, cleaned.title, location, url), slug, job_id, source)

    def add_cross(
        self, key: tuple[str, str, str] | None, job_id: uuid.UUID, found_on: date | None
    ) -> None:
        """The newest row of a key wins (on a tie the later one): a copy is compared with the
        last time the job was found, never with an older row past the window."""
        if key is None or found_on is None:
            return
        kept = self.cross.get(key)
        if kept is None or found_on >= kept[1]:
            self.cross[key] = (job_id, found_on)

    def cross_job(self, key: tuple[str, str, str] | None, today: date) -> uuid.UUID | None:
        """The job found on another board this one is (J25), within WINDOW_DAYS of its day."""
        found = self.cross.get(key) if key is not None else None
        if found is None or abs((today - found[1]).days) > posting_titles.WINDOW_DAYS:
            return None
        return found[0]

    def copy(self) -> "Known":
        """An independent copy: a commit stages its keys there and publishes them after it."""
        other = Known.__new__(Known)
        other.urls, other.identities = set(self.urls), set(self.identities)
        other.slugs, other.jobs = set(self.slugs), dict(self.jobs)
        other.sources, other.cross = dict(self.sources), dict(self.cross)
        other.listed, other.carded = set(self.listed), set(self.carded)
        return other

    def job_of(self, key: slugs.PostingKey) -> uuid.UUID | None:
        """The job a duplicate is: by URL first, else by identity."""
        found = self.jobs.get(key.url) if key.url is not None else None
        identity = _identity(key)
        if found is None and identity is not None:
            found = self.jobs.get(identity)
        return found

    def note(self, job_id: uuid.UUID, source: str) -> str | None:
        """The job's sources with `source` added, None when it names it already or is full."""
        names = noted_sources(self.sources.get(job_id, ""))
        if not source or source in names or len(names) >= SOURCES_MAX:
            return None
        joined = SOURCES_SEP.join([*names, source])
        if len(joined) > SOURCES_CHARS:
            return None
        self.sources[job_id] = joined
        return joined

    def has(self, key: slugs.PostingKey) -> bool:
        return (key.url is not None and key.url in self.urls) or _identity(key) in self.identities


def _stored_cross(
    company: str | None, title: str, location: str | None
) -> tuple[str, str, str] | None:
    """The cross-board key of a stored row: its company, else the one its title names."""
    if posting_titles.stated(company) is None:
        company = posting_titles.clean(title, None, location).company
    return posting_titles.cross_key(company, title, location)


# A job's `source` names every source that found it, the first one first, joined by SOURCES_SEP
# (browser B10), at most SOURCES_MAX names and SOURCES_CHARS characters.
SOURCES_SEP = ", "
SOURCES_MAX = 4
SOURCES_CHARS = 600


def noted_sources(source: str | None) -> list[str]:
    return [name for name in (source or "").split(SOURCES_SEP) if name]


# --- one new job ---------------------------------------------------------------------------------


@dataclass
class Plan:
    """What a claimed sweep runs with."""

    sweep_id: uuid.UUID
    user_id: uuid.UUID
    rules: list[NeverApplyRule]
    skills: SkillsSection | None
    known: Known
    schedule_slot: str | None = None
    search: SearchSection | None = None  # for the score's bonus (scoring.bonus)
    search_scope: dict[str, Any] | None = None
    # The run's commits of verified findings (jobs J11b), set by run_sweep.
    commits: "Commits | None" = None
    # One parse of a big answer at a time for the whole run (`parse_one`), set by run_sweep.
    parsing: asyncio.Semaphore | None = None
    # Jobs J22: every saved title and place pair LinkedIn's public job search did not search,
    # by source id (its summary lists the first SEARCHES_LISTED): what its public page reads.
    linkedin_not_searched: dict[str, list[tuple[str, str | None]]] = field(default_factory=dict)
    # Jobs J36: the postings whose page a website's reading opened in this run, so two websites
    # of the search on one host never both open one.
    listed_tried: set[uuid.UUID] = field(default_factory=set)

    # Jobs J35: the person's languages when the sweep was claimed, what the badge's `language`
    # code of a posting found again reads.
    spoken: tuple[languages.Spoken, ...] | None = None

    @property
    def criteria(self) -> criteria_badge.Criteria:
        """The frozen criteria of the search the sweep ran, what a posting's badge reads (J30)."""
        return dataclasses.replace(criteria_badge.Criteria.of(self.search), spoken=self.spoken)

    @property
    def criteria_search_id(self) -> uuid.UUID | None:
        """The saved search the sweep ran (its frozen `saved_search`), None for the main one."""
        saved = (self.search_scope or {}).get("saved_search")
        try:
            return uuid.UUID(saved["id"]) if isinstance(saved, dict) else None
        except (KeyError, TypeError, ValueError):
            return None

    @property
    def flow(self) -> WorkflowRef:
        """The sweep's run in Activity (agents A10): its websites' agents and its reader."""
        scope = self.search_scope or {}
        scheduled = scope.get("trigger") == SweepTrigger.schedule.value
        onboarding = scope.get("started_by") == ONBOARDING
        return WorkflowRef(
            "job_search",
            self.sweep_id,
            "schedule" if scheduled else "onboarding" if onboarding else "search",
        )


@dataclass
class _NewJob:
    row: dict[str, Any]
    events: list[dict[str, Any]]
    rule: NeverApplyRule | None


def _new_job(
    plan: Plan,
    company: str,
    posting: Posting,
    source: str,
    now: datetime,
    contract: ContractType | None = None,
    work_mode: str | None = None,
    contract_stated: bool = False,
    list_url: str | None = None,
) -> _NewJob:
    """The row of a new job, already scored and rule-checked, and its events: created, sweep,
    then the ones service.apply_score, set_status and set_notes would have written. A company
    board (app/jobs/boards, filters.contract_of) states the contract it filtered on, a job feed
    (app/jobs/feeds) may state the contract type and the work mode; else both are read from the
    posting as for every source. Its badge (jobs J30) reads the sweep's frozen criteria."""
    text = posting.text[:POSTING_TEXT_MAX]
    rule = next((r for r in plan.rules if r.matches(company, posting.title)), None)
    score = (
        scoring.score(text, plan.skills, title=posting.title, search=plan.search)
        if plan.skills is not None and text.strip()
        else None
    )
    job_id = uuid.uuid4()
    slug = slugs.unique_slug(slugs.slugify(company, posting.title), plan.known.slugs)
    contract = contract or kind(posting.title, posting.location, posting.url)
    # Pay and work mode (opportunities O3): what the text and the location state in an accepted
    # shape, else nothing.
    pay = pays.pay_of(text, freelance=contract is ContractType.Freelance)
    work_mode = work_mode or pays.work_mode_of(posting.location)
    found_on = now.astimezone(SWEEP_TZ).date()
    published_on = published_date(posting.published)
    facts = criteria_badge.Facts(
        contract.value if contract_stated else None,
        getattr(work_mode, "value", work_mode),
        published_on,
        found_on,
        criteria_badge.nature_of(source),
    )
    row = {
        "id": job_id,
        "user_id": plan.user_id,
        "slug": slug,
        "company": company,
        "title": posting.title,
        "location": posting.location,
        "url": posting.url,
        "contract_type": contract,
        "source": source,
        "status": JobStatus.skipped if rule is not None else JobStatus.found,
        "fit": score.fit if score is not None else None,
        "fit_overridden": False,
        "competencies": list(score.competencies) if score is not None else [],
        "gaps": list(score.gaps) if score is not None else [],
        "description": text_marks.head(text, DESCRIPTION_CHARS) or None,
        "posting_text": text or None,
        "published_on": published_on,
        "pay_min": pay.min if pay else None,
        "pay_max": pay.max if pay else None,
        "pay_currency": pay.currency if pay else None,
        "pay_period": pay.period if pay else None,
        "work_mode": work_mode,
        **signals.stored(text),
        "found_on": found_on,
        "outside_criteria": criteria_badge.codes(facts, plan.criteria),
        "contract_stated": contract_stated,
        "criteria_search_id": plan.criteria_search_id,
        "list_url": list_url,
        "notes": rule.text if rule is not None else "",
        "legacy": {},
        "created_at": now,
        "updated_at": now,
    }
    data: list[tuple[JobEventKind, dict[str, Any]]] = [
        (JobEventKind.created, {"slug": slug, "via": "sweep"}),
        (JobEventKind.sweep, {"sweep_id": str(plan.sweep_id), "board": source}),
    ]
    if score is not None:
        data.append(
            (JobEventKind.fit, {"from": None, "to": score.fit, "manual": False, "via": "sweep"})
        )
    if rule is not None:
        data.append((JobEventKind.status, {"from": "found", "to": "skipped", "via": "never_apply"}))
        data.append((JobEventKind.note, {"from": "", "to": rule.text, "via": "never_apply"}))
    events = [
        {"job_id": job_id, "user_id": plan.user_id, "at": now, "kind": kind_, "data": payload}
        for kind_, payload in data
    ]
    return _NewJob(row=row, events=events, rule=rule)


# --- the sweep row ------------------------------------------------------------------------------


def _finish(sweep: Sweep, status: SweepStatus, now: datetime, error: str | None = None) -> None:
    sweep.status = status
    sweep.finished_at = max(now, sweep.started_at)
    sweep.error = error
    if any(s.get("source_id") for s in sweep.stats.get("sources", [])):
        sources = copy.deepcopy(sweep.stats["sources"])
        for source in sources:
            if not source.get("source_id") or source.get("phase") == "done":
                continue
            if source.get("phase") == "running":
                source["error"] = (
                    "sweep_failed" if status is SweepStatus.failed else "reader_interrupted"
                )
                finish_source(source)
            else:
                source.update(phase="done", reason=source.get("reason") or "reader_not_attempted")
        sweep.stats = {
            **sweep.stats,
            "sources": sources,
        }


def _stats_json(sweep: Sweep, stats: Stats) -> dict[str, Any]:
    """Progress owns counters; the locked persisted row owns immutable/control fields."""
    data = stats.as_json()
    stored = sweep.stats or {}
    for name in ("search_scope", "schedule_slot"):
        if name in stored:
            data[name] = copy.deepcopy(stored[name])
    if isinstance(stored.get("search_scope"), dict):
        previous = {s.get("source_id"): s for s in stored.get("sources", [])}
        updates = {s.get("source_id"): s for s in data["sources"]}
        data["sources"] = [
            _with_authority(
                {
                    **source,
                    **previous.get(source["source_id"], {}),
                    **updates.get(source["source_id"], {}),
                },
                previous.get(source["source_id"], {}),
            )
            for source in initial_sources(stored["search_scope"])
        ]
        # LinkedIn's public job search standing in for the browser search (jobs J20) has an
        # entry of its own, which the frozen scope does not list: kept, or no write carries it.
        frozen = {s["source_id"] for s in data["sources"]}
        data["sources"] += [
            source
            for source in updates.values()
            if source and source.get("fallback") and source.get("source_id") not in frozen
        ]
    return data


# What the platform guard's writers (opportunities/platforms/guard.py, browser B14) record in a
# source entry under the row lock: the locked row's value wins over a stale progress or final
# write of the same entry, so a reservation or a checkpoint is never lost.
GUARD_AUTHORITY = ("opened_at", "checkpoint_at", "platform")


def _with_authority(entry: dict[str, Any], stored: dict[str, Any]) -> dict[str, Any]:
    for name in GUARD_AUTHORITY:
        if stored.get(name) is not None:
            entry[name] = stored[name]
    return entry


def fail_sweep(
    sessions: sessionmaker[Session], sweep_id: uuid.UUID, error: str, now: datetime,
    stats: Stats | None = None,
) -> None:  # fmt: skip
    """Mark a sweep failed if it is still running (keeping the stats gathered so far)."""
    with sessions() as db:
        sweep = db.get(Sweep, sweep_id, with_for_update=True)
        if sweep is None or sweep.status is not SweepStatus.running:
            return
        if stats is not None:
            sweep.stats = _stats_json(sweep, stats)
        _finish(sweep, SweepStatus.failed, now, error)
        db.commit()


def claim(sessions: sessionmaker[Session], sweep_id: uuid.UUID, now: datetime) -> Plan | None:
    """Lock the sweep and turn it into a Plan, or None when there is nothing to run (gone, not
    running, picked before by a worker that died, or no ticked website: failed then)."""
    with sessions() as db:
        sweep = db.get(Sweep, sweep_id, with_for_update=True)
        if sweep is None or sweep.status is not SweepStatus.running:
            return None
        if sweep.stats.get("picked_at"):
            _finish(sweep, SweepStatus.failed, now, CRASHED)
            db.commit()
            return None
        try:
            scope = sweep.stats.get("search_scope")
            if "search_scope" not in sweep.stats:
                # Pre-v1 runs intentionally use claim-time profile values.
                search = load_search(db, sweep.user_id)
            elif not isinstance(scope, dict) or scope.get("version") != 1:
                raise InvalidSearchError("unsupported frozen scope")
            else:
                search = (
                    SearchSection.model_validate(scope["search"])
                    if scope["search"] is not None
                    else None
                )
            if search is not None:
                check_terms(search)
            error = NO_WEBSITES
        except (ValueError, KeyError, re.error):
            search, error = None, SEARCH_INVALID
        slot = sweep.stats.get("schedule_slot")
        stats = Stats(
            picked_at=now.isoformat(),
            heartbeat_at=now.isoformat(),
            schedule_slot=slot if isinstance(slot, str) else None,
        )
        sweep.stats = _stats_json(sweep, stats)
        if search is None or not has_sources(search):
            if error == SEARCH_INVALID:
                logger.warning(
                    "sweep failed: the stored search section does not validate",
                    extra={"sweep_id": str(sweep.id), "user_id": str(sweep.user_id)},
                )
            _finish(sweep, SweepStatus.failed, now, error)
            db.commit()
            return None
        skills = service.user_skills(db, sweep.user_id) if scope is None else None
        if isinstance(scope, dict) and scope.get("skills") is not None:
            with contextlib.suppress(ValueError):
                skills = SkillsSection.model_validate(scope["skills"])
        plan = Plan(
            sweep_id=sweep.id,
            user_id=sweep.user_id,
            rules=never_apply_rules(search),
            skills=skills,
            known=Known(db, sweep.user_id),
            schedule_slot=stats.schedule_slot,
            search=search,
            search_scope=copy.deepcopy(scope),
            spoken=languages.spoken_of(db, sweep.user_id),
        )
        db.commit()
    return plan


def save_progress(
    sessions: sessionmaker[Session], sweep_id: uuid.UUID, stats: Stats, now: datetime
) -> None:
    stats.heartbeat_at = now.isoformat()
    with sessions() as db:
        row = db.get(Sweep, sweep_id, with_for_update=True)
        if row is None or row.status is not SweepStatus.running:
            return
        row.stats = _stats_json(row, stats)
        db.commit()


def finish_done(
    sessions: sessionmaker[Session], sweep_id: uuid.UUID, stats: Stats, now: datetime
) -> None:
    stats.current_board = None
    stats.heartbeat_at = now.isoformat()
    with sessions() as db:
        sweep = db.get(Sweep, sweep_id, with_for_update=True)
        if sweep is None or sweep.status is not SweepStatus.running:
            return
        sweep.stats = _stats_json(sweep, stats)
        _finish(sweep, SweepStatus.done, now)
        if not any_source_worked(sweep.stats):
            sweep.status, sweep.error = SweepStatus.failed, NO_SOURCE_WORKED
        from app.apply import score_start  # apply imports this module

        score_start.wake(db, sweep.user_id, now)
        db.commit()


def any_source_worked(stats: dict[str, Any]) -> bool:
    """Whether a finished sweep had a source that worked (browser B25): True when one of its
    selected sources (a `source_id`) ended complete, no_matches or partial, or when it had no
    selected source at all (an older sweep, nothing to judge it by)."""
    selected = [s for s in stats.get("sources", []) if isinstance(s, dict) and s.get("source_id")]
    return not selected or any(source.get("outcome") in WORKING for source in selected)


# --- running a sweep ----------------------------------------------------------------------------


Clock = Callable[[], datetime]
# A source's run (the job websites' `Runner.websites`, the alert e-mails' run of
# app/mail/alerts/source.py, the job feeds' `FeedRunner`, the company boards' `Boards`, LinkedIn's
# public job search `Runner.linkedin`): given the plan, the stats, the progress save and the
# sweep's monotonic deadline. It stores what it finds through `plan.commits`.
BrowserHook = Callable[[Plan, Stats, Callable[[], Awaitable[None]], float], Awaitable[None]]
FeedHook = BrowserHook
# The reading of the postings the sweep stored (app/jobs/reader.py `SweepReader`), once every
# source ended: given the plan, the stats and the sweep's monotonic deadline.
ReaderHook = Callable[[Plan, Stats, float], Awaitable[None]]
# A hook that ran, with the sources it bound (`bind_source`): what its retry is for (`_retry`).
Ran = tuple[BrowserHook, set[str]]

# How many big answers a sweep parses at once (`parse_one`).
PARSES_AT_ONCE = 1


async def parse_one[R](
    parsing: asyncio.Semaphore | None, function: Callable[..., R], *args: Any
) -> R:
    """`function(*args)` off the event loop, one at a time per sweep when `parsing` (the plan's)
    is given: a company board's answer, a job feed's page and a LinkedIn page, parsed by sources
    that run side by side, are never all in memory at once (the worker's mem_limit, SPEC-jobs,
    Sweep). A parse whose caller is cancelled keeps the slot until its thread ended (as
    `Commits.progress` holds its write), so no cancellation lets two parses run at once."""
    if parsing is None:
        return await asyncio.to_thread(function, *args)
    async with parsing:
        task = asyncio.ensure_future(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # The thread cannot be stopped: the slot is given back once it ended, even when
            # the caller is cancelled again meanwhile.
            while not task.done():
                with contextlib.suppress(asyncio.CancelledError):
                    await asyncio.wait([task])
            if not task.cancelled():
                task.exception()  # retrieved: the caller is gone
            raise


async def run_sweep(
    sessions: sessionmaker[Session],
    sweep_id: uuid.UUID,
    clock: Clock,
    *,
    timeout_s: float = SWEEP_TIMEOUT_S,
    browser_s: float = BROWSER_SEARCH_MAX_S,
    heartbeat_s: float = HEARTBEAT_S,
    browser: BrowserHook | None = None,
    alerts: BrowserHook | None = None,
    feeds: FeedHook | None = None,
    apis: Sequence[BrowserHook | None] = (),
    reader: ReaderHook | None = None,
    rater: ReaderHook | None = None,
) -> None:
    """Run one sweep to its end (module docstring): `alerts`, `feeds` and the `apis` side by
    side within `timeout_s` of the start, then `browser` until `browser_s` from the start (B20:
    no time cap of its own), then `reader` on the postings stored, then `rater` on them (jobs
    J52), each within its own bound, before the end wakes Apply by itself. Never raises for a
    website's failure nor for the reading or the rating; any other error fails the sweep and is
    re-raised only for cancellation."""
    plan = await asyncio.to_thread(claim, sessions, sweep_id, clock())
    if plan is None:
        return
    started = time.monotonic()
    stats = Stats(
        picked_at=clock().isoformat(),
        schedule_slot=plan.schedule_slot,
        sources=initial_sources(plan.search_scope),
    )
    commits = plan.commits = Commits(sessions, plan, stats, clock)
    plan.parsing = asyncio.Semaphore(PARSES_AT_ONCE)

    def write() -> Awaitable[None]:
        # Called under the commits' lock, on the event loop: the copy holds every source's
        # entry as it is now, and no source changes it while the thread writes it.
        now = clock()
        stats.heartbeat_at = now.isoformat()
        return asyncio.to_thread(save_progress, sessions, sweep_id, stats.copy(), now)

    async def progress() -> None:
        await commits.progress(write)

    try:
        # The whole sweep: BROWSER_SEARCH_MAX_S, a guard against a dead process (B20).
        async with asyncio.timeout(browser_s):

            async def beat() -> None:
                while True:
                    await asyncio.sleep(heartbeat_s)
                    await progress()

            beating = asyncio.create_task(beat())
            try:
                # The sources that make no browser call side by side, within their own
                # deadline; a source still running at it fails the sweep, as before B20.
                async with asyncio.timeout(timeout_s):
                    ran = await _side_by_side(
                        [alerts, feeds, *apis], plan, stats, progress, started + timeout_s
                    )
                # Their retries (B24) beside the websites, within the same deadline.
                retrying = asyncio.create_task(
                    _retry(ran, plan, stats, progress, started + timeout_s)
                )
                try:
                    # Then the job websites, as long as they take (B20, owner 2026-11-04), told
                    # the sweep's own bound, and their retries. A commit that outlived its wait
                    # let go of the row: no website starts.
                    if browser is not None and not commits.unsettled:
                        websites = await _bound_by(
                            browser, plan, stats, progress, started + browser_s
                        )
                        if not commits.unsettled:
                            await _retry([websites], plan, stats, progress, started + browser_s)
                except BaseException:
                    retrying.cancel()
                    await asyncio.gather(retrying, return_exceptions=True)
                    raise
                await retrying
                if reader is not None and not commits.unsettled:
                    await _read_postings(reader, plan, stats, started + browser_s)
                if rater is not None and not commits.unsettled:
                    await _read_postings(rater, plan, stats, started + browser_s, "rating")
            finally:
                beating.cancel()
        stats.duration = round(time.monotonic() - started, 2)
        if await _settled(commits, sweep_id):
            await asyncio.to_thread(finish_done, sessions, sweep_id, stats, clock())
            logger.info(
                "sweep done",
                extra={"sweep_id": str(sweep_id), **_summary(stats)},
            )
    except TimeoutError:
        stats.duration = round(time.monotonic() - started, 2)
        if await _settled(commits, sweep_id):
            await asyncio.to_thread(fail_sweep, sessions, sweep_id, TIMED_OUT, clock(), stats)
    except asyncio.CancelledError:
        stats.duration = round(time.monotonic() - started, 2)
        try:
            settled = await asyncio.shield(_settled(commits, sweep_id))
        except asyncio.CancelledError:
            # A second cancellation: the run lets go of the row at once (no publication, no
            # end written over a commit still running), and reap_stale ends it.
            commits.abandon()
            raise
        if settled:
            await asyncio.shield(
                asyncio.to_thread(fail_sweep, sessions, sweep_id, INTERRUPTED, clock(), stats)
            )
        raise
    except Exception:
        logger.exception("sweep failed", extra={"sweep_id": str(sweep_id)})
        stats.duration = round(time.monotonic() - started, 2)
        if await _settled(commits, sweep_id):
            await asyncio.to_thread(fail_sweep, sessions, sweep_id, INTERNAL, clock(), stats)


async def _side_by_side(
    hooks: Sequence[BrowserHook | None],
    plan: Plan,
    stats: Stats,
    progress: Callable[[], Awaitable[None]],
    deadline: float,
) -> list[Ran]:
    """Run `hooks` (None skipped) at the same time, each to its own end: one that raises never
    stops the others, and the first error is raised once they all ended (the sweep then fails as
    when that hook ran alone). A cancellation (the sweep's time limit, the worker stopping)
    cancels every one of them and returns only once they all ended: no task outlives the run.
    Returns each hook with the sources it bound, for their retry (`_retry`)."""
    errors: list[Exception] = []
    ran: list[Ran] = []

    async def one(hook: BrowserHook) -> None:
        bound: set[str] = set()
        ran.append((hook, bound))
        _BOUND.set(bound)  # this task's own context
        try:
            await hook(plan, stats, progress, deadline)
        except Exception as error:  # the first is raised below, once the others ended
            # Every one is logged, not only the one raised: its type and its source, never a
            # posting's text.
            logger.exception(
                "sweep source failed",
                extra={
                    "sweep_id": str(getattr(plan, "sweep_id", None)),
                    "source": _hook_name(hook),
                    "error_type": type(error).__name__,
                },
            )
            errors.append(error)

    async with asyncio.TaskGroup() as group:
        for hook in hooks:
            if hook is not None:
                group.create_task(one(hook))
    if errors:
        raise errors[0]
    return ran


async def _bound_by(
    hook: BrowserHook,
    plan: Any,
    stats: Stats,
    progress: Callable[[], Awaitable[None]],
    deadline: float,
) -> Ran:
    """Run `hook` and say which sources it bound."""
    bound: set[str] = set()
    token = _BOUND.set(bound)
    try:
        await hook(plan, stats, progress, deadline)
    finally:
        _BOUND.reset(token)
    return hook, bound


# --- one retry of a source that failed (browser B24) ---------------------------------------------
#
# The owner (2026-11-10, #785): "si le run fail pour la recherche d'un job, je veux un seul nouvel
# essai. cela ne doit pas bloquer les autres." A source whose first attempt ended on a failure a
# second attempt can change (RETRIED) runs once more, by the hook that ran it, on a plan holding
# the sources to retry alone (`_narrowed`), once every other source of its step had its first
# attempt: the sources that make no browser call once the side by side step ended, beside the
# websites and within the sweep's SWEEP_TIMEOUT_S; the websites once their first attempts ended,
# each waiting for the person's browser as any website. A retry follows its source's own rules:
# LinkedIn's public job search is retried only once its cooldown is over (linkedin_guest.run).
# Its entry carries what the first attempt stored (`bind_source`), says `attempt` 2 and the first
# attempt's outcome (`first_attempt`). A source not retried for a rule of the run keeps its first
# outcome and says why (`not_retried`). A failure caused by the person or by a limit is never
# retried (NOT_RETRIED), nor any code not listed; a cancelled sweep retries nothing.

RETRIED = frozenset(
    {
        # The browser, its pages and the website's agent.
        "agent_failed",
        "browser_busy",
        "browser_memory",
        "browser_unavailable",
        "page_failed",
        "layout_changed",
        "lease_budget",
        "nothing_reported",
        "no_search_box",
        "search_refused",
        "unsupported_interaction",
        # LinkedIn's public job search, once its cooldown is over.
        "linkedin_rate_limited",
        # A job feed or a company board.
        "upstream_error",
        "timeout",
        "network",
        "invalid_response",
        "feed_failed",
        # The alert e-mails.
        "mail_unavailable",
        "mail_failed",
    }
)
NOT_RETRIED = frozenset(
    {
        # The person's to solve: a credential, a sign in, a security check, a cookie banner, a
        # permission, a key, a browser the person took, a Cancel, the saved criteria.
        "no_credential",
        "signin_wall",
        "platform_signin",
        "linkedin_signin",
        "no_job_list",
        "security_check",
        "cookie_wall",
        "linkedin_checkpoint",
        "permission_unavailable",
        "permission_checkpoint",
        "permission_revoked",
        "linkedin_off",
        "linkedin_paused",
        "mail_not_connected",
        "mail_needs_reconnect",
        "no_key",
        "key_unreadable",
        "key_refused",
        "lease_ended",
        "agent_cancelled",
        "unsupported_criteria",
        "no_titles",
        "guard_failed",
        # A limit, or a host's refusal a second ask within minutes meets again.
        "token_budget",
        "page_budget",
        "time_budget",
        "time_limit",
        "page_cap",
        "too_large",
        "rate_limited",
        "web_search_failed",
        "plan_unfinished",
        "blocked",
        "not_found",
        "host_rate_limited",
        "linkedin_daily",
        "platform_daily",
        "linkedin_searched_once",
        "linkedin_page_refused",
        "bad_address",
        # The run's own state.
        "store_failed",
        "store_refused",
        "not_started",
        "finding_persistence_pending",
    }
)
# A retry is not started this close to the bound of its step.
RETRY_MIN_S = 60.0
FAILED = ("failed", "partial")


def retry_planned(stats: Stats, source_id: str) -> dict[str, Any] | None:
    """The entry of `source_id` when its retry is planned and not yet bound."""
    for entry in stats.sources:
        if entry.get("source_id") == source_id and entry.get("first_attempt") is not None:
            return entry if entry.get("attempt") != 2 else None
    return None


def not_retried(entry: dict[str, Any], reason: str) -> None:
    """Its retry refused by a rule of the source or of the run: the first attempt stands. Set to
    None, never removed: a write keeps the stored row's keys the run's entry lacks."""
    first = entry.get("first_attempt")
    if isinstance(first, dict) and entry.get("attempt") == 2:
        entry.update(
            phase="done", outcome=first["outcome"], reason=first["reason"], error=first["reason"]
        )
    entry.update(attempt=1, first_attempt=None, not_retried=reason)


def _failed(stats: Stats, bound: set[str]) -> list[dict[str, Any]]:
    return [
        entry
        for entry in stats.sources
        if entry.get("source_id") in bound
        and entry.get("phase") == "done"
        and entry.get("outcome") in FAILED
        and entry.get("reason") in RETRIED
        and entry.get("first_attempt") is None
        and entry.get("not_retried") is None
        # LinkedIn's public job search stood in for its browser search (jobs J20): it took
        # the retry slot of both.
        and not entry.get("fallback")
    ]


# Jobs J22 (owner, 2026-11-18: "Yes, fall back to browser"): LinkedIn's public job search that
# ended on one of these before it searched every saved title and place pair is followed, in the
# same sweep, by LinkedIn's public job search page read in the browser for the pairs left
# (app/browser/sources/linkedin_page.py, after the websites). Never both it and the one retry
# (B24): a refusal is not retried while LinkedIn's cooldown runs, so the page takes its slot
# (`not_retried` LINKEDIN_PAGE, set by linkedin_guest when the runner reads the page); a failure
# retried or about to be is not followed by the page. Never after a search that already stood
# in for the browser search (J20, `fallback` "guest").
LINKEDIN_PAGE_AFTER = frozenset({"linkedin_rate_limited", "page_failed", "layout_changed"})
LINKEDIN_PAGE = "linkedin_page"


def linkedin_page_due(entry: dict[str, Any]) -> bool:
    """Whether LinkedIn's public page in the browser follows this entry (above)."""
    return (
        entry.get("mode") == "api"
        and entry.get("kind") == "linkedin"
        and entry.get("phase") == "done"
        and entry.get("outcome") in FAILED
        and entry.get("reason") in LINKEDIN_PAGE_AFTER
        and not entry.get("fallback")
        and entry.get("attempt") != 2
        and entry.get("first_attempt") is None
        and bool(entry.get("not_searched"))
    )


def _narrowed(plan: Any, ids: set[str]) -> Any:
    """The plan of a retry: the same, its search holding only the sources of `ids`."""
    search = plan.search
    alerts = search.alert_emails
    off = {key: False for key in alert_keys(search) if _source_id("mail", key) not in ids}
    boards_ = search.company_boards
    rest = copy.copy(plan)
    rest.search = search.model_copy(
        update={
            "alert_emails": alerts.model_copy(update=off),
            "job_feeds": [name for name in search.job_feeds if _source_id("api", name) in ids],
            "company_boards": None
            if boards_ is None
            else [b for b in boards_ if _source_id("api", b.ats, b.board) in ids],
            "interactive_sites": [
                site
                for site in search.interactive_sites
                if _source_id("api", site.url) in ids or _source_id("llm_browser", site.url) in ids
            ],
            # Anywhere on the web (jobs J21) runs again only when it is one of the retried.
            "web_search": has_web(search) and _source_id("web", WEB_KEY) in ids,
        }
    )
    return rest


async def _retry(
    ran: Sequence[Ran],
    plan: Plan,
    stats: Stats,
    progress: Callable[[], Awaitable[None]],
    deadline: float,
) -> None:
    """The one retry of the sources of `ran` that failed (above), side by side, within
    `deadline`. Never raises but for a cancellation: a hook that raises or outlives the deadline
    ends its retried sources there (`page_failed`, `time_budget`)."""
    planned = [(hook, _failed(stats, bound)) for hook, bound in ran]
    planned = [(hook, entries) for hook, entries in planned if entries]
    if not planned or plan.search is None or abandoned(plan):
        return
    every = [entry for _, entries in planned for entry in entries]
    if deadline - time.monotonic() < RETRY_MIN_S:
        for entry in every:
            not_retried(entry, "no_time")
        await progress()
        return
    for entry in every:
        entry["first_attempt"] = {
            "outcome": entry.get("outcome"),
            "reason": entry.get("reason"),
            "found": entry.get("found", 0),
            "postings": entry.get("postings", 0),
        }
    await progress()
    timed_out = False

    async def one(hook: BrowserHook, entries: list[dict[str, Any]]) -> None:
        narrowed = _narrowed(plan, {entry["source_id"] for entry in entries})
        try:
            await hook(narrowed, stats, progress, deadline)
        except Exception as error:
            logger.exception(
                "sweep source retry failed",
                extra={
                    "sweep_id": str(getattr(plan, "sweep_id", None)),
                    "source": _hook_name(hook),
                    "error_type": type(error).__name__,
                },
            )

    try:
        async with asyncio.timeout(max(0.0, deadline - time.monotonic())):
            async with asyncio.TaskGroup() as group:
                for hook, entries in planned:
                    group.create_task(one(hook, entries))
    except TimeoutError:
        timed_out = True
    for entry in every:
        await _retried(plan, stats, entry, timed_out)
    await progress()


async def _retried(plan: Plan, stats: Stats, entry: dict[str, Any], timed_out: bool) -> None:
    """How a planned retry ended: never started (a stop, a rule of its source), cut by the
    deadline or a raise, or ended by its source."""
    if entry.get("attempt") != 2:
        if entry.get("first_attempt") is not None:
            not_retried(entry, "not_started")
        return
    if entry.get("phase") == "running":
        commits = getattr(plan, "commits", None)
        if commits is not None:
            await commits.settle(entry["source_id"])
        entry["error"] = "time_budget" if timed_out else "page_failed"
        finish_source(entry)
        release_board(stats, entry["source_id"])
    elif entry.get("reason") == "not_started":
        not_retried(entry, "not_started")


async def _read_postings(
    reader: ReaderHook, plan: Plan, stats: Stats, deadline: float, phase: str = "reading"
) -> None:
    """The reading phase (jobs J19) or the rating phase (jobs J52): what it raises is logged and
    ends it alone, so a sweep never fails because of it; the postings it did not take stay for
    the backlog."""
    try:
        await reader(plan, stats, deadline)
    except Exception as error:
        logger.warning(
            "sweep rating failed" if phase == "rating" else "sweep reading failed",
            extra={"sweep_id": str(plan.sweep_id), "error_type": type(error).__name__},
        )


def _hook_name(hook: BrowserHook) -> str:
    """What a log line names a source hook by: its function or method (Runner.linkedin), else
    its class (Boards, FeedRunner, Reader)."""
    name = getattr(hook, "__qualname__", None)
    return name if isinstance(name, str) else type(hook).__name__


async def _settled(commits: "Commits", sweep_id: uuid.UUID) -> bool:
    """Close the run's commits; False (logged) when one outlived the wait: the sweep row then
    keeps its committed counts, running, until reap_stale ends it."""
    if await commits.settle(close=True):
        return True
    logger.warning(
        "sweep left to recovery: a commit of verified findings did not settle",
        extra={"sweep_id": str(sweep_id)},
    )
    return False


def _summary(stats: Stats) -> dict[str, Any]:
    from app.jobs import feeds  # feeds imports this module

    def is_feed(source: dict[str, Any]) -> bool:
        return source.get("mode") == "api" and source.get("kind") in feeds.FEED_NAMES

    def is_board(source: dict[str, Any]) -> bool:
        return source.get("kind") == "board"

    return {
        # The alert e-mails' entries ("mail") are neither websites nor feeds. LinkedIn read
        # through its public job search (mode "api", kind "linkedin") is a website.
        "websites": sum(
            1
            for source in stats.sources
            if source.get("host")
            and source.get("mode") != "mail"
            and not is_feed(source)
            and not is_board(source)
        ),
        "feeds": sum(1 for source in stats.sources if is_feed(source)),
        "boards": sum(1 for source in stats.sources if is_board(source)),
        "seen": stats.seen,
        "matched": stats.matched,
        "new": stats.new,
        "skipped_by_rule": stats.skipped_by_rule,
        "outside": stats.outside,
        "duration": stats.duration,
    }


# --- verified findings of the job websites (jobs J11 and J11b) ----------------------------------
#
# The interactive finder (app/browser/finder.py) reports postings it verified on their detail
# page in batches (finder.VerifiedBatch). Each batch is stored before the finder is told it was
# kept, in ONE transaction that also writes its counters into the locked sweep row, so the
# row's counts are those of the jobs stored, whatever happens to the worker next:
# - the job: `_new_job`: scored, status `found`, or `skipped` with the rule as its note when a
#   never apply rule of the person matches), the website's host as its source, the text code
#   read on the detail page, the employer and the published date only when the page states them
#   (UNKNOWN_EMPLOYER and no date otherwise, never the website's name or today), `legacy` empty;
# - what was observed: in the `sweep` event's `discovery` (the source, when the detail page was
#   read, the lines of the page that state the title, employer, date and location, and which of
#   those were unknown); never a page snapshot, the model's words, criteria or instructions;
# - duplicates: same address, or same employer, title and location, against the person's list
#   and this sweep's earlier postings. A row another request stored meanwhile (the insert's
#   conflict) is looked up, the person's own rows only, and is the duplicate this posting is;
# - the search's include, exclude, location and days filters are not applied again: the
#   criteria guided the browsing, and an unknown date or location is not a mismatch.
#
# `Commits` is the run's one path to that transaction. A batch is admitted only while its
# source runs (several sources run side by side, each admitted on its own); it then runs as a
# task of its own, so a cancelled caller (the model's tool call torn down, the source's time
# limit) does not abandon a commit half way: the commit runs to its end and its counters are
# published to the run's Stats and Known on the event loop, after it. Commits and the run's
# progress writes run one at a time, whatever source they come from, and each commit starts
# from the Known the commit before published: two sources finding the same posting at the same
# moment store one row, the second one counted a duplicate. A progress write never carries
# counts older than a commit it follows. When a source ends, `settle(source_id)` closes its
# admission and waits for its commits; before the end of the sweep, `settle(close=True)` closes
# every admission and waits for them all. The wait gives up once DRAIN_S passed with no write
# of the run ending (a commit queued behind another source's commits is not stuck; one the
# database holds is). A commit still running then leaves the sweep row as it is (running, with
# the counts committed so far) for `reap_stale`: no progress, no end is written that the commit
# could contradict, and no later source starts.
# A commit that fails may still have landed (its COMMIT reached the database, the answer was
# lost): it is never retried, and `recover_verified` reads the row and the person's list again,
# so the run's counts and duplicates are those stored.

DRAIN_S = 5.0
VERIFIED_COUNTERS = (
    "seen", "matched", "new", "duplicates", "skipped_by_rule", "outside", "listed", "listed_read",
)  # fmt: skip
SOURCE_COUNTERS = (
    "found", "postings", "duplicates", "skipped_by_rule", "outside", "listed", "listed_read",
)  # fmt: skip


class StoreRefusedError(Exception):
    """The batch was not stored: its source no longer admits batches, or the sweep row is no
    longer this run's (ended, reaped, gone)."""


def _counted(stats: Stats, source_id: str, delta: Stats, found: int) -> None:
    for name in VERIFIED_COUNTERS:
        setattr(stats, name, getattr(stats, name) + getattr(delta, name))
    for entry in stats.sources:
        if entry.get("source_id") == source_id:
            entry["found"] = entry.get("found", 0) + found
            entry["postings"] = entry.get("postings", 0) + delta.new
            entry["duplicates"] = entry.get("duplicates", 0) + delta.duplicates
            entry["skipped_by_rule"] = entry.get("skipped_by_rule", 0) + delta.skipped_by_rule
            entry["outside"] = entry.get("outside", 0) + delta.outside
            entry["listed"] = entry.get("listed", 0) + delta.listed
            entry["listed_read"] = entry.get("listed_read", 0) + delta.listed_read


def commit_verified(
    sessions: sessionmaker[Session],
    plan: Plan,
    known: Known,
    snapshot: Stats,
    source_id: str,
    source: str,
    findings: Sequence[Any],
    now: datetime,
    set_aside: Sequence[tuple[Any, str]] = (),
    listed: "ListedPage | None" = None,
) -> Stats | None:
    """Store one verified batch (above) with `known`, a copy of the plan's, and `snapshot`, a
    copy of the run's stats, both updated in place, the page reads the person's exclusions
    set aside, each with its exclusion (`_store_finding`), and what the app's read of the page
    of a posting kept from a card found (`listed`, J36). Returns the counters the batch added,
    or None when the row is not this run's any more: then nothing is written."""
    staged = replace(plan, known=known)
    delta = Stats()
    with sessions() as db:
        row = db.get(Sweep, plan.sweep_id, with_for_update=True, populate_existing=True)
        if row is None or row.user_id != plan.user_id or row.status is not SweepStatus.running:
            return None
        for finding in findings:
            _store_finding(db, staged, source_id, source, finding, delta, now)
        for finding, excluded in set_aside:
            _store_finding(db, staged, source_id, source, finding, delta, now, excluded)
        did = ("", False)
        if listed is not None:
            did = _listed_page(db, staged, source, listed, delta, now)
        _counted(snapshot, source_id, delta, len(findings))
        snapshot.heartbeat_at = now.isoformat()
        row.stats = _stats_json(row, snapshot)
        db.commit()
    if listed is not None:
        listed.done, listed.given_up = did
    return delta


def recover_verified(
    sessions: sessionmaker[Session], plan: Plan, source_id: str
) -> tuple[dict[str, int], dict[str, int], Known]:
    """After a failed commit: the locked row's verified counters (the run's and its source's)
    and a fresh Known of the person's own rows. The row's counters were written in the same
    transaction as the jobs, and every other write of the run carries the run's counts, which
    only grow: the larger of the row's and the run's is what is stored."""
    with sessions() as db:
        row = db.get(Sweep, plan.sweep_id, with_for_update=True, populate_existing=True)
        mine = row is not None and row.user_id == plan.user_id
        stored = (row.stats or {}) if mine else {}
        entry = next((s for s in stored.get("sources", []) if s.get("source_id") == source_id), {})

        def ints(data: dict[str, Any], names: Sequence[str]) -> dict[str, int]:
            return {n: data[n] for n in names if type(data.get(n)) is int}

        found = ints(stored, VERIFIED_COUNTERS), ints(entry, SOURCE_COUNTERS)
        known = Known(db, plan.user_id)
        db.rollback()
    return *found, known


def discovery_date(finding: Any) -> str:
    """Jobs J23: how a verified posting is dated, for the person (its event's `discovery`, the
    timeline's line): "exact" with a published date, "approximate" with only the page's own
    rough words for it ("il y a un mois", evidence `date_shown`), else "unknown"."""
    if finding.published_on:
        return "exact"
    return "approximate" if finding.evidence.get("date_shown") else "unknown"


class _Seen:
    """Jobs J39: a source's finding with its title, company, place (one line each) and text as a
    reader sees them (app/jobs/visible_text.py), so its keys, rules, score and signals read what is
    stored; every other attribute is the finding's own."""

    def __init__(self, finding: Any) -> None:
        self._finding = finding
        self.title = visible_line(finding.title)
        self.company = visible_line(finding.company) if finding.company else finding.company
        self.location = visible_line(finding.location)
        self.text = visible(finding.text)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._finding, name)


def seen(finding: Any) -> Any:
    """The finding as every source's store reads it (`_Seen`)."""
    return finding if isinstance(finding, _Seen) else _Seen(finding)


def _read_of(finding: Any) -> tuple[Posting, str, Any, ContractType | None, bool]:
    """A verified finding as the store reads it: the posting, its company, the cleaned title
    (`posting_titles.clean`), its contract and whether a word states it."""
    finding = seen(finding)
    # Jobs J25: the title without gender markers, board boilerplate and (J26) contract markers,
    # the company it names when none is stated; the title as shown stays in the posting's text.
    cleaned = posting_titles.clean(finding.title, finding.company, finding.location)
    company = finding.company or cleaned.company or UNKNOWN_EMPLOYER
    text = finding.text
    shown = posting_titles.title_key(finding.title)
    if cleaned.changed and f" {shown} " not in f" {posting_titles.title_key(text)} ":
        text = f"{finding.title}\n\n{text}"
    posting = Posting(
        cleaned.title, finding.location, finding.url, finding.published_on or "", text
    )
    # Jobs J26: the contract markers the title lost still make the contract type.
    given = getattr(finding, "contract", None)
    contract = given or (
        kind(f"{posting.title} {cleaned.contract}", posting.location, posting.url)
        if cleaned.contract
        else None
    )
    # Jobs J30: a source's CDI may be `kind`'s default (LinkedIn's, a board's), so a CDI counts
    # as stated only when a word says it.
    stated = (
        (given is not None and given is not ContractType.CDI)
        or bool(cleaned.contract)
        or criteria_badge.stated_contract(posting.title, posting.location, posting.url) is not None
    )
    return posting, company, cleaned, contract, stated


def _store_finding(
    db: Session, plan: Plan, source_id: str, source: str, finding: Any, delta: Stats,
    now: datetime, set_aside: str = "",
) -> None:  # fmt: skip
    """Store one verified finding; with `set_aside` (the exclusion of the person's that set its
    page aside before the store), only the page read of a posting kept from a card (J31)."""
    finding = seen(finding)
    posting, company, cleaned, contract, stated = _read_of(finding)
    key = slugs.PostingKey.of(company, posting.title, posting.location, posting.url)
    cross = posting_titles.cross_key(company, posting.title, posting.location)
    today = now.astimezone(SWEEP_TZ).date()
    list_url = getattr(finding, "list_url", None)
    if set_aside:
        job_id = plan.known.job_of(key) or plan.known.cross_job(cross, today)
        if job_id is not None and list_url is None and job_id in plan.known.listed:
            said = (
                contract or kind(posting.title, posting.location, posting.url) if stated else None
            )
            _page_read(db, plan, job_id, (posting, company, said), source, now, delta, set_aside)
            _badge_again(db, plan, job_id)
        return
    delta.seen += 1
    delta.matched += 1
    for _ in range(2):
        if plan.known.has(key) or plan.known.cross_job(cross, today) is not None:
            break
        new = _new_job(
            plan,
            company,
            posting,
            source,
            now,
            contract,
            getattr(finding, "work_mode", None),
            stated,
            list_url,
        )
        new.events[1]["data"]["discovery"] = {
            "source_id": source_id,
            "detail_read_at": finding.detail_read_at,
            "evidence": dict(finding.evidence),
            "date": discovery_date(finding),
            "unknown": [
                name
                for name, value in (
                    ("company", finding.company or cleaned.company),
                    ("published_on", finding.published_on),
                    ("location", finding.location),
                )
                if not value
            ],
            **({"title_shown": finding.title} if cleaned.changed else {}),
            **({"company_from_title": True} if cleaned.company and not finding.company else {}),
            **({"recruiter": True} if posting_titles.is_recruiter(company) else {}),
            **({"listed": {"list_url": list_url}} if list_url else {}),
        }
        inserted = db.execute(
            pg_insert(Job).values(new.row).on_conflict_do_nothing().returning(Job.id)
        ).scalar_one_or_none()
        if inserted is not None:
            db.execute(sa.insert(JobEvent), new.events)
            plan.known.add(key, new.row["slug"], new.row["id"], source)
            plan.known.add_cross(cross, new.row["id"], today)
            delta.new += 1
            delta.skipped_by_rule += new.rule is not None
            delta.outside += bool(new.row["outside_criteria"])
            if list_url:
                plan.known.listed.add(new.row["id"])
                plan.known.carded.add(new.row["id"])
                delta.listed += 1
            return
        # Another request stored this address or took this slug meanwhile: learn the person's
        # rows in the way, then decide again (a duplicate, or a free slug).
        rows = db.execute(
            sa.select(Job.company, Job.title, Job.location, Job.url, Job.slug, Job.id, Job.source)
            .where(Job.user_id == plan.user_id)
            .where(sa.or_(Job.url == new.row["url"], Job.slug == new.row["slug"]))
        )
        for company_, title, location, url, slug, job_id, noted in rows:
            plan.known.add_stored(company_, title, location, url, slug, job_id, noted)
    delta.duplicates += 1
    job_id = plan.known.job_of(key) or plan.known.cross_job(cross, today)
    if job_id is not None and list_url:
        plan.known.carded.add(job_id)
    joined = plan.known.note(job_id, source) if job_id is not None else None
    if joined is not None:
        db.execute(
            sa.update(Job)
            .where(Job.id == job_id, Job.user_id == plan.user_id)
            .values(source=joined, updated_at=Job.updated_at)
        )
    if job_id is not None and list_url is None and job_id in plan.known.listed:
        # Jobs J31: the page of a posting kept from a card was read: its text replaces the card's.
        said = contract or kind(posting.title, posting.location, posting.url) if stated else None
        _page_read(db, plan, job_id, (posting, company, said), source, now, delta)
    if job_id is not None:
        _badge_again(db, plan, job_id)


def _page_read(
    db: Session,
    plan: Plan,
    job_id: uuid.UUID,
    page: tuple[Posting, str, ContractType | None],
    source: str,
    now: datetime,
    delta: Stats,
    excluded: str = "",
) -> bool:
    """Jobs J31: a posting kept from a card of a list whose own page a source read since: the
    page's text replaces the card's, and its address the card's when it was found by the cross
    board key (the page that opens is the one Apply needs); the posting is scored again (a fit
    the person set stays) and read again by the posting reader, its date taken when it had
    none, the contract the page states (`page`: the posting, its company, the contract only when
    stated) taken when none was stated, the person's never apply rules read on the page's own
    title and company as at any store, else the exclusion that set the page aside (`excluded`):
    a posting still `found` is skipped with it as its note, and the mention removed, with a
    `sweep` event naming the list. Its badge follows (`_badge_again`). Counted in `delta` when
    it wrote (never for a row gone or whose page was read already), its skip by a rule too;
    whether it wrote."""
    plan.known.listed.discard(job_id)
    posting, company, stated = page
    job = db.execute(
        sa.select(Job)
        .where(Job.id == job_id, Job.user_id == plan.user_id)
        .options(undefer(Job.posting_text))
        .with_for_update()
    ).scalar_one_or_none()
    if job is None or job.list_url is None:
        return False
    read: dict[str, Any] = {"list_url": job.list_url}
    was = job.url
    if posting.url and posting.url != was and _moved(db, plan, job, posting.url):
        read["url_was"] = was
    # The steps are shared with the person's paste of the text (`service.set_listed_text`).
    delta.skipped_by_rule += service.page_text(
        db,
        job,
        posting.text[:POSTING_TEXT_MAX],
        (JobEventKind.sweep, {"sweep_id": str(plan.sweep_id), "board": source, "page_read": read}),
        now,
        rule=next((r for r in plan.rules if r.matches(company, posting.title)), None),
        excluded=excluded,
        skills=plan.skills,
        search=plan.search,
        via="sweep",
        published=published_date(posting.published),
        stated=stated,
    )
    job.updated_at = now
    db.flush()
    delta.listed_read += 1
    return True


@dataclass(eq=False)
class ListedPage:
    """Jobs J36: what the app's read of the page of a posting kept from a card found, for that
    posting (`job_id`, at the address it opened, `url`): `read` (the page's `finding`, with the
    person's exclusion that set it aside, `excluded`), `gone` (the liveness `closed` finding
    that closes it), else `unread` (with its `reason`: `walled` for a wall, a sign in, a check
    or a request to slow down, else ""). Set by the store once it committed: what it did (`done`:
    `read`, `closed`, `unread`, or "" when it left the posting as it was) and whether that
    failed reading was the posting's last try (`given_up`, service.PAGE_TRIES_DAYS)."""

    job_id: uuid.UUID
    url: str
    outcome: str
    finding: Any = None
    excluded: str = ""
    closed: Any = None
    reason: str = ""
    done: str = ""
    given_up: bool = False


@dataclass(frozen=True)
class Listed:
    """A posting kept from a card whose page the app may read (J36)."""

    id: uuid.UUID
    url: str
    title: str
    company: str
    location: str


LISTED_MAX = 200  # the postings one website's reading of pages loads at once


def _listed_rows(user_id: uuid.UUID, host: str) -> sa.Select[Any]:
    """The person's postings kept from a card that a website (`host`, a source the store names)
    found, still open to work on, not given up (service.given_up), and never closed by the app
    (a posting the person reopened after the app closed it: her reopen stands); `_listed` keeps
    those whose source names `host` exactly."""
    from app.jobs import liveness_check

    return sa.select(Job.id, Job.url, Job.title, Job.company, Job.location, Job.source).where(
        Job.user_id == user_id,
        Job.list_url.is_not(None),
        Job.url.is_not(None),
        Job.status.in_((JobStatus.found, JobStatus.shortlisted)),
        Job.source.contains(host, autoescape=True),
        Job.id.not_in(service.given_up(user_id)),
        Job.id.not_in(liveness_check.closed_by_the_app(user_id)),
    )


LISTED_ROWS_AT_ONCE = 500  # the rows streamed at a time while the exact filters pick them


def listed_key(day: date) -> Any:
    """Jobs J36: a posting's place among the older ones on `day` (in SWEEP_TZ): the md5 of the
    day and its id, the same all day long and another each day."""
    return sa.func.md5(sa.func.concat(day.isoformat(), sa.cast(Job.id, sa.Text)))


def _listed(row: Any, host: str, on_site: Callable[[str], bool]) -> bool:
    """A row of `_listed_rows` the website's reading opens: its source names `host` (not only a
    host that holds it) and its address is on the website's own hosts (`on_site`)."""
    return host in noted_sources(row.source) and on_site(row.url)


def listed_postings(
    sessions: sessionmaker[Session],
    user_id: uuid.UUID,
    host: str,
    on_site: Callable[[str], bool],
    first: set[uuid.UUID],
    day: date,
) -> list[Listed]:
    """Jobs J36: the postings a website's reading of pages tries (`_listed`), in order: those of
    `first` (the jobs this search stored or found again from a card, Known.carded), then the
    others, each group by `listed_key` of `day`, so the postings a reading holds at its end, which
    are not stored, do not stand first again each day, those of this search (the likeliest to be
    walled) included; at most LISTED_MAX of them."""
    order: list[Any] = [sa.case((Job.id.in_(sorted(first)), 0), else_=1)] if first else []
    statement = _listed_rows(user_id, host).order_by(*order, listed_key(day), Job.id)
    picked: list[Listed] = []
    with sessions() as db:
        rows = db.execute(statement.execution_options(yield_per=LISTED_ROWS_AT_ONCE))
        try:
            for row in rows:
                if _listed(row, host, on_site):
                    picked.append(Listed(row.id, row.url, row.title, row.company, row.location))
                    if len(picked) >= LISTED_MAX:
                        break
        finally:
            rows.close()  # its server side cursor, left open by the break
    return picked


def listed_left(
    sessions: sessionmaker[Session], user_id: uuid.UUID, host: str, on_site: Callable[[str], bool]
) -> int:
    """Jobs J36: how many of the person's postings kept from a card a website's reading of pages
    would still try (`_listed`)."""
    statement = _listed_rows(user_id, host).execution_options(yield_per=LISTED_ROWS_AT_ONCE)
    with sessions() as db:
        return sum(_listed(row, host, on_site) for row in db.execute(statement))


def _listed_page(
    db: Session, plan: Plan, source: str, page: ListedPage, delta: Stats, now: datetime
) -> tuple[str, bool]:
    """Jobs J36: store what the app's read of a page found; what it did (ListedPage.done) and
    whether it was the posting's last try. A page that shows the posting is read as a search's
    report of it (`_page_read`, its badge again); a gone page closes it as the liveness check
    does (`liveness_check.store`, never a posting the app closed before); a failed reading is a
    `sweep` event with service.PAGE_UNREAD, once a day. A posting whose page was read
    meanwhile, whose address changed, or that the liveness rule leaves open is left as it is."""
    from app.jobs import liveness_check

    if page.outcome == "read":
        posting, company, _cleaned, contract, stated = _read_of(page.finding)
        said = contract or kind(posting.title, posting.location, posting.url) if stated else None
        wrote = _page_read(
            db, plan, page.job_id, (posting, company, said), source, now, delta, page.excluded
        )
        if wrote:
            _badge_again(db, plan, page.job_id)
        return ("read" if wrote else ""), False
    job = service.lock_job(db, plan.user_id, page.job_id)
    if job is None or job.list_url is None:
        return "", False
    if page.outcome == "gone":
        moved = job.url == page.url and liveness_check.store(db, job, page.closed, now)["moved"]
        return ("closed" if moved else ""), False
    days = set(
        db.scalars(
            sa.select(service.unread_day()).where(
                JobEvent.job_id == job.id,
                JobEvent.user_id == plan.user_id,
                JobEvent.kind == JobEventKind.sweep,
                JobEvent.data.has_key(service.PAGE_UNREAD),
            )
        )
    )
    today = now.astimezone(SWEEP_TZ).date()
    if today in days:
        return "unread", False  # today's failed reading is written already
    unread = {"list_url": job.list_url, "tries": len(days) + 1}
    if page.reason:
        unread["reason"] = page.reason
    data = {"sweep_id": str(plan.sweep_id), "board": source, service.PAGE_UNREAD: unread}
    service.add_event(db, job, JobEventKind.sweep, data, now)
    return "unread", len(days) + 1 >= service.PAGE_TRIES_DAYS


def _moved(db: Session, plan: Plan, job: Job, url: str) -> bool:
    """Jobs J31: give a posting kept from a card the address of the page read for it, unless
    another of the person's postings holds that address (the card's then stays)."""
    try:
        with db.begin_nested():
            db.execute(
                sa.update(Job)
                .where(Job.id == job.id, Job.user_id == plan.user_id)
                .values(url=url, updated_at=Job.updated_at)
            )
    except IntegrityError:
        return False
    plan.known.add_stored(job.company, job.title, job.location, url, job.slug, job.id, job.source)
    return True


def _badge_again(db: Session, plan: Plan, job_id: uuid.UUID) -> None:
    """Jobs J30: a posting found again stays one row; its badge is computed again against this
    sweep's criteria, and this sweep's search becomes its search. Its `updated_at` stays."""
    row = db.execute(
        sa.select(
            Job.contract_type,
            Job.contract_stated,
            Job.work_mode,
            Job.published_on,
            Job.found_on,
            Job.source,
            Job.languages,
        ).where(Job.id == job_id, Job.user_id == plan.user_id)
    ).one_or_none()
    if row is None:
        return
    db.execute(
        sa.update(Job)
        .where(Job.id == job_id, Job.user_id == plan.user_id)
        .values(
            outside_criteria=criteria_badge.codes(criteria_badge.facts_of(row), plan.criteria),
            criteria_search_id=plan.criteria_search_id,
            updated_at=Job.updated_at,
        )
    )


class Commits:
    """The run's commits of verified batches (above): admitted per source, several sources at
    once, stored one at a time, each finished and published even when its caller is
    cancelled."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        plan: Plan,
        stats: Stats,
        clock: Clock,
        drain_s: float | None = None,
    ) -> None:
        self.sessions, self.plan, self.stats, self.clock = sessions, plan, stats, clock
        self.drain_s = DRAIN_S if drain_s is None else drain_s
        self._lock = asyncio.Lock()
        self._admitted: set[str] = set()
        self._closed = False
        # Each commit task and the source it stores for.
        self._running: dict[asyncio.Task[None], str] = {}
        self._writes = 0  # writes of the run ended (commits and progress): what `settle` watches
        self.unsettled = False  # a commit outlived `settle`: the row is left to reap_stale

    def admit(self, source_id: str) -> None:
        if not self._closed:
            self._admitted.add(source_id)

    async def save(
        self,
        source_id: str,
        source: str,
        batch: Any,
        set_aside: Sequence[tuple[Any, str]] = (),
        listed: ListedPage | None = None,
    ) -> None:
        """Store `batch` (None for no finding) for the running source `source_id`, with the page
        reads its exclusions set aside and the app's read of a page of a posting kept from a card
        (`listed`, J36) (`commit_verified`); StoreRefusedError when it is not admitted or the
        row refused it. A cancelled caller leaves the commit running."""
        if self._closed or source_id not in self._admitted:
            raise StoreRefusedError
        findings = () if batch is None else tuple(batch.findings)
        commit = self._commit(source_id, source, findings, tuple(set_aside), listed)
        task = asyncio.get_running_loop().create_task(commit)
        self._running[task] = source_id
        task.add_done_callback(self._ended)
        task.add_done_callback(_retrieved)  # a caller cancelled meanwhile never reads it
        await asyncio.shield(task)

    def _ended(self, task: "asyncio.Task[None]") -> None:
        self._running.pop(task, None)
        self._writes += 1

    async def _commit(
        self,
        source_id: str,
        source: str,
        findings: tuple[Any, ...],
        set_aside: tuple[tuple[Any, str], ...],
        listed: ListedPage | None = None,
    ) -> None:
        async with self._lock:
            if not findings and listed is None and not self.plan.known.listed:
                return  # set aside only, and no posting waits for its page: nothing to write
            # Taken under the lock: the Known the commit before published, and every source's
            # counters as they are now.
            snapshot = self.stats.copy()
            known = self.plan.known.copy()
            try:
                delta = await asyncio.to_thread(
                    commit_verified, self.sessions, self.plan, known, snapshot, source_id,
                    source, findings, self.clock(), set_aside, listed,
                )  # fmt: skip
            except Exception:
                await self._recover(source_id)
                raise
            if delta is None:
                raise StoreRefusedError
            if self.unsettled:
                return  # the run let go of the row: nothing more is published
            vars(self.plan.known).update(vars(known))
            _counted(self.stats, source_id, delta, len(findings))

    async def _recover(self, source_id: str) -> None:
        """The failed commit may have landed: take the row's counts and the person's list as
        they are stored (`recover_verified`). When even that read fails, the run lets go of
        the row, whose counters are those of its jobs, for reap_stale."""
        try:
            counters, entry_counters, known = await asyncio.to_thread(
                recover_verified, self.sessions, self.plan, source_id
            )
        except Exception:
            logger.exception("reading a sweep again after a failed commit failed")
            self.abandon()
            return
        if self.unsettled:
            return
        known.carded |= self.plan.known.carded  # J36: an order only, kept from this run
        for name, value in counters.items():
            setattr(self.stats, name, max(getattr(self.stats, name), value))
        for entry in self.stats.sources:
            if entry.get("source_id") == source_id:
                for name, value in entry_counters.items():
                    entry[name] = max(entry.get(name, 0), value)
        vars(self.plan.known).update(vars(known))

    def abandon(self) -> None:
        """Let go of the row: no batch is admitted, nothing is published or written again."""
        self._admitted.clear()
        self._closed = self.unsettled = True

    async def progress(self, write: Callable[[], Awaitable[None]]) -> None:
        """A progress write of the run: never beside a commit (it would write counts without
        the commit's), held to its end even when its caller is cancelled, and none once the run
        let go of the row."""
        if self.unsettled:
            return
        async with self._lock:
            if self.unsettled:
                return
            task = asyncio.ensure_future(write())
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                await asyncio.wait([task])  # its thread ends before another write starts
                raise
            finally:
                self._writes += 1

    async def settle(self, source_id: str | None = None, *, close: bool = False) -> bool:
        """Stop admitting `source_id` (every source when None, for good with `close`) and wait
        for its commits (all of them when None) while the run's writes move: False once
        drain_s passed with none ending and one still running. The run must not write the
        row's end then, and no later source starts."""
        if source_id is None:
            self._admitted.clear()
        else:
            self._admitted.discard(source_id)
        self._closed = self._closed or close
        while pending := {
            task
            for task, of in self._running.items()
            if not task.done() and (source_id is None or of == source_id)
        }:
            writes = self._writes
            await asyncio.wait(pending, timeout=self.drain_s)
            if self._writes == writes and not all(task.done() for task in pending):
                self.abandon()
                break
        return not self.unsettled


def _retrieved(task: asyncio.Task[None]) -> None:
    """A refused or failed commit was told to its caller, when it still had one."""
    if not task.cancelled():
        task.exception()


# --- maintenance --------------------------------------------------------------------------------


def reap_stale(
    db: Session,
    now: datetime,
    user_id: uuid.UUID | None = None,
    *,
    stale_after: timedelta = STALE_AFTER,
    not_picked_after: timedelta = NOT_PICKED_AFTER,
) -> int:
    """Fail every running sweep (of one user, or of everyone) that is stale (module docstring):
    picked, with a heartbeat older than `stale_after`; or never picked, started more than
    `not_picked_after` ago. Returns how many; the caller commits."""
    query = sa.select(Sweep).where(Sweep.status == SweepStatus.running).with_for_update()
    if user_id is not None:
        query = query.where(Sweep.user_id == user_id)
    reaped = 0
    for sweep in db.execute(query).scalars():
        picked = bool(sweep.stats.get("picked_at"))
        heartbeat = sweep.stats.get("heartbeat_at") if picked else None
        try:
            last = datetime.fromisoformat(heartbeat) if heartbeat else sweep.started_at
        except (TypeError, ValueError):
            last = sweep.started_at
        if now - last > (stale_after if picked else not_picked_after):
            _finish(sweep, SweepStatus.failed, now, CRASHED if picked else NOT_PICKED)
            reaped += 1
    db.flush()
    return reaped


INVALID_LOG_EVERY = timedelta(hours=1)
# user id -> when its invalid section was last logged by scheduled_due (this process only).
_invalid_logged: dict[uuid.UUID, datetime] = {}


def _log_due(user_id: uuid.UUID, now: datetime) -> bool:
    """Whether the invalid-section warning of this user is due again (at most hourly)."""
    last = _invalid_logged.get(user_id)
    if last is not None and timedelta(0) <= now - last < INVALID_LOG_EVERY:
        return False
    _invalid_logged[user_id] = now
    return True


@dataclass(frozen=True)
class DueSweep:
    user_id: uuid.UUID
    slot: schedule.Slot
    # The saved search the slot is of (jobs J32), None for the main search; its slot key holds it.
    saved_search_id: uuid.UUID | None = None


def slot_taken(db: Session, user_id: uuid.UUID, key: str) -> bool:
    """Whether the user already has a sweep for this schedule slot (whatever its status), or a
    request in the line that holds it, waiting or taken back (jobs J32)."""
    swept = (
        sa.select(sa.literal(True))
        .select_from(Sweep)
        .where(
            Sweep.user_id == user_id,
            Sweep.trigger == SweepTrigger.schedule,
            Sweep.stats["schedule_slot"].astext == key,
        )
    )
    waiting = sa.select(sa.literal(True)).where(
        SweepRequest.user_id == user_id, SweepRequest.schedule_slot == key
    )
    return bool(db.execute(swept.union_all(waiting).limit(1)).scalar())


def _saved_scheduled(db: Session) -> dict[uuid.UUID, list[SavedSearch]]:
    """The saved searches whose schedule is on, per person."""
    rows = db.execute(
        sa.select(SavedSearch)
        .where(SavedSearch.schedule["enabled"].as_boolean().is_(True))
        .order_by(SavedSearch.created_at, SavedSearch.id)
    ).scalars()
    found: dict[uuid.UUID, list[SavedSearch]] = {}
    for row in rows:
        found.setdefault(row.user_id, []).append(row)
    return found


def _saved_due(
    person: dict[str, Any] | None,
    rows: Sequence[SavedSearch],
    timezone: str,
    now: datetime,
    window: timedelta,
) -> list[tuple[schedule.Slot, uuid.UUID]]:
    """The due slots of the person's scheduled saved searches that have something to read, in
    the person's time zone, each keyed by its search (`schedule.of_search`)."""
    found = []
    for row in rows:
        try:
            merged = SearchSection.model_validate(searches.merged(person, row.criteria))
        except ValueError:
            continue
        if not has_sources(merged):
            continue
        plan = searches.schedule_of(row).of(timezone)
        found.extend(
            (schedule.of_search(slot, row.id), row.id) for slot in schedule.due(plan, now, window)
        )
    return found


def scheduled_due(
    db: Session, now: datetime, window: timedelta = schedule.WINDOW
) -> list[DueSweep]:
    """Every (user, slot) the tick at `now` must start (module docstring), oldest slot first:
    active users whose schedule is enabled, with a ticked website, for slots in the window
    that have no sweep yet, and the same for each of their scheduled saved searches (jobs J32),
    in the person's time zone. A disabled schedule, a section that does not validate, an
    inactive user or a user without a ticked website never appears; a section that does not
    validate while its stored schedule is on is logged (the user id, never the contents) at most
    once per user per INVALID_LOG_EVERY in this process, since the user expects sweeps that
    cannot run until the Search tab is saved again."""
    rows = db.execute(
        sa.select(Profile.user_id, Profile.sections)
        .join(User, User.id == Profile.user_id)
        .where(User.is_active.is_(True))
        .order_by(Profile.user_id)
    ).all()
    saved = _saved_scheduled(db)
    found = []
    for user_id, sections in rows:
        raw = (sections or {}).get("search")
        person = raw if isinstance(raw, dict) else None
        try:
            search = SearchSection.model_validate(raw) if person is not None else None
        except ValueError:
            stored = person.get("sweep_schedule") if person else None
            if (
                isinstance(stored, dict)
                and stored.get("enabled") is True
                and _log_due(user_id, now)
            ):
                logger.warning(
                    "scheduled sweep skipped: the stored search section does not validate, "
                    "the user must save the Search tab again",
                    extra={"user_id": str(user_id)},
                )
            continue
        timezone = schedule_of(search).timezone
        slots: list[tuple[schedule.Slot, uuid.UUID | None]] = []
        if search is not None and search.sweep_schedule.enabled and has_sources(search):
            slots.extend((slot, None) for slot in schedule.due(search.sweep_schedule, now, window))
        slots.extend(_saved_due(person, saved.get(user_id, []), timezone, now, window))
        found.extend(
            DueSweep(user_id=user_id, slot=slot, saved_search_id=saved_id)
            for slot, saved_id in slots
            if not slot_taken(db, user_id, slot.key)
        )
    return sorted(found, key=lambda item: (item.slot.at, str(item.user_id), item.slot.key))


def start_scheduled(db: Session, due: DueSweep, now: datetime) -> Sweep | None:
    """The `schedule` sweep of one slot, or None when the slot already has one, when its saved
    search is gone, or when the person has a sweep running: the slot then waits in the line as a
    request (jobs J32), never lost. The check and the insert run under a transaction-level
    advisory lock on (user, slot), the slot key holding the search, so two workers or two ticks
    can never both start it, and two searches due at the same minute both fire. The caller
    commits."""
    key = f"sweep-slot:{due.user_id}:{due.slot.key}"
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(sa.func.hashtextextended(key, 0))))
    if slot_taken(db, due.user_id, due.slot.key):
        return None
    saved = None
    if due.saved_search_id is not None:
        saved = searches.get(db, due.user_id, due.saved_search_id)
        if saved is None:
            return None
    try:
        row = start(db, due.user_id, SweepTrigger.schedule, now, saved=saved)
    except service.SweepRunningError:
        searches.add_request(
            db, due.user_id, due.saved_search_id, SweepTrigger.schedule, now, due.slot.key
        )
        return None
    row.stats = {**row.stats, "schedule_slot": due.slot.key}
    db.flush()
    return row


def schedule_of(search: SearchSection | None) -> SweepSchedule:
    return search.sweep_schedule if search is not None else SweepSchedule()


def start(
    db: Session,
    user_id: uuid.UUID,
    trigger: SweepTrigger,
    now: datetime,
    started_by: str | None = None,
    saved: SavedSearch | None = None,
) -> Sweep:
    """A new running sweep for the user, of `saved` or of the main search, after failing a stale
    one of theirs. Raises service.SweepRunningError when one is running; the caller commits."""
    profile = db.execute(
        sa.select(Profile).where(Profile.user_id == user_id).with_for_update()
    ).scalar_one_or_none()
    reap_stale(db, now, user_id)
    row = service.start_sweep(db, user_id, trigger, now)
    scope = freeze_scope(profile, trigger, now, saved)
    if started_by:
        scope["started_by"] = started_by
    row.stats = {**row.stats, "search_scope": scope, "sources": initial_sources(scope)}
    row.saved_search_id = saved.id if saved is not None else None
    db.flush()
    return row


def start_next(db: Session, user_id: uuid.UUID, now: datetime) -> Sweep | None:
    """The person's oldest request in the line started (jobs J32), or None when a sweep runs,
    none waits or the account is disabled. A request that holds a schedule slot starts as that
    slot's sweep. A search that lost its websites or no longer validates still starts, and its
    claim fails it with the reason, so the history says why and the line goes on. The caller
    commits."""
    db.execute(sa.select(Profile.user_id).where(Profile.user_id == user_id).with_for_update())
    if not db.execute(sa.select(User.is_active).where(User.id == user_id)).scalar():
        return None
    reap_stale(db, now, user_id)
    if service.running_sweep(db, user_id) is not None:
        return None
    request = db.execute(
        sa.select(SweepRequest)
        .where(SweepRequest.user_id == user_id, searches.WAITS)
        .order_by(SweepRequest.position)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if request is None:
        return None
    saved = None
    if request.saved_search_id is not None:
        saved = searches.get(db, user_id, request.saved_search_id)
    trigger, slot = request.trigger, request.schedule_slot
    db.delete(request)
    db.flush()
    if request.saved_search_id is not None and saved is None:
        return None  # its search is gone (a delete cascades to it): the next end or tick goes on
    row = start(db, user_id, trigger, now, saved=saved)
    if slot is not None:
        row.stats = {**row.stats, "schedule_slot": slot}
        db.flush()
    return row


BeginOutcome = Literal[
    "started",
    "running",
    "queued",
    "not_found",
    "no_websites",
    "search_invalid",
    "queue_down",
    "revision_conflict",
]


@dataclass(frozen=True)
class Begun[T]:
    """What `begin` did. `sweep_id` is the new sweep (started) or the one already running
    (running, queued), None otherwise; `view` is the caller's view of the new sweep, read before
    its commit; `request_id` and `place` the request in the line (queued)."""

    outcome: BeginOutcome
    sweep_id: uuid.UUID | None = None
    view: T | None = None
    request_id: uuid.UUID | None = None
    place: int | None = None


def _insert[T](
    sessions: sessionmaker[Session],
    user_id: uuid.UUID,
    now: datetime,
    view: Callable[[Sweep], T],
    profile_revision: int | None = None,
    started_by: str | None = None,
    saved_search_id: uuid.UUID | None = None,
    line: bool = False,
) -> Begun[T]:
    with sessions() as db:
        profile = db.execute(
            sa.select(Profile).where(Profile.user_id == user_id).with_for_update()
        ).scalar_one_or_none()
        if profile_revision is not None and profile_revision != (
            profile.revision if profile else 0
        ):
            return Begun("revision_conflict")
        saved = None
        if saved_search_id is not None:
            saved = searches.get(db, user_id, saved_search_id)
            if saved is None:
                return Begun("not_found")
        try:
            search = load_search(db, user_id, saved)
        except InvalidSearchError:
            return Begun("search_invalid")
        if not has_sources(search):
            return Begun("no_websites")
        try:
            row = start(db, user_id, SweepTrigger.manual, now, started_by, saved)
            begun = Begun("started", row.id, view(row))
            db.commit()
        except service.SweepRunningError:
            if line:
                # The profile row stays locked: the line's start (start_next) waits for this.
                running = service.running_sweep(db, user_id)
                request = searches.add_request(
                    db, user_id, saved_search_id, SweepTrigger.manual, now
                )
                place = searches.place_of(searches.waiting(db, user_id), request.id)
                begun = Begun(
                    "queued", running.id if running else None, request_id=request.id, place=place
                )
                db.commit()
                return begun
            db.rollback()
            running = service.running_sweep(db, user_id)
            if running is None:  # finished between the insert and this read
                return _insert(
                    sessions, user_id, now, view, profile_revision, started_by, saved_search_id
                )
            return Begun("running", running.id)
    return begun


async def begin[T](
    sessions: sessionmaker[Session],
    queue: queues.Queue,
    user_id: uuid.UUID,
    now: datetime,
    view: Callable[[Sweep], T],
    profile_revision: int | None = None,
    started_by: str | None = None,
    saved_search_id: uuid.UUID | None = None,
    line: bool = False,
) -> Begun[T]:
    """Start a sweep by hand and queue it for the worker: the one start of POST /api/jobs/sweeps,
    of the first login wizard's Start (opportunities O5) and of a search's Run (jobs J32, of
    `saved_search_id` or of the main search). No sweep without an enabled website
    (`no_websites`), or with a search section that no longer validates; the running one when the
    user has one, or with `line` a request in the line (`queued`); a queue that is down fails the
    new sweep at once, so it never blocks the next try."""
    begun = await asyncio.to_thread(
        _insert, sessions, user_id, now, view, profile_revision, started_by, saved_search_id, line
    )
    if begun.outcome != "started" or begun.sweep_id is None:
        return begun
    try:
        await queue.enqueue(
            "run_sweep",
            str(begun.sweep_id),
            queue=queues.SWEEPS,
            job_id=queues.sweep_job_id(begun.sweep_id),
        )
    except queues.QueueUnavailableError:
        await asyncio.to_thread(fail_sweep, sessions, begun.sweep_id, QUEUE_DOWN, now)
        return Begun("queue_down")
    return begun


def sweeps_of(db: Session, user_id: uuid.UUID, limit: int) -> Sequence[Sweep]:
    return list(
        db.execute(
            sa.select(Sweep)
            .where(Sweep.user_id == user_id)
            .order_by(Sweep.started_at.desc(), Sweep.id.desc())
            .limit(limit)
        ).scalars()
    )


def new_jobs(db: Session, user_id: uuid.UUID, sweep_id: uuid.UUID, limit: int) -> list[Job]:
    """The jobs a sweep added (by their `sweep` event), best fit first."""
    return list(
        db.execute(
            service.jobs_of(user_id)
            .where(Job.id.in_(service.added_by(user_id, sweep_id)))
            .order_by(sa.func.coalesce(Job.fit, -1).desc(), Job.company, Job.title)
            .limit(limit)
        ).scalars()
    )
