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
- `retryable`: an item that ended `failed` for a passing cause (`PASSING`) is started again by
  `score_start` at a later wake, RETRIES_MAX times at most; a refusal by a rule stays settled.

Events and logs carry ids, codes and counts, never a value.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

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
    State,
)

CORRECT = "by_itself_correct"  # the check by model's flags went back to the apply agent
TO_AGENT_EVENT = "by_itself_to_agent"  # the adapters' fill handed the form to the apply agent
CORRECTIONS_MAX = 2
RETRIES_MAX = 3
FLAGGED = "model_check_flagged"
TO_AGENT = frozenset({"submit_not_designated", "unsupported_source", "review_only_site"})
# Causes that pass: the browser or its session lost, the provider or the run slots busy, a rate
# limit, the worker stopped. A refusal by a rule (a closed posting, never apply, one per company,
# the right to work, the safety ceiling, the caps) is not among them.
PASSING = failures.RETRYABLE | frozenset(
    {"session_lost", failures.ANTHROPIC_BUSY, "busy", "lease_ended", "check_busy"}
)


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
    last = db.scalar(
        sa.select(ApplicationEvent.kind)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.user_id == application.user_id,
        )
        .order_by(ApplicationEvent.id.desc())
        .limit(1)
    )
    if last != CORRECT:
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


def retryable(rows: list[tuple[State, str | None, bool]]) -> bool:
    """A posting `score_start` started, read from all of its applications (state, code, started
    by a score): each a score's that ended `failed` for a passing cause, RETRIES_MAX retries at
    most."""
    passing = all(
        scored and state is State.failed and code in PASSING for state, code, scored in rows
    )
    return 0 < len(rows) <= RETRIES_MAX and passing
