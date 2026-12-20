"""Apply by itself from a combined score (apply A48, issue #1021; SPEC-apply.md, "Modes").

Owner, 2026-12-14: after a search, a posting whose combined score is at or above the person's
threshold gets its documents, then is applied to. While the setting is on, that score is the
person's approval, as a Like is in Full auto (CLAUDE.md rule 4). Off for every account until the
person turns it on (`caps.save_settings`, `score_apply_since`).

1. `wake`, the one call of a search that saved postings (jobs, `sweep.finish_done`), of a
   stored rating (`jobs.match`) and of a save of Settings that turns the setting on or changes
   its threshold (`settings_router.change_settings`): it marks the person due (`score_due_at`),
   only while the setting is on. Nothing else runs in their transaction.
2. `tick`, from the apply tick: for each person due, the open postings (found or shortlisted, no
   badge outside the criteria, no application ever; A49: a start again also finds the posting
   `cv_ready` or `staged`, where its own earlier item left it) whose combined score as the lists
   show it (`full_auto.shown_score`, the blend: a posting without a reading never qualifies on
   its keyword fit) is at or above the threshold; at most `TICK_MAX` postings a tick, all
   persons together, the highest score first. The person stays due until each was looked at; a
   busy posting is skipped for this tick, and one whose start raised is logged and skipped
   (looked at again at the next wake), so the rest of the apply tick always runs. A49: each
   posting's liveness check comes first (`check`, the worker's): a posting it closed is refused
   `posting_closed` before anything is spent and the next pick takes its start. The checks of a
   tick stop when its `budget_s` is spent (the worker's BUDGET_S, inside the apply tick's 60 s):
   the person stays due and the next tick goes on.
3. `start_one`, under the locks of a Like (`likes.on_like`): the posting looked at again, the
   setting on, the person's pause off, then the refusals of a Like (never apply on the company,
   the title or the posting's text, the same role under way), the person's cool down on the
   role at the company (A49, `company_cap_role`, before anything is spent: the posting starts
   once it ends) and the right to work (jobs J47), then the documents it lacks asked as a
   click asks them, whatever "Write documents from" says, and `service.start` in Full auto.
   The `apply_score_starts` row is written in the same transaction: `started` with the
   application and its `score_started` event (the event, never rewritten, is what makes the
   item `full_auto_score`: `full_auto.by_score`), or the code of the refusal; a `started` row
   is never overwritten. A posting is never started twice by this
   path, and one a guard let pass by is looked at again only when its combined score changed
   (or, for the cool down's refusal, once the cool down ends).
   Every check of Full auto then runs at the decision (`full_auto`): the threshold again
   (`score_below`), the setting still on (`score_apply_off`), and an e-mail application goes to
   the person (`score_email`, hard rule 3). A49: such an item never waits on the person
   (`by_itself.py`), and one that ended `failed` for a passing cause, or for a refusal that clears
   with time, is started again at a later wake (`by_itself.again_at`, `eligible`, `_refusal`).

Logs carry ids and codes only.
"""

import logging
import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.apply import by_itself, caps, full_auto, guardrails, likes, service
from app.apply.caps_models import ApplySettings, ScoreStart
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.documents import store
from app.jobs import service as jobs_service
from app.jobs.models import Job, JobStatus

logger = logging.getLogger(__name__)

TICK_MAX = 5
# A49: the liveness checks of one tick, a closed posting's included (it takes no start).
CHECKS_MAX = 4 * TICK_MAX
# The seconds of liveness checks the worker gives one tick: the apply tick ends at 60 s.
BUDGET_S = 30.0
CLOSED = "posting_closed"
OPEN = (JobStatus.found, JobStatus.shortlisted)
# A49: a start again finds the posting moved on by its own earlier item (documents, a filling).
AGAIN = (*OPEN, JobStatus.cv_ready, JobStatus.staged)
STARTED = "started"
EVENT = full_auto.SCORE_EVENT
UNRECORDED = "rules_unreadable"  # a passing failure: looked at again at the next wake
# A49: the posting's liveness check before anything is spent (`jobs.liveness_check.ensure`, run
# by the worker): it stores its finding and moves a closed posting to closed itself. Its third
# argument is the seconds the tick has left, its wait's bound.
Check = Callable[[uuid.UUID, uuid.UUID, float], None]


def reason(data: Any) -> str:
    """The application's reason line, from its `score_started` event's data."""
    score = data.get("score") if isinstance(data, dict) else None
    threshold = data.get("threshold") if isinstance(data, dict) else None
    return f"Applied by itself: combined score {score}, your threshold {threshold}."


def reason_of(db: Session, application: Application) -> str | None:
    """`reason` of an application this path started, None for any other."""
    data = db.scalar(
        sa.select(ApplicationEvent.data)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
            ApplicationEvent.kind == EVENT,
        )
        .limit(1)
    )
    return None if data is None else reason(data)


