"""An application "Apply by itself from a combined score" started never waits on the person
(apply A49, issue #1027; SPEC-apply.md, "Modes"; docs/decisions.md, the A48 and A49 entries).

Owner, 2026-12-20: "concentre toi sur la postulation automatique, fais la marcher 100% du
temps". Nobody watches an item `score_start` started (`full_auto.by_score`), so:

- `hand_over`, from `full_auto.hand_over`, replaces the review queue for such an item (an
  application by e-mail aside: hard rule 3, it waits for the person's Send). A form the adapters
  could not end on (`TO_AGENT`: no send named, a site Full auto does not fill) goes once to the
  apply agent (A32's take over: `queued` with `assistant.TAKEN`). A flag of the check by model on
  what the apply agent typed (`model_check_flagged`) moves the item back to `filling` with a
  CORRECT event, at most CORRECTIONS_MAX times: its held session gives the flagged answers back
  to the agent (`corrections`, `applier._confirmed`), whose new `apply_ready` is checked and
  decided again (`decides_again`). Anything else ends the item `failed` with its code, never
  `ready` in Review first nor `needs_person`; nothing flagged is ever sent (the gate still clicks,
  hard rule 4).
- The apply agent's run of such an item has no one to ask (`applier`: `apply_ask_person` is
  refused, the first message says `apply_by_itself`), and when it filled the form without naming
  its send it is asked once more in the same session (`applier.name_again`).
- `again_at`: an item that ended `failed` for a passing cause (`PASSING`) is started again by
  `score_start` at a later wake, RETRIES_MAX times at most. One refused for a cause that clears
  with time (`WAITING`; orchestrator, 2026-12-20) is started again too, and such an end marks
  the person due (`woken`, from `run._end`): a daily cap's (`DAILY`) from a day after its end, a
  pause's at the next wake, WAITS_MAX times at most, a count of its own, so a long pause never
  eats the retries, while `score_start` starts nothing during that pause (the person's:
  `start_one`; the administrator's, or the setting off: the worker's apply tick); the person's
  cool down on a role at a company (`COOL_DOWN`) once it ends, read from the caps
  (`caps.role_free_at`), and not counted: `score_start._refusal` refuses it before anything is
  spent while it holds. The new item meets the same guard again at its decision. Any other
  refusal by a rule stays settled.

Events and logs carry ids, codes and counts, never a value.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import failures, states
from app.apply.models import (
    FULL_AUTO_KINDS,
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    Authorisation,
    Mode,
    State,
)

CORRECT = "by_itself_correct"  # the check by model's flags went back to the apply agent
TO_AGENT_EVENT = "by_itself_to_agent"  # the adapters' fill handed the form to the apply agent
CORRECTIONS_MAX = 2
RETRIES_MAX = 3
WAITS_MAX = 7
FLAGGED = "model_check_flagged"
TO_AGENT = frozenset({"submit_not_designated", "unsupported_source", "review_only_site"})
# Causes that pass: the browser or its session lost, the provider or the run slots busy, a rate
# limit, the worker stopped. A refusal by a rule (a closed posting, never apply, one per company,
# the right to work, a cap of applications) is not among them, nor WAITING's.
PASSING = failures.RETRYABLE | frozenset(
    {"session_lost", failures.ANTHROPIC_BUSY, "busy", "lease_ended", "check_busy"}
)
# Refusals at the decision or the gate that clear with time; a cap of the day waits a day.
DAILY = frozenset({"safety_ceiling", "linkedin_daily"})
PAUSES = frozenset({"paused_by_you", "paused", "submit_disabled"})
COOL_DOWN = "company_cap_role"
WAITING = DAILY | PAUSES | {COOL_DOWN}
WAIT = timedelta(days=1)


class Ended(NamedTuple):
    """One application of a posting, as `again_at` reads it."""

    state: State
    code: str | None
    by_score: bool
    at: datetime


def _count(db: Session, application: Application, kind: str) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count(ApplicationEvent.id)).where(
                ApplicationEvent.application_id == application.id,
                ApplicationEvent.user_id == application.user_id,
                ApplicationEvent.kind == kind,
            )
        )
        or 0
    )


def rounds(db: Session, application: Application) -> int:
    """The corrections rounds this item had."""
    return _count(db, application, CORRECT)


def _event(db: Session, application: Application, kind: str, now: datetime, **data: Any) -> None:
    db.add(
        ApplicationEvent(
            application_id=application.id,
            user_id=application.user_id,
            at=now,
            kind=kind,
            data=data,
        )
    )


def _to_agent(db: Session, application: Application, code: str, now: datetime) -> None:
    """A32's take over: `queued` for the apply agent's run, the adapters' rows gone (the check
    reads the agent's own list, and a field the adapters left would refuse it)."""
    from app.apply import assistant

    db.execute(
        sa.delete(ApplicationAnswer).where(
            ApplicationAnswer.application_id == application.id,
            ApplicationAnswer.user_id == application.user_id,
            ApplicationAnswer.source != AnswerSource.person,
        )
    )
    if application.state is not State.queued:
        states.move(application, State.queued, now)
    application.needs = application.error_code = None
    application.updated_at = now
    _event(db, application, TO_AGENT_EVENT, now, code=code)
    _event(db, application, assistant.TAKEN, now)


