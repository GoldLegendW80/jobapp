"""The gate's click that led to a new step of the form: the rule, its ends and why are in
tasks/apply/todo.md, A41."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import states
from app.apply.models import (
    FULL_AUTO_KINDS,
    Application,
    ApplicationEvent,
    Authorisation,
    State,
)

if TYPE_CHECKING:
    from datetime import datetime

    from app.apply.applier import ApplySession, Ran

GATE_STEP = "gate_step"  # the gate's click led to a new step: the agent goes on (codes only)
NO_STEP = "gate_no_step"  # the page after the gate's click is no proven new step, and why
HAND_BACKS_MAX = 5  # per application; a Workday like flow has about five steps before its send
# The roles of a field a person writes (A39's `wizard` fields of FACTS_JS): no box, no button.
FIELD_ROLES = frozenset(
    {"textbox", "searchbox", "combobox", "spinbutton", "listbox", "radio", "slider"}
)
# browserd's ENTRY_LINE (browser/browserd/pages.py): the boxes its `credentials` map answers for.
ENTRY_ROLES = frozenset({"textbox", "searchbox", "spinbutton", "combobox"})
UNSENT_ENDS = frozenset({State.failed, State.blocked, State.posting_closed})
_REF = re.compile(r"\[ref=[a-z0-9]+\]")
_REFS = re.compile(r"\[ref=([^\]]*)\]")
_QUOTED = re.compile(r"^(?P<indent>\s*)- '(?P<body>(?:[^']|'')*)'")


def _lines(page: str) -> Iterator[tuple[str, str, str]]:
    """The role, name and whole line of each element line of the snapshot."""
    from app.apply.applier import _LINE, _unquote

    for line in page.splitlines():
        if quoted := _QUOTED.match(line):
            # A name holding ": " is written as a YAML string: `- 'textbox "A: b" [ref=e5]'`.
            line = quoted["indent"] + "- " + quoted["body"].replace("''", "'")
        if (hit := _LINE.match(line)) is not None:
            yield hit["role"], _unquote(hit["name"] or ""), line


def fields(page: str, *, every: bool = False) -> set[tuple[str, str]]:
    """The (role, name) of each field a person writes that the snapshot shows enabled with a
    ref; `every`: the disabled ones and those with no ref too."""
    return {
        (role, name)
        for role, name, line in _lines(page)
        if role in FIELD_ROLES
        and (every or ("[disabled" not in line and _REF.search(line) is not None))
    }


def entries(page: str) -> set[str]:
    """The ref of each text entry the snapshot shows, disabled ones included."""
    return {
        ref for role, _, line in _lines(page) if role in ENTRY_ROLES for ref in _REFS.findall(line)
    }


def new_step(ready: dict[str, Any], after: dict[str, Any]) -> str:
    """ "" when the page after the gate's click proves a new step of the form (tasks/apply/todo.md,
    A41), else the code of the first rule it fails. `ready` is the session's `apply_ready` (the
    snapshot, its address and whether it was cut); `after` browserd's answer to
    `browser_snapshot` after the click."""
    from app.apply.applier import SNAPSHOT_MAX, host_of
    from app.apply.ats import base

    before, page = ready.get("page"), after.get("snapshot")
    if not after.get("ok") or not isinstance(page, str) or not isinstance(before, str):
        return "unread"
    if ready.get("cut") is not False or after.get("cut") is not False:
        return "cut"
    if len(before) >= SNAPSHOT_MAX or len(page) >= SNAPSHOT_MAX:
        return "cut"
    read = after.get("credentials")
    if not isinstance(read, dict) or any(v is not False for v in read.values()):
        return "credentials"
    # browserd leaves out a box it could not read: unread is never "no credential box".
    if any(read.get(ref) is not False for ref in entries(page)):
        return "credentials"
    if base.credentials(base.parse_shot(after)):
        return "credentials"
    host = host_of(str(after.get("url") or ""))
    if not host or host != host_of(str(ready.get("url") or "")):
        return "other_site"
    shown = fields(page)
    if not shown:
        return "no_fields"
    if fields(page, every=True) & fields(before, every=True):
        return "same_fields"
    return ""


def count(db: Session, application: Application) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count(ApplicationEvent.id)).where(
                ApplicationEvent.application_id == application.id,
                ApplicationEvent.user_id == application.user_id,
                ApplicationEvent.kind == GATE_STEP,
            )
        )
        or 0
    )


def handed(db: Session, application: Application) -> bool:
    """A click of the gate was handed back in this run (since the person's last Try again): it
    may have sent the form, so the application never ends as if nothing was sent."""
    from app.apply.applier import _last

    found = _last(db, application, GATE_STEP)
    if found is None:
        return False
    retried = _last(db, application, "retry")
    return retried is None or retried < found


def give(
    db: Session,
    application_id: Any,
    session: ApplySession,
    ran: Ran,
    why: str,
    now: datetime,
) -> str:
    """After the agent read the page the gate's click led to, under the application's lock:
    `filling` with GATE_STEP when `why` is "" (a proven new step) and the bound allows, the
    session's cost kept; else the event NO_STEP with why, and the caller ends the run as before
    (`applier.finish`). Answers the state written, or what was found."""
    from app.apply import applier, confirm, run

    found = run._locked(db, application_id)
    if found is None:
        return "gone"
    application = found[0]
    agent = confirm.review_agent(db, application) or confirm.full_auto_agent(db, application)
    if application.state is not State.submitting or not agent:
        return application.state.value
    done = count(db, application)
    if not why and done >= HAND_BACKS_MAX:
        why = "bound"
    if why:
        if why != "confirmation":
            run._event(db, application, NO_STEP, now, why=why, hand_backs=done)
        return "kept"
    states.move(application, State.filling, now, gate_step=True)
    application.needs = None
    applier._cost(application, session, ran, now)
    run._event(db, application, GATE_STEP, now, n=done + 1)
    return State.filling.value


def decides_again(db: Session, application: Application) -> bool:
    """Full auto (A32): the Like gives one decision, and one more for each click of the gate
    handed back since (each `full_auto_like` row was followed by a hand back)."""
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
    return 0 < decided <= count(db, application)


def kept_unknown(
    db: Session, application: Application, to: State, code: str, now: datetime
) -> State | None:
    """An end that would say nothing was sent (UNSENT_ENDS) after a click of the gate handed
    back: `submit_unknown` with the same code instead, never sent again by the app; None when
    the end stands. The caller holds the lock and commits."""
    from app.apply import applier, submit

    if to not in UNSENT_ENDS or not handed(db, application):
        return None
    applier._unwait(application, now)
    if application.state is not State.submitting:
        states.move(application, State.submitting, now, gate_step=True)
    db.flush()
    submit.record(db, application.id, State.submit_unknown, now, code=code)
    return State(application.state)