def wake(db: Session, user_id: uuid.UUID, now: datetime) -> None:
    """Step 1 of the module docstring, in the caller's transaction."""
    db.execute(
        sa.update(ApplySettings)
        .where(ApplySettings.user_id == user_id, ApplySettings.score_apply_since.is_not(None))
        .values(score_due_at=now)
        .execution_options(synchronize_session=False)
    )


@dataclass(frozen=True)
class Pick:
    posting_id: uuid.UUID
    score: int


def eligible(db: Session, user_id: uuid.UUID, threshold: int, now: datetime) -> list[Pick]:
    """The person's open postings at or above `threshold` this path has not settled yet, the
    highest combined score first."""
    return _eligible(db, user_id, threshold, now)[0]


def _eligible(
    db: Session, user_id: uuid.UUID, threshold: int, now: datetime
) -> tuple[list[Pick], bool]:
    """`eligible`, and whether a posting at or above `threshold` waits for its time to start
    again (`by_itself.again_at`): the person then stays due."""
    rows = db.execute(
        sa.select(Job.id, Job.status, Job.fit, Job.match, Job.company, Job.title, Job.url)
        .where(
            Job.user_id == user_id,
            Job.status.in_(AGAIN),
            sa.func.coalesce(sa.func.cardinality(Job.outside_criteria), 0) == 0,
            Job.fit.is_not(None),
            Job.match.is_not(None),
        )
        .order_by(Job.id)
    ).all()
    applied = _applications(db, user_id)
    seen = {
        posting_id: (score, outcome)
        for posting_id, score, outcome in db.execute(
            sa.select(ScoreStart.posting_id, ScoreStart.score, ScoreStart.outcome).where(
                ScoreStart.user_id == user_id, ScoreStart.outcome != STARTED
            )
        )
    }
    started = set(
        db.scalars(
            sa.select(ScoreStart.posting_id).where(
                ScoreStart.user_id == user_id, ScoreStart.outcome == STARTED
            )
        )
    )
    picks, waits = [], False
    for posting_id, status, fit, match, company, title, url in rows:
        if jobs_service.reading_scores(match) is None:
            continue
        score = jobs_service.shown_score(fit, match)
        earlier = applied.get(posting_id)
        if earlier is None and status not in OPEN:
            continue
        # The cool down is read for a posting that may start again, or one it refused.
        cooling = (
            by_itself.again_at(earlier) is not None
            if earlier is not None
            else seen.get(posting_id, (None, None))[1] == by_itself.COOL_DOWN
        )
        free_at = (
            cool_down_end(db, user_id, company, title, url, posting_id, now) if cooling else None
        )
        if earlier is not None:
            again = by_itself.again_at(earlier, free_at)
            if again is None:
                continue
            if again > now:
                waits = waits or (score is not None and score >= threshold)
                continue
        if posting_id in started and earlier is None:
            continue
        if score is None or score < threshold:
            continue
        if free_at is not None:
            waits = True  # the person's cool down holds: it starts once it ends
            continue
        if earlier is None and not cooling and seen.get(posting_id, (None, None))[0] == score:
            continue
        picks.append(Pick(posting_id, score))
    picks.sort(key=lambda pick: -pick.score)
    return picks, waits


def _applications(
    db: Session, user_id: uuid.UUID, posting_id: uuid.UUID | None = None
) -> dict[uuid.UUID, list[by_itself.Ended]]:
    """Each posting's applications: state, code, whether a score started it, and its last
    change (A49)."""
    scored = sa.exists().where(
        ApplicationEvent.application_id == Application.id,
        ApplicationEvent.user_id == user_id,
        ApplicationEvent.kind == EVENT,
    )
    query = sa.select(
        Application.posting_id,
        Application.state,
        Application.error_code,
        scored,
        Application.updated_at,
    ).where(Application.user_id == user_id)
    if posting_id is not None:
        query = query.where(Application.posting_id == posting_id)
    found: dict[uuid.UUID, list[by_itself.Ended]] = {}
    for posting, state, code, by_score, at in db.execute(query):
        found.setdefault(posting, []).append(by_itself.Ended(state, code, bool(by_score), at))
    return found


def cool_down_end(
    db: Session,
    user_id: uuid.UUID,
    company: str,
    title: str,
    url: str,
    posting_id: uuid.UUID,
    now: datetime,
) -> datetime | None:
    """When the person's cool down on this posting's role at its company ends
    (`caps.role_free_at`), its company read with the posting's address and with each form of
    its applications, as their decisions read it; None when none holds at `now` (A49)."""
    forms = db.execute(
        sa.select(Application.ats, Application.form_url)
        .where(Application.user_id == user_id, Application.posting_id == posting_id)
        .distinct()
    ).all()
    sites = [(guardrails.ats_of(url or ""), url or ""), *((ats, form) for ats, form in forms)]
    return caps.role_free_at(db, user_id, company or "", title or "", sites, now)


