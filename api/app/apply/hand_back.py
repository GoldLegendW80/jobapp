"""The gate's click that led to a new step of the form (apply A41, issue #973; SPEC-apply,
"Review first with the apply agent").

Since A39 the apply agent on Review first's lease (`apply_review`: Review first's agent, and Full
auto's on a form no adapter knows) clicks a wizard's Next only on a page whose structure shows a
later step; any other Next is named to the gate (`apply_ready`), which clicks it after the
person's Confirm (Review first) or Full auto's decision. When that control was a middle step, the
page after the click shows the form's next step, not a confirmation. Before A41 the application
then ended `submit_unknown` `no_confirmation`, read as may have been sent, though nothing was.

The rule (`new_step`, pure, from what browserd's snapshot shows after the click and the snapshot
the agent named the control on): the page after the click is a new step only when every one of
these holds, and anything else keeps the end of before (`submit_unknown` with what the assistant
saw):
- the agent read the page after the click and reported no confirmation (`apply_done` failed: the
  site's confirmation is `submitted`, as before);
- both snapshots were read whole (browserd's `cut` False on each, within SNAPSHOT_MAX) and the page
  after holds no credential box (a sign in or an account page, browserd's `credentials`);
- the page after is on the host the control was named on (the exact host, never a redirect to
  another site);
- the page after holds at least one field a person writes (FIELD_ROLES, the roles of A39's
  `wizard` fields: no checkbox, no switch, no file button; a disabled one is not counted), and
  none of its fields (role and name) was on the page the control was named on: a form shown
  again, empty after a send or with an error, is no new step.

Then (`give`, under the application's lock) the application goes back from `submitting` to
`filling` (`states.move(..., gate_step=True)`) with the event GATE_STEP, and the same agent run's
session goes on filling on the new page (`applier._confirmed`): a new `apply_ready`, a new list,
and a new decision before any further click: the person's second Confirm in Review first, a new
check by model and decision in Full auto (`full_auto.before_gate`, `decides_again`: one decision
per click the gate handed back). At most HAND_BACKS_MAX per application, so a wizard cannot cycle.

Nothing sent is never claimed after it: the gate's click may have sent the form whatever the page
shows, so from the hand back every end but `ready` and the site's confirmation read after the
next click is `submit_unknown` (`applier.stepped` counts GATE_STEP as a traced step act; the ends
a decision or a stop writes go through `kept_unknown`), never sent again by the app. Events hold
codes and counts only.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import states
from app.apply.models import Application, ApplicationEvent, Authorisation, AuthorisationKind, State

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
UNSENT_ENDS = frozenset({State.failed, State.blocked, State.posting_closed})
_REF = re.compile(r"\[ref=[a-z0-9]+\]")
_QUOTED = re.compile(r"^(?P<indent>\s*)- '(?P<body>(?:[^']|'')*)'")


def fields(page: str) -> set[tuple[str, str]]:
    """The (role, name) of each field a person writes that the snapshot shows enabled."""
    from app.apply.applier import _LINE, _unquote

    found: set[tuple[str, str]] = set()
    for line in page.splitlines():
        if quoted := _QUOTED.match(line):
            # A name holding ": " is written as a YAML string: `- 'textbox "A: b" [ref=e5]'`.
            line = quoted["indent"] + "- " + quoted["body"].replace("''", "'")
        hit = _LINE.match(line)
        if hit is None or hit["role"] not in FIELD_ROLES or "[disabled" in line:
            continue
        if not _REF.search(line):
            continue  # not an element the page lets anyone act on
        found.add((hit["role"], _unquote(hit["name"] or "")))
    return found


def new_step(ready: dict[str, Any], after: dict[str, Any]) -> str:
    """ "" when the page after the gate's click proves a new step of the form (module docstring),
    else the code of the first rule it fails. `ready` is the session's `apply_ready` (the
    snapshot, its address and whether it was cut); `after` browserd's answer to
    `browser_snapshot` after the click."""
    from app.apply.applier import SNAPSHOT_MAX, host_of

    before, page = ready.get("page"), after.get("snapshot")
    if not after.get("ok") or not isinstance(page, str) or not isinstance(before, str):
        return "unread"
    if ready.get("cut") is not False or after.get("cut") is not False:
        return "cut"
    if len(before) >= SNAPSHOT_MAX or len(page) >= SNAPSHOT_MAX:
        return "cut"
    boxes = after.get("credentials")
    if not isinstance(boxes, dict) or any(v is not False for v in boxes.values()):
        return "credentials"
    host = host_of(str(after.get("url") or ""))
    if not host or host != host_of(str(ready.get("url") or "")):
        return "other_site"
    shown = fields(page)
    if not shown:
        return "no_fields"
    if shown & fields(before):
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
                Authorisation.kind == AuthorisationKind.full_auto_like,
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
