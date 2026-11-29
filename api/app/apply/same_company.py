"""A second application to the same company is said, never refused (apply A28, issue #906).

The owner's decision of 2026-11-01 stands (`direct.py`): an explicit Apply click is never refused
for the company, and nothing asks for a confirmation. The app says it instead, one sentence per
other application of the person at the same company:

- "You also apply to <company> with <title>." while that one is open (not ended, not sent);
- "You applied to <company> on <day>: <title>." when it was sent (`submitted`, `submit_unknown`)
  in the last `company_days` days (Full auto's days of its one per company rule, 30 by default),
  the day of its `submitted_at` in the person's time zone (`search.sweep_schedule.timezone`).

<company> and <title> are the other posting's own, on one line and cut at `NAME_MAX` characters.
At most `SAID_MAX` sentences, open ones first and the newest first in each part, then one that
counts the rest. A rehearsal (`dry_run`) is never sent, so it is never named.

Where: the answer of a click on Apply (`likes.on_apply`, through `service.start`: the answer's
`warnings` with the code `same_company`, and the `created` event with that code and the ids of
the applications named), the bulk Apply preview (`bulk_router.preview`: each item's
`same_company`, the other postings of the same click among them, before anything starts) and the
review queue's card (`queue_router`: each item's `same_company`, read with the queue).

The same company is the one Full auto's rule recognises (`caps.company_names`, `caps.same_company`,
the caps module's docstring): the posting's company and the form's ATS organisation, compared by
their keys (case, accents, punctuation, spacing, joining words and trailing legal forms aside), a
name and the same name followed by more words being one company. So "Example Robotics" and
"Example Robotics SA", or "Example" and "Example Network SA", are one company. A posting whose
company is not stated (empty, or the sweep's `UNKNOWN_EMPLOYER`) gives no sentence and is named in
none, whatever its form's organisation.

Declared open points, Full auto's own (`caps.py`): "Example" and "Example Bank" are one company
(a sentence too many); a company under an abbreviation or in another script is another one,
unless the ATS organisation matches (a sentence too few).
"""

import uuid
import zoneinfo
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import caps, states
from app.apply.models import ENDED, Application
from app.jobs import notices, sweep
from app.jobs.models import Job

CODE = "same_company"
SAID_MAX = 3
NAME_MAX = 120
_UNSTATED = caps.company_key(sweep.UNKNOWN_EMPLOYER)


def stated(company: str | None) -> bool:
    """Whether a posting names its employer: not empty once folded, not "Employer not stated"."""
    key = caps.company_key(company or "")
    return key != "" and key != _UNSTATED


def names_of(company: str | None, ats: str, form_url: str) -> caps.Names | None:
    """What a posting answers to (Full auto's names), None when its company is not stated."""
    return caps.company_names(company or "", ats, form_url) if stated(company) else None


@dataclass(frozen=True)
class Other:
    """Another application of the person a sentence may name (None: a posting of the same bulk
    click, not started yet)."""

    application_id: uuid.UUID | None
    posting_id: uuid.UUID
    company: str
    title: str
    names: caps.Names
    at: datetime  # when it was started, or sent
    sent_on: date | None = None  # None while it is open


def _zone(name: str) -> Any:
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo("UTC")


def others(db: Session, user_id: uuid.UUID, now: datetime, values: caps.Values) -> list[Other]:
    """The person's applications a sentence may name (module docstring), in one read."""
    since = now - timedelta(days=values.company_days)
    rows = db.execute(
        sa.select(
            Application.id,
            Application.posting_id,
            Application.state,
            Application.ats,
            Application.form_url,
            Application.created_at,
            Application.submitted_at,
            Job.company,
            Job.title,
        )
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == Application.user_id))
        .where(
            Application.user_id == user_id,
            Application.dry_run.is_(False),
            sa.or_(
                Application.state.not_in((*ENDED, *states.CLICKED)),
                sa.and_(Application.state.in_(states.CLICKED), Application.submitted_at >= since),
            ),
        )
    ).all()
    zone = _zone(values.timezone)
    found = []
    for app_id, posting_id, state, ats, form_url, created_at, sent_at, company, title in rows:
        names = names_of(company, ats, form_url)
        if names is None:
            continue
        sent = state in states.CLICKED and sent_at is not None
        found.append(
            Other(
                app_id,
                posting_id,
                company,
                title,
                names,
                sent_at if sent else created_at,
                sent_at.astimezone(zone).date() if sent else None,
            )
        )
    return found


def matching(
    names: caps.Names | None, posting_id: uuid.UUID, candidates: Iterable[Other]
) -> list[Other]:
    """The candidates of another posting at the same company as `names` (none for a company
    not stated)."""
    if names is None:
        return []
    return [
        one
        for one in candidates
        if one.posting_id != posting_id and caps.same_company(one.names, names)
    ]


def _one_line(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= NAME_MAX else line[: NAME_MAX - 1].rstrip() + "…"


def sentence(other: Other) -> str:
    company, title = _one_line(other.company), _one_line(other.title).rstrip(".")
    if other.sent_on is None:
        return f"You also apply to {company} with {title}."
    return f"You applied to {company} on {notices.long_date(other.sent_on)}: {title}."


def sentences(found: Sequence[Other]) -> list[str]:
    """What the person reads for `found` (module docstring)."""
    ordered = sorted(found, key=lambda one: (one.sent_on is not None, -one.at.timestamp()))
    said = [sentence(one) for one in ordered[:SAID_MAX]]
    rest = len(ordered) - SAID_MAX
    if rest > 0:
        many = "application" if rest == 1 else "applications"
        said.append(f"And {rest} more {many} to this company.")
    return said


def at_start(
    db: Session, user_id: uuid.UUID, posting: Job, ats: str, form_url: str, now: datetime
) -> list[Other]:
    """The applications named at a click on Apply on `posting`, whose form is `form_url`."""
    names = names_of(posting.company, ats, form_url)
    if names is None:
        return []
    return matching(names, posting.id, others(db, user_id, now, caps.settings_of(db, user_id)))


def of_queue(
    db: Session, user_id: uuid.UUID, rows: Sequence[Any], now: datetime
) -> dict[uuid.UUID, list[str]]:
    """The sentences of each card of the queue, by application: `rows` are the queue's
    (application, company, title)."""
    if not rows:
        return {}
    found = others(db, user_id, now, caps.settings_of(db, user_id))
    said: dict[uuid.UUID, list[str]] = {}
    for application, company, _ in rows:
        names = names_of(company, application.ats, application.form_url)
        lines = sentences(matching(names, application.posting_id, found))
        if lines:
            said[application.id] = lines
    return said