def starts_again_at(db: Session, application: Application, now: datetime) -> datetime | None:
    """When "Apply by itself" starts this application's posting again (A49), for the page's
    promise: only for the last application of an open posting, a score's item that ended
    `failed` for a refusal that clears with time (`by_itself.WAITING`) with its starts left,
    while the setting is on and the posting's combined score at or above the threshold; else
    None. A pause's end says when the pause is lifted, not this time."""
    if (
        application.state is not State.failed
        or application.mode is not Mode.full_auto
        or application.error_code not in by_itself.WAITING
    ):
        return None
    values = caps.settings_of(db, application.user_id)
    posting = db.get(Job, application.posting_id)
    if (
        values.score_apply_since is None
        or posting is None
        or posting.user_id != application.user_id
    ):
        return None
    score = full_auto.shown_score(posting)
    if posting.status not in AGAIN or posting.outside_criteria or score is None:
        return None
    if score < values.score_apply_from:
        return None
    newer = db.scalar(
        sa.select(Application.id).where(
            Application.user_id == application.user_id,
            Application.posting_id == application.posting_id,
            Application.id != application.id,
            Application.created_at >= application.created_at,
        )
    )
    rows = _applications(db, application.user_id, posting.id).get(posting.id)
    if newer is not None or not rows:
        return None
    free_at = cool_down_end(
        db, application.user_id, posting.company, posting.title, posting.url, posting.id, now
    )
    return by_itself.again_at(rows, free_at)


def _settle(
    db: Session,
    user_id: uuid.UUID,
    posting_id: uuid.UUID,
    score: int,
    threshold: int,
    outcome: str,
    now: datetime,
    application_id: uuid.UUID | None = None,
) -> None:
    values = {
        "score": score,
        "threshold": threshold,
        "outcome": outcome,
        "application_id": application_id,
        "updated_at": now,
    }
    stmt = insert(ScoreStart).values(
        user_id=user_id, posting_id=posting_id, created_at=now, **values
    )
    # A `started` row stays: an overlapping tick that finds the application records nothing.
    # A start again after a passing cause (A49) names its new application.
    retry = outcome == STARTED and application_id is not None
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "posting_id"],
            set_=values,
            where=None if retry else ScoreStart.outcome != STARTED,
        )
    )


def _refusal(db: Session, user_id: uuid.UUID, posting: Job, now: datetime) -> str | None:
    """The refusals of a Like, the person's cool down on the role at the company (A49), the
    right to work, and the open posting, under the locks."""
    if posting.status is JobStatus.skipped:
        return "passed"
    if posting.status is JobStatus.closed:
        return CLOSED
    earlier = _applications(db, user_id, posting.id).get(posting.id)
    if posting.status not in (AGAIN if earlier else OPEN) or posting.outside_criteria:
        return "not_open"
    free_at = cool_down_end(
        db, user_id, posting.company, posting.title, posting.url, posting.id, now
    )
    if earlier and not by_itself.retryable(earlier, now, free_at):
        return "applied"
    rules = service._rules(db, user_id)
    if rules is None:
        return "rules_unreadable"
    swept = guardrails.swept_never_apply(db, user_id, posting.id)
    if code := guardrails.never_apply(posting, rules, swept=swept, mode=Mode.review):
        return code
    if guardrails.never_apply(posting, rules, swept=False, mode=Mode.full_auto) is not None:
        return "never_apply_text"
    if likes._same_role_live(db, user_id, posting) is not None:
        return "same_role_live"
    if free_at is not None:
        return by_itself.COOL_DOWN
    if full_auto.lacks_permit(db, user_id, posting):
        return "work_permit"
    return None


