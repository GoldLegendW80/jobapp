"""What the run of a `submit_unknown` application recorded about its send, and the one click
that fits it (apply A30, issue #911; SPEC-apply, "The flow of one application", One click
Apply).

`submit_unknown` stays the app's doubt (A19, A27): the app cannot tell a click on the posting's
own Apply from the one that sends. The case below only chooses what the person is told and which
of their actions comes first; it never moves a state, and the person's click is what clears the
doubt. It is read from the run's own records, never from a sentence:

- SAID_NOT_SENT: One click Apply ended `no_confirmation` by a run whose `apply_done` said
  `sent: no` (its `agent_done` event, written after that run's arm);
- WAITED_AT_WALL: One click Apply ended `person_late`, the run's one ask after its arm being for
  a sign in or an account, nothing answered (`agent_asked` with that kind, then `person_late`).
  It is read only for a run whose one act on a send control was its arm, that put nothing in
  any form, and during which the person did not use the browser: the ask's `filled`
  (`applier.put_in_forms`) is the integer 0;
- MAY_HAVE_SENT: everything else, and every record that cannot tell: the agent's yes or unsure,
  no report (a worker stopped under the run, an older row), an ask whose `filled` is anything
  but the integer 0 (above 0, or missing as asked before A30), a crash, a Cancel, a stop,
  Review first's or the gate's click, an e-mail application.

Neither of the first two proves that nothing was sent: they are the assistant's report that it
sent nothing, or its wait at a sign in or account page before it filled anything.

`not_sent_retry` is the first two cases' main action, "It was not sent, try again": the person's
Try again (`gate.retry`, the same application to `queued` with its `retry` event, whose next run
reads `earlier_send` and looks on the site first), bound to the run the page showed (its arm's
event id, `Doubt.arm`), once the duplicates a new Apply would meet are read
(`guardrails.duplicates`, as the gate reads them). The not sent route cannot come first: it ends
the application `cancelled`, which Try again refuses, and the Apply after it is a new application
whose run reads no earlier send.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any, NamedTuple

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import gate, guardrails
from app.apply.models import Application, ApplicationEvent, Mode, State

SAID_NOT_SENT = "said_not_sent"
WAITED_AT_WALL = "waited_at_wall"
MAY_HAVE_SENT = "may_have_sent"
NOTHING_SENT = frozenset({SAID_NOT_SENT, WAITED_AT_WALL})
WALLS = frozenset({"signin", "account"})  # applier.ASK_KINDS asked before a form
# The events the case reads: the arm, the agent's report, its asks and how they ended, Try again.
READ = ("agent_submit", "agent_done", "agent_asked", "agent_goes_on", "person_late", "retry")
NOT_NOTHING_SENT = "not_nothing_sent"
CHANGED = "case_changed"  # another run than the one the page showed
_CHANGED = (
    "The assistant's report on this application changed. Check what it says now, then choose."
)
SENTENCES = {NOT_NOTHING_SENT: _CHANGED, CHANGED: _CHANGED}


class Doubt(NamedTuple):
    case: str | None
    arm: int | None  # the id of the `agent_submit` event that begins the run the case reads


def decide(application: Application, events: Sequence[tuple[str, dict[str, Any]]]) -> str | None:
    """The case of `application` from its READ events, oldest first; None unless it is
    `submit_unknown`. Whatever is not one of the two recorded shapes is MAY_HAVE_SENT."""
    if application.state is not State.submit_unknown:
        return None
    if application.mode is not Mode.direct or application.ats == "email" or application.dry_run:
        return MAY_HAVE_SENT
    arms = [i for i, (kind, _) in enumerate(events) if kind == "agent_submit"]
    if not arms:
        return MAY_HAVE_SENT
    run = list(events[arms[-1] + 1 :])  # the run that ended: from its arm on
    kinds = [kind for kind, _ in run]
    if "retry" in kinds:
        return MAY_HAVE_SENT
    if application.error_code == "no_confirmation":
        done = [data for kind, data in run if kind == "agent_done"]
        said = done[-1] if done else {}
        if said.get("sent") == "no" and said.get("outcome") in ("failed", "posting_closed"):
            return SAID_NOT_SENT
    elif application.error_code == "person_late":
        waits = [(kind, data) for kind, data in run if kind in ("agent_asked", "agent_goes_on")]
        if (
            len(waits) == 1
            and waits[0][0] == "agent_asked"
            and waits[0][1].get("kind") in WALLS
            and _nothing_filled(waits[0][1])
            and "person_late" in kinds[kinds.index("agent_asked") :]
        ):
            return WAITED_AT_WALL
    return MAY_HAVE_SENT


def _nothing_filled(asked: dict[str, Any]) -> bool:
    """The ask's `filled` (applier.put_in_forms) is the integer 0; missing, null or else: no."""
    filled = asked.get("filled")
    return type(filled) is int and filled == 0


def doubts(db: Session, applications: Iterable[Application]) -> dict[uuid.UUID, Doubt]:
    """The case of each application and the arm it reads, one read of the events for all those
    `submit_unknown`."""
    found = list(applications)
    unknown = [a for a in found if a.state is State.submit_unknown]
    read: dict[uuid.UUID, list[tuple[str, dict[str, Any]]]] = {a.id: [] for a in unknown}
    arms: dict[uuid.UUID, int] = {}
    if unknown:
        rows = db.execute(
            sa.select(
                ApplicationEvent.id,
                ApplicationEvent.application_id,
                ApplicationEvent.kind,
                ApplicationEvent.data,
            )
            .where(
                ApplicationEvent.user_id == unknown[0].user_id,
                ApplicationEvent.application_id.in_(list(read)),
                ApplicationEvent.kind.in_(READ),
            )
            .order_by(ApplicationEvent.id)
        ).all()
        for event_id, application_id, kind, data in rows:
            read[application_id].append((kind, data if isinstance(data, dict) else {}))
            if kind == "agent_submit":
                arms[application_id] = event_id
    return {a.id: Doubt(decide(a, read.get(a.id, [])), arms.get(a.id)) for a in found}


def doubt_of(db: Session, application: Application) -> Doubt:
    return doubts(db, [application])[application.id]


def not_sent_retry(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, arm: int, now: datetime
) -> Application:
    """ "It was not sent, try again": refused when the run is not `arm`, the one the page showed
    (CHANGED), when the case is not the assistant's report that it sent nothing or its wait
    before any fill (NOT_NOTHING_SENT), and while a duplicate a new Apply would meet stands;
    then `gate.retry` itself, under the gate's locks, so the state and the events are Try
    again's."""
    application, posting = gate.lock(db, user_id, application_id)
    if application.state is not State.submit_unknown or application.ats == "email":
        raise gate.RefusedError("not_unknown")
    doubt = doubt_of(db, application)
    if doubt.arm != arm:
        raise gate.RefusedError(CHANGED)
    if doubt.case not in NOTHING_SENT:
        raise gate.RefusedError(NOT_NOTHING_SENT)
    duplicate = guardrails.duplicates(
        db, user_id, posting, application.canonical_key, now, exclude=application.id
    )
    if duplicate is not None:
        raise gate.RefusedError(duplicate.code)
    return gate.retry(db, user_id, application_id, now)