def _correct(db: Session, application: Application, now: datetime) -> None:
    states.move(application, State.filling, now)
    application.needs = application.error_code = None
    application.updated_at = now
    _event(db, application, CORRECT, now, round=rounds(db, application) + 1)


def hand_over(db: Session, application: Application, code: str | None, now: datetime) -> bool:
    """What replaces the review queue for an item a score started (module docstring), in the
    caller's transaction; False for an application by e-mail, which goes to the person."""
    from app.apply import confirm, run

    if application.ats == "email":
        return False
    agents = confirm.full_auto_agent(db, application)
    if code in TO_AGENT and not agents and application.state is not State.submitting:
        _to_agent(db, application, code, now)
        return True
    if (
        code == FLAGGED
        and agents
        and application.state is State.ready
        and rounds(db, application) < CORRECTIONS_MAX
    ):
        _correct(db, application, now)
        return True
    if application.state in (State.queued, State.filling, State.needs_person, State.ready):
        application.needs = None
        run._end(db, application, State.failed, code or "needs_person", now)
    return True


def woken(db: Session, application: Application, code: str, now: datetime) -> None:
    """An item a score started that ended `failed` for a refusal that clears with time marks
    the person due, whatever ended it (`run._end`), so its start again needs no new search:
    `again_at` says when."""
    from app.apply import full_auto, score_start

    if (
        application.mode is Mode.full_auto
        and code in WAITING
        and full_auto.by_score(db, application)
    ):
        score_start.wake(db, application.user_id, now)


def decides_again(db: Session, application: Application) -> bool:
    """One more decision for each corrections round: each authorisation of a decision that
    flagged was followed by a round."""
    from app.apply import hand_back

    decided = (
        db.scalar(
            sa.select(sa.func.count(Authorisation.id)).where(
                Authorisation.application_id == application.id,
                Authorisation.user_id == application.user_id,
                Authorisation.kind.in_(FULL_AUTO_KINDS),
            )
        )
        or 0
    )
    return 0 < decided <= hand_back.count(db, application) + rounds(db, application)


def corrections(db: Session, application_id: uuid.UUID, first: str) -> str | None:
    """The first message of a corrections round: the run's own, with each flagged answer (the
    field's label as the page showed it, what the agent typed, the check's codes); None when the
    item waits for no round."""
    from app.apply import confirm, model_check

    application = db.get(Application, application_id, populate_existing=True)
    if application is None or application.state is not State.filling:
        return None
    from app.apply.applier import _last

    asked, listed_at = _last(db, application, CORRECT), _last(db, application, "agent_ready")
    if asked is None or listed_at is None or asked < listed_at:
        return None
    listed = confirm.fields_of(db, application) or {}
    fields = listed.get("fields") if isinstance(listed.get("fields"), list) else []
    stored = model_check._stored(db, application) or {}
    flagged: dict[str, list[str]] = {}
    for claim in stored.get("claims") or []:
        if isinstance(claim, dict) and isinstance(claim.get("field"), str):
            flagged.setdefault(claim["field"], []).append(str(claim.get("code")))
    answers = []
    for n, entry in enumerate(fields):
        codes = flagged.get(f"{confirm.FIELDS_KEY}:{n}")
        if codes and isinstance(entry, dict):
            answers.append(
                {"label": entry.get("label"), "you_typed": entry.get("value"), "codes": codes}
            )
    message = json.loads(first)
    message.pop("earlier_send", None)
    message["correct_answers"] = answers
    return json.dumps(message, ensure_ascii=False)


def again_at(rows: list[Ended], cool_down_end: datetime | None = None) -> datetime | None:
    """When a posting `score_start` started may start again, read from all of its applications:
    each a score's that ended `failed` for a cause of PASSING or WAITING, within RETRIES_MAX and
    WAITS_MAX (COOL_DOWN not counted); None for never (module docstring). `cool_down_end`: the
    end of the person's cool down on this role at this company (`caps.role_free_at`), None when
    none holds."""
    if not rows or not all(
        row.by_score and row.state is State.failed and row.code in PASSING | WAITING for row in rows
    ):
        return None
    waits = sum(row.code in DAILY | PAUSES for row in rows)
    retries = sum(row.code not in WAITING for row in rows)
    if retries > RETRIES_MAX or waits > WAITS_MAX:
        return None
    last = max(rows, key=lambda row: row.at)
    if last.code == COOL_DOWN:
        return last.at if cool_down_end is None else max(last.at, cool_down_end)
    return last.at + WAIT if last.code in DAILY else last.at


def retryable(rows: list[Ended], now: datetime, cool_down_end: datetime | None = None) -> bool:
    """`again_at` has come."""
    again = again_at(rows, cool_down_end)
    return again is not None and again <= now