def start_one(
    db: Session,
    user_id: uuid.UUID,
    posting_id: uuid.UUID,
    now: datetime,
    stub_base: str | None = None,
) -> str | None:
    """Step 3 of the module docstring: `started`, the code of a refusal (both recorded), or None
    when nothing was recorded (the setting off, the pause on, no reading, below the threshold,
    rules that cannot be read: a later search, rating or change of the setting looks again).
    Commits; raises JobBusyError and DocumentBusyError with nothing written (the caller rolls
    back, the person stays due)."""
    store.lock_person(db, user_id)
    posting = jobs_service.lock_job(db, user_id, posting_id)
    if posting is None:
        db.rollback()
        return None
    service._lock_person(db, user_id)
    values = caps.settings_of(db, user_id)
    score = full_auto.shown_score(posting)
    threshold = values.score_apply_from
    if not full_auto.score_on(values, now) or values.paused:
        db.rollback()
        return None
    if posting.status is not JobStatus.closed and (score is None or score < threshold):
        db.rollback()
        return None
    if score is None:
        db.rollback()
        return None
    code = _refusal(db, user_id, posting, now)
    if code == UNRECORDED:
        db.rollback()
        return None
    if code is None:
        asked = likes.ask_documents(db, user_id, posting.id, now)

        def mark(application: Application) -> None:
            _settle(db, user_id, posting.id, score, threshold, STARTED, now, application.id)
            service._event(
                db,
                application,
                EVENT,
                now,
                score=score,
                threshold=threshold,
                documents=[kind.value for kind in asked],
                full_auto=full_auto.settings_in_force(values),
            )

        try:
            started = service.start(
                db,
                user_id,
                posting.id,
                Mode.full_auto,
                False,
                now=now,
                stub_base=stub_base,
                before_commit=mark,
            )
        except service.RefusedError as exc:
            db.rollback()
            code = exc.refusal.code
        else:
            logger.info(
                "apply.score_started",
                extra={
                    "application_id": str(started.application.id),
                    "posting_id": str(posting_id),
                },
            )
            return STARTED
        # The locks were let go with the rollback: the row is written on its own.
    _settle(db, user_id, posting_id, score, threshold, code, now)
    db.commit()
    logger.info("apply.score_passed_by", extra={"posting_id": str(posting_id), "code": code})
    return code


def _due(db: Session) -> list[tuple[uuid.UUID, datetime]]:
    rows = db.execute(
        sa.select(ApplySettings.user_id, ApplySettings.score_due_at)
        .where(ApplySettings.score_due_at.is_not(None))
        .order_by(ApplySettings.score_due_at, ApplySettings.user_id)
    ).all()
    return [(user_id, due_at) for user_id, due_at in rows]


def _clear(db: Session, user_id: uuid.UUID, due_at: datetime) -> None:
    """Not due any more, unless a search or a rating woke the person again meanwhile."""
    db.execute(
        sa.update(ApplySettings)
        .where(ApplySettings.user_id == user_id, ApplySettings.score_due_at == due_at)
        .values(score_due_at=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def _checked(check: Check, user_id: uuid.UUID, posting_id: uuid.UUID, left_s: float) -> None:
    """The liveness check; whatever it cannot tell, or any error of it, lets the start go on."""
    try:
        check(user_id, posting_id, left_s)
    except Exception as exc:
        logger.warning(
            "apply.score_posting_not_checked",
            extra={"posting_id": str(posting_id), "error": type(exc).__name__},
        )


def tick(
    sessions: sessionmaker[Session],
    now: datetime,
    most: int = TICK_MAX,
    stub_base: str | None = None,
    check: Check | None = None,
    budget_s: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Step 2 of the module docstring; the number of postings started. `check` (A49): the
    posting's liveness check, before its start; a posting it found closed ends `posting_closed`
    with nothing spent and takes no start of the tick, CHECKS_MAX checks a tick at most.
    `budget_s` on `clock`: no check begins, and no start follows a check, once it is spent; the
    person stays due."""
    began = clock()

    def left_s() -> float:
        return math.inf if budget_s is None else budget_s - (clock() - began)

    with sessions() as db:
        due = _due(db)
    left, count, checks = most, 0, CHECKS_MAX
    for user_id, due_at in due:
        if left <= 0 or left_s() <= 0:
            break
        with sessions() as db:
            values = caps.settings_of(db, user_id)
            if values.score_apply_since is None:
                _clear(db, user_id, due_at)
                continue
            if values.paused:
                continue  # due still: the next tick after the pause looks
            picks, waits = _eligible(db, user_id, values.score_apply_from, now)
        done = not waits
        for pick in picks:
            if left <= 0 or left_s() <= 0 or (check is not None and checks <= 0):
                done = False
                break
            left -= 1
            if check is not None:
                checks -= 1
                _checked(check, user_id, pick.posting_id, left_s())
                if left_s() <= 0:
                    done = False  # a check the budget cut: the next tick checks it again
                    break
            with sessions() as db:
                try:
                    outcome = start_one(db, user_id, pick.posting_id, now, stub_base)
                except (jobs_service.JobBusyError, store.DocumentBusyError):
                    db.rollback()
                    done = False  # due still: the next tick looks at it again
                    continue
                except Exception as exc:  # one posting never stops the apply tick
                    db.rollback()
                    logger.warning(
                        "apply.score_start_failed",
                        extra={
                            "user_id": str(user_id),
                            "posting_id": str(pick.posting_id),
                            "error": type(exc).__name__,
                        },
                    )
                    continue
            count += outcome == STARTED
            left += outcome == CLOSED  # the next pick starts in its place
            # The cool down's refusal starts the posting once it ends: the person stays due.
            done = done and outcome != by_itself.COOL_DOWN
        if done:
            with sessions() as db:
                _clear(db, user_id, due_at)
    return count
