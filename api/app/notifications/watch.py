"""What there is to tell a person, read from the app's own rows: no code that applies, searches or
writes knows of notifications, and none can fail or wait for one.

- `waiting`: the applications and the site profiles that wait for the person now, the ones the
  Applications page counts (`queue_router.waiting_on`). Each wait is one key: a new question of
  the assistant is a new one.
- `ended`: what ended since a time: applications (Apply myself left out: the person was there),
  job searches, and the runs of Activity the person asked for and may have left.
- `due`: the follow ups due today, by the person's own day, after MORNING.

A notice names a role and a company. It never quotes an answer, a mail, a document or an error.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.agents import activity_router
from app.agents.models import AgentRun
from app.apply import applier, followup_service, queue_router
from app.apply.models import (
    Application,
    ApplicationAnswer,
    Mode,
    SiteProfileRun,
    SiteRunState,
    State,
)
from app.jobs.models import Job, Sweep, SweepStatus, SweepTrigger
from app.notifications.service import (
    APPLICATIONS,
    DOCUMENTS,
    FOLLOW_UPS,
    NEEDS_YOU,
    SEARCHES,
    Notice,
)

WAIT = "wait:"
# More waits than this found at once are told as one.
TOGETHER = 2
# A run is over once nothing of it moved for this long: its next step may be about to start.
SETTLED = timedelta(seconds=8)
# The runs of Activity are read only when an agent ended this recently: the read is not small.
RECENT = timedelta(minutes=10)
MORNING = 9

_WAITS = {
    State.ready: ("Ready for your approval", "check the form, then approve it."),
    State.refused_by_site: ("A site refused an application", "look at what it said."),
    State.submit_unknown: ("Was this application sent?", "the site did not confirm it."),
    State.rehearsed: ("A rehearsal is ready", "say if it may be sent."),
}
_ASKS = ("The assistant needs you", "it waits for your answer, or for you in the browser.")
_STUCK = ("An application needs you", "it cannot go on without you.")

_ENDS = {
    State.submitted: ("Application sent", "the application was sent."),
    State.failed: ("An application failed", "it was not sent."),
    State.blocked: ("An application was stopped", "it was not sent."),
    State.posting_closed: ("The posting closed", "the application was not sent."),
}

# The runs of Activity a person asks for and may leave: what is ready, and where it is. A chat is
# not among them (they wait for its answer), nor what the app does by itself.
_READY = {
    "posting_documents": "Your documents for a posting",
    "base_cv": "Your base CV",
    "offer_letter": "Your offer letter",
    "interview_prep": "Your interview preparation",
    "fill_profile": "Your documents, read for your profile",
    "about_you": "About you",
    "assess": "Your assessment",
    "follow_up": "Your follow up",
}
# Started by the app, or a part of an application, which tells its own end.
_NOT_ASKED = frozenset(
    activity_router.workflows.TRIGGERS[key].words
    for key in ("apply", "like", "like_review", "score", "schedule", "backlog", "titles_tick")
)
_ENDED_WELL = {"success": "ready", "partial": "ready, with a problem", "failure": "failed"}


def _sentence(title: str, company: str, rest: str) -> str:
    return f"{title} at {company}: {rest}"


def waiting(db: Session, user_id: uuid.UUID) -> list[Notice]:
    """Everything that waits for the person now."""
    rows = db.execute(queue_router.waiting_on(user_id)).all()
    asks: dict[uuid.UUID, int] = {
        application_id: count
        for application_id, count in db.execute(
            sa.select(ApplicationAnswer.application_id, sa.func.count())
            .where(
                ApplicationAnswer.user_id == user_id,
                ApplicationAnswer.application_id.in_([row[0].id for row in rows]),
                ApplicationAnswer.field_key.regexp_match(f"^{applier.ASK_KEY}[0-9]+$"),
            )
            .group_by(ApplicationAnswer.application_id)
        ).all()
    }
    found = []
    for application, company, title in rows:
        asked = application.needs == applier.WAITS
        says, rest = _ASKS if asked else _WAITS.get(application.state, _STUCK)
        which = f"ask{asks.get(application.id, 0)}" if asked else application.state.value
        found.append(
            Notice(
                NEEDS_YOU,
                f"{WAIT}{application.id}:{which}",
                says,
                _sentence(title, company, rest),
                f"/jobs/{application.posting_id}",
            )
        )
    for run_id, state, host in db.execute(
        sa.select(SiteProfileRun.id, SiteProfileRun.state, SiteProfileRun.host).where(
            SiteProfileRun.user_id == user_id,
            SiteProfileRun.state.in_((SiteRunState.needs_person, SiteRunState.ready)),
        )
    ).all():
        found.append(
            Notice(
                NEEDS_YOU,
                f"{WAIT}{run_id}:{state.value}",
                "Your profile on a website needs you",
                f"{host}: it cannot go on without you.",
                f"/site-profiles/{run_id}",
            )
        )
    return found


def together(notices: list[Notice]) -> list[Notice]:
    """Many waits found at once are one notification."""
    if len(notices) <= TOGETHER:
        return notices
    return [
        Notice(
            NEEDS_YOU,
            f"{WAIT}together",
            f"{len(notices)} applications need you",
            "Open them to see what each one waits for.",
            "/applications",
        )
    ]


def _applications(db: Session, user_id: uuid.UUID, since: datetime) -> list[Notice]:
    rows = db.execute(
        sa.select(Application.id, Application.state, Job.id, Job.title, Job.company)
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == user_id))
        .where(
            Application.user_id == user_id,
            Application.updated_at > since,
            Application.state.in_(tuple(_ENDS)),
            Application.mode != Mode.manual,
        )
        .order_by(Application.updated_at)
    ).all()
    return [
        Notice(
            APPLICATIONS,
            f"application:{application_id}:{state.value}",
            _ENDS[state][0],
            _sentence(title, company, _ENDS[state][1]),
            f"/jobs/{posting_id}",
        )
        for application_id, state, posting_id, title, company in rows
    ]


def _searches(db: Session, user_id: uuid.UUID, since: datetime) -> list[Notice]:
    found = []
    for run_id, status, trigger, stats in db.execute(
        sa.select(Sweep.id, Sweep.status, Sweep.trigger, Sweep.stats)
        .where(Sweep.user_id == user_id, Sweep.finished_at > since)
        .order_by(Sweep.finished_at)
    ).all():
        new = (stats or {}).get("new")
        new = new if isinstance(new, int) and not isinstance(new, bool) else 0
        scheduled = trigger is SweepTrigger.schedule
        if status is SweepStatus.failed:
            says = "A scheduled search failed" if scheduled else "Your job search failed"
            body, path = "Open it to see why.", f"/activity/runs/{run_id}"
        elif new:
            says = "1 new posting" if new == 1 else f"{new} new postings"
            body = "Your scheduled search ended." if scheduled else "Your job search ended."
            path = f"/jobs?sweep={run_id}"
        elif scheduled:
            continue
        else:
            says, path = "No new posting", f"/activity/runs/{run_id}"
            body = "Your job search ended."
        found.append(Notice(SEARCHES, f"search:{run_id}", says, body, path))
    return found


def _runs(db: Session, user_id: uuid.UUID, since: datetime, now: datetime) -> list[Notice]:
    recent = db.scalar(
        sa.select(AgentRun.id)
        .where(AgentRun.user_id == user_id, AgentRun.finished_at > max(since, now - RECENT))
        .limit(1)
    )
    if recent is None:
        return []
    found = []
    for run in activity_router.ended_between(db, user_id, frozenset(_READY), since, now - SETTLED):
        outcome = _ENDED_WELL.get(run.status)
        if outcome is None or run.trigger.words in _NOT_ASKED:
            continue
        found.append(
            Notice(
                DOCUMENTS,
                f"run:{run.id}:{run.finished_at:%Y%m%d%H%M%S}",
                f"{_READY[run.workflow]}: {outcome}",
                f"{run.subject.words}." if run.subject else "Open it to see what was made.",
                f"/activity/runs/{run.id}",
            )
        )
    return found


def ended(db: Session, user_id: uuid.UUID, since: datetime, now: datetime) -> list[Notice]:
    return [
        *_applications(db, user_id, since),
        *_searches(db, user_id, since),
        *_runs(db, user_id, since, now),
    ]


def today_key(db: Session, user_id: uuid.UUID, now: datetime) -> str | None:
    """The key of today's follow ups by the person's own day, None before MORNING."""
    here = followup_service.local(db, user_id, now)
    return f"follow_ups:{here.date()}" if here.hour >= MORNING else None


def due(db: Session, user_id: uuid.UUID, key: str, now: datetime) -> Notice | None:
    """The follow ups that became due today, as one notice."""
    if not followup_service.enabled(db, user_id):
        return None
    today = followup_service.today_of(db, user_id, now)
    entries = [
        entry
        for entry in followup_service.entries(db, user_id, now)
        if entry.cadence.urgency == "due" and entry.cadence.next_on == today
    ]
    if not entries:
        return None
    if len(entries) > 1:
        return Notice(
            FOLLOW_UPS,
            key,
            f"{len(entries)} follow ups are due",
            "The app writes each one with you. Nothing is sent without you.",
            "/applications",
        )
    posting = entries[0].posting
    says = "Say thank you" if entries[0].cadence.kind == "thank_you" else "A follow up is due"
    rest = "the app writes it with you. Nothing is sent without you."
    return Notice(
        FOLLOW_UPS,
        key,
        says,
        _sentence(posting.title, posting.company, rest),
        f"/jobs/{posting.id}",
    )
