"""Review first with the apply agent (apply A20; SPEC-apply, "Review first with the apply agent").

The owner's words (2026-11-06): "when I'm not in full auto mode, I want to see all the input he
filled in but don't matter of the website or whatever, then a button to confirm." So the Apply
button with the review box ticked runs the same apply agent as One click Apply (`applier.py`) on
a lease of purpose `apply_review`, whose acts on a submit element are refused without the
capability (a wizard's Next aside, browserd's `detect.review_step`); the agent's session never
holds that capability. On the last step the agent names the control that sends the form
(`apply_ready`) instead of clicking it; the run then waits here, `ready`, the lease held:

- the list the person reads is the agent's own acts as the tools recorded them (the label its
  snapshot gave the control, the value it typed, chose, ticked or uploaded, the step), never a
  site specific reader, so it works on any website; it is stored as the answer row FIELDS_KEY
  with its hash (`answers_hash`);
- the person's Confirm (`confirm`, `POST /api/applications/{id}/confirm`) carries the hash of the
  list the page showed (409 `stale` on a difference), is refused once the held session stopped
  beating (`session_lost`, the page offers Try again: a new fill and a new list), writes a
  `person_approval` authorisation bound to that hash, and moves `ready` to `approved`;
- the waiting job (`hold`) sees it, reads the emergency stop again, reads the page again and
  refuses (`form_changed`, nothing sent) when it differs from the one the list was read from
  (refs aside), commits `submitting`, and the gate (this code, never a model) clicks the named
  control with the lease's capability; the agent then reads the page only (phase `confirm`) and
  reports the confirmation as One click Apply's recording does (`submitted`, else
  `submit_unknown`, never sent again);
- Cancel (`gate.cancel`) ends the wait, nothing sent; the wait's bound (READY_WAIT_S, 15
  minutes), a lost lease or a crash end it `failed` with `session_lost`, nothing sent (or
  `submit_unknown` after a step act browserd traced, `applier.sent_before_confirm`); so does
  another application's need of the browser (`yields`, below);
- a Confirm is offered and accepted only while a held session of the current run lives
  (`live`): the run's `agent_ready` is newer than the last Try again or end, and the hold beat
  within BEAT_S;
- the wait never takes the apply queue's one slot: the fill job hands the held session over
  (`hand_over`) to a job of its own queue (`queue.APPLY_HOLD`, at most HOLDS_MAX at once, a
  person's two slots among them), which waits, clicks on the Confirm and releases the lease.
  The hold keeps its slot of the browser (its `apply_review` lease, tier 1, its active time
  counted): it gives it up at its next poll when another person's lease waits, or a submit or
  an own session of the same person does (`yields`): the person's own other fills wait behind
  it, 15 minutes at most. The lease is lost only when it is gone, or when browserd gave no
  answer for KEEP_LOST_S; while the person holds its input the hold beats without a call (B36).

Full auto on a form no adapter knows (A32, `assistant.py`) runs the same agent on the same lease,
the item `full_auto` with FULL_AUTO_EVENT. Its held session waits for Full auto's decision (the
tick's decision job, `full_auto.decide`, READY_WAIT_S at most) in place of the person's Confirm;
once `held` (no hold since the owner's answers of 2026-11-30), it runs every check of the submit
lease again under the gate's locks (`_arm_held`: the kill switches, `submit.recheck` with Full
auto's lines, the pace of the host), and the gate clicks as above. While the pace per host holds
it back it asks again every PACE_POLL_S, READY_WAIT_S at most after the decision. Until the click
it gives the browser up at its next poll (POLL_S) to another person's waiting lease, or to the
person's own session in the browser (OWN_SESSIONS), ending `failed` with `session_lost`, nothing
sent; the person's own Full auto fills and submits wait behind it, else each Like would end the
one before. A refusal hands it to Review first (`full_auto.hand_over` writes EVENT too), so the
same held session then waits for the person's Confirm, as any item of this module.

Nothing of a value goes into a log or an event: they carry ids, codes and counts.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import states
from app.apply.models import (
    AnswerSource,
    Application,
    ApplicationAnswer,
    ApplicationEvent,
    Authorisation,
    AuthorisationKind,
    Mode,
    State,
)
from app.browser.client import BrowserError
from app.browser.leases import StoreUnavailableError

if TYPE_CHECKING:
    from app.apply.applier import ApplySession

EVENT = "agent_review"  # written at the click on Apply with the box ticked (service.start)
FULL_AUTO_EVENT = "agent_full_auto"  # A32: assistant.TAKEN, a Full auto item the agent fills
PACE_POLL_S = 30.0  # a held Full auto item the pace per host holds back asks again this often
FIELDS_KEY = "agent:filled"
READY_WAIT_S = 900.0  # the held session waits this long for the person's Confirm (15 minutes)
POLL_S = 2.0
KEEP_S = 60.0  # a call on the lease this often keeps browserd's idle timer (300 s) away
BEAT_S = 180  # a held session that wrote no beat for this long is gone (Confirm refused)
KEEP_LOST_S = 150  # no answer of browserd for this long: the hold ends before its idle timer
_REF = re.compile(r"\s*\[ref=e[0-9]+\]")
HOLDS_MAX = 2  # held sessions at once: the browser's slots, one person's two fills (B36)
# The same person's waiters a hold gives the browser up for: a submit, or their own session in
# the browser. Their other fills wait behind it (else each would end the list being read).
OWN_YIELDS = frozenset({"apply_submit", "full_auto", "takeover", "signin", "apply_manual",
                        "profile_edit"})  # fmt: skip
# Full auto's item of the agent (A32) yields to the person's own session in the browser only.
OWN_SESSIONS = frozenset({"takeover", "signin", "apply_manual", "profile_edit"})


def yields(user_id: str, holder: str, purpose: str, own: frozenset[str] = OWN_YIELDS) -> bool:
    """Whether a hold of `holder` gives the browser up to this waiter (sweeps wait): another
    person's, or one of the holder's own purposes `own`."""
    if purpose == "sweep":
        return False
    return user_id != holder or purpose in own


def _marked(db: Session, application: Application, kind: str) -> bool:
    return (
        db.scalar(
            sa.select(sa.func.count(ApplicationEvent.id)).where(
                ApplicationEvent.application_id == application.id,
                ApplicationEvent.user_id == application.user_id,
                ApplicationEvent.kind == kind,
            )
        )
        or 0
    ) > 0


def review_agent(db: Session, application: Application) -> bool:
    """A Review first application of the Apply button with the box ticked (A20), or a Full
    auto one the agent filled that went to Review first (A32)."""
    if application.mode is not Mode.review or application.dry_run or application.ats == "email":
        return False
    return _marked(db, application, EVENT)


def full_auto_agent(db: Session, application: Application) -> bool:
    """A Full auto item whose form no adapter knows, filled by the apply agent (A32)."""
    if application.mode is not Mode.full_auto or application.dry_run or application.ats == "email":
        return False
    return _marked(db, application, FULL_AUTO_EVENT)


def list_hash(db: Session, application: Application) -> bytes | None:
    """The hash of the list the agent wrote, as `write_ready` stored it, or None."""
    from app.apply import hand_back

    value = fields_of(db, application)
    if value is None:
        return None
    fields = value.get("fields")
    return fields_hash(
        fields if isinstance(fields, list) else [],
        str(value.get("submit") or ""),
        application.document_versions,
        hand_back.count(db, application),
    )


def bare(page: str) -> str:
    """A snapshot without its refs: what the person saw, compared again before the click."""
    return _REF.sub("", page)


def fields_hash(
    fields: list[dict[str, Any]], submit: str, versions: dict[str, Any], hand_backs: int = 0
) -> bytes:
    body: dict[str, Any] = {"fields": fields, "submit": submit, "documents": versions}
    if hand_backs:  # each list after a hand back hashes apart; none keeps the hashes of before
        body["hand_backs"] = hand_backs
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).digest()


def fields_of(db: Session, application: Application) -> dict[str, Any] | None:
    row = db.get(ApplicationAnswer, (application.id, FIELDS_KEY))
    if row is None or row.user_id != application.user_id or not isinstance(row.value, dict):
        return None
    return row.value


def write_ready(db: Session, application: Application, session: ApplySession, now: datetime):
    """`filling` to `ready` with the list of what the agent filled (the caller commits)."""
    from app.apply import hand_back, run
    from app.apply.applier import CHOSEN_STEP

    ready = session.ready or {}
    fields = [
        {k: e[k] for k in ("step", "label", "kind", "value") if k in e}
        | ({"chosen": e["chosen"]} if e.get("chosen") else {})
        for e in session.filled
    ] + [
        # An answer the agent says it chose that no recorded act matches: shown all the same.
        {"step": CHOSEN_STEP, "label": e["label"], "kind": "choice", "value": e["value"],
         "chosen": e["why"]}
        for e in session.chosen_extra
    ]  # fmt: skip
    submit = str(ready.get("label") or "Submit")
    row = db.get(ApplicationAnswer, (application.id, FIELDS_KEY))
    if row is None:
        row = ApplicationAnswer(
            application_id=application.id,
            user_id=application.user_id,
            field_key=FIELDS_KEY,
            label="What the assistant filled",
            kind="agent_fields",
            source=AnswerSource.agent,
        )
        db.add(row)
    row.value = {"fields": fields, "submit": submit}
    application.answers_hash = fields_hash(
        fields, submit, application.document_versions, hand_back.count(db, application)
    )
    states.move(application, State.ready, now)
    application.needs = None
    run._event(db, application, "agent_ready", now, fields=len(fields))


def confirm(
    db: Session, user_id: uuid.UUID, application_id: uuid.UUID, sent: bytes, now: datetime
) -> Application:
    """The person's Confirm and send: the gate's own decision (`gate.confirm_review`)."""
    from app.apply import gate

    return gate.confirm_review(db, user_id, application_id, sent, now)


def lost(db: Session, application: Application, now: datetime) -> str:
    """The held session is gone before the click: `failed`, nothing sent; `submit_unknown` when a
    step act browserd traced in this run may have sent it (never sent again by the app)."""
    from app.apply import applier, run

    if application.state not in (State.ready, State.approved, State.held):
        return application.state.value
    if applier.stepped(db, application):
        return applier.sent_before_confirm(db, application, now)
    return run._end(db, application, State.failed, "session_lost", now).value


def live(db: Session, application: Application, now: datetime) -> bool:
    """A held session of the current run waits for this application's Confirm: `ready`, its
    run's `agent_ready` newer than the last Try again and the last end, and a beat within
    BEAT_S (the hold writes `updated_at`)."""
    from app.apply.applier import _last

    if application.state is not State.ready:
        return False
    listed = _last(db, application, "agent_ready")
    if listed is None:
        return False
    for kind in ("retry", "ended"):
        later = _last(db, application, kind)
        if later is not None and later > listed:
            return False
    return (now - application.updated_at).total_seconds() <= BEAT_S


# --- the waiting job ---------------------------------------------------------------------------


Db = Callable[[Callable[[Session], Any]], Awaitable[Any]]


def _state(db: Session, application_id: uuid.UUID) -> State | None:
    return db.scalar(sa.select(Application.state).where(Application.id == application_id))


def _seen(db: Session, application_id: uuid.UUID) -> tuple[State | None, str]:
    """The state, and for a Full auto item of the agent where it stands (A32): `deciding` while
    `ready`, `go` once decided (`held`: Full auto has no hold since 2026-11-30); "" otherwise."""
    application = db.get(Application, application_id, populate_existing=True)
    if application is None:
        return None, ""
    if not full_auto_agent(db, application):
        return application.state, ""
    if application.state is State.ready:
        return application.state, "deciding"
    if application.state is State.held:
        return application.state, "go"
    return application.state, ""


def _beat(db: Session, application_id: uuid.UUID, now: datetime) -> None:
    from app.apply import run

    found = run._locked(db, application_id)
    if found is not None and found[0].state in (State.ready, State.held):
        found[0].updated_at = now


def _end_lost(db: Session, application_id: uuid.UUID, now: datetime) -> str:
    from app.apply import run

    found = run._locked(db, application_id)
    if found is None:
        return "gone"
    lost(db, found[0], now)
    return found[0].state.value


def _give_up(db: Session, application_id: uuid.UUID, now: datetime) -> str | None:
    """The hold gives the browser up: `ready` (or Full auto's `held`) ends as `lost` ends it;
    None once confirmed."""
    from app.apply import run

    found = run._locked(db, application_id)
    if found is None:
        return "gone"
    if found[0].state is State.approved:
        return None
    return lost(db, found[0], now)


def _arm_held(db: Session, application_id: uuid.UUID, now: datetime, code: str | None) -> str:
    """A32, under the gate's locks just before the click of a decided (`held`) Full auto item:
    the kill switches, the submit lease's checks again (`submit.recheck`: the Like still valid,
    never apply, duplicates, the caps and the ceiling, the documents, Full auto still on and its
    checks), the list unchanged, then the host's slot; `submitting` with the gate's event, or the
    refusal written as the submit lease writes it (to Review first, or an end)."""
    from app.apply import caps, run, submit

    found = submit._locked(db, application_id)
    if found is None:
        return "gone"
    application, posting = found
    if application.state is not State.held or not full_auto_agent(db, application):
        return application.state.value
    stop = submit.Stop(State.ready, code) if code is not None else None
    stop = stop or submit.recheck(db, application, posting, now)
    if stop is None and (
        application.answers_hash is None
        or list_hash(db, application) != bytes(application.answers_hash)
    ):
        stop = submit.Stop(State.ready, "stale")
    if stop is not None:
        submit._stop(db, application, stop, now)
        return application.state.value
    if (until := caps.reserve(db, application, now)) is not None:
        run._wait(db, application, "host_pace", now, until=until.isoformat())
        return "paced"
    states.move(application, State.submitting, now)
    application.needs = None
    run._event(db, application, "gate_submit", now)
    return "submitting"


def _arm(db: Session, application_id: uuid.UUID, now: datetime, code: str | None) -> str:
    """Under the lock, just before the click: `submitting` with the authorisation used, or the
    end the emergency stop gives (`blocked`), or what the person did meanwhile."""
    from app.apply import run

    found = run._locked(db, application_id)
    if found is None:
        return "gone"
    application = found[0]
    if application.state is not State.approved:
        return application.state.value
    if code is not None:
        run._end(db, application, State.blocked, code, now)
        return "blocked"
    authorisation = db.scalar(
        sa.select(Authorisation)
        .where(
            Authorisation.application_id == application.id,
            Authorisation.user_id == application.user_id,
            Authorisation.kind == AuthorisationKind.person_approval,
            Authorisation.used_at.is_(None),
            Authorisation.answers_hash == application.answers_hash,
            Authorisation.expires_at > now,
        )
        .with_for_update()
    )
    if authorisation is None:
        lost(db, application, now)
        return "failed"
    authorisation.used_at = now
    states.move(application, State.submitting, now)
    run._event(db, application, "gate_submit", now)
    return "submitting"


def _changed(db: Session, application_id: uuid.UUID, now: datetime) -> str:
    from app.apply import run

    found = run._locked(db, application_id)
    if found is not None and found[0].state in (State.approved, State.held):
        run._end(db, found[0], State.failed, "form_changed", now)
    return "form_changed"


def find_again(page: str, role: str, label: str) -> str | None:
    """The ref of the one control of `page` with this role and name, None when not exactly one."""
    from app.apply.applier import control

    refs = re.findall(r"\[ref=(e[0-9]+)\]", page)
    found = [r for r in dict.fromkeys(refs) if control(page, r)[:2] == (role, label)]
    return found[0] if len(found) == 1 else None


async def hold(
    session: ApplySession,
    application_id: uuid.UUID,
    capability: str | None,
    db: Db,
    clock: Callable[[], datetime],
    stop: Callable[[], Awaitable[str | None]],
    wanted: Callable[[frozenset[str]], Awaitable[bool]] | None = None,
) -> str:
    """The held session after `apply_ready`: wait for the person's Confirm (or, in Full auto, the
    decision and the host's slot), Cancel, the bound or another application's need of the browser
    (`wanted`, given the holder's own purposes it yields to), keeping the lease alive; then the
    gate clicks. Returns the state written (or seen)."""
    tools = session.tools
    start = last_keep = session.monotonic()
    auto = ""
    arm_at = start  # Full auto, paced by the host: the next arm, on the session's clock
    while True:
        state, now_auto = await db(lambda s: _seen(s, application_id))
        if now_auto != auto:
            start = session.monotonic()  # decided, or handed to Review first: a new wait begins
        auto = now_auto
        now_m = session.monotonic()
        if state is State.approved or (auto == "go" and now_m >= arm_at):
            went = await _go(session, application_id, capability, db, clock, stop, auto)
            if went == "paced":
                arm_at = session.monotonic() + PACE_POLL_S
            elif went != "retry":
                return went
            continue
        if state not in (State.ready, State.held):
            return state.value if state else "gone"
        if now_m - start >= READY_WAIT_S:
            return await db(lambda s: _end_lost(s, application_id, clock()))
        if wanted is not None and await wanted(OWN_SESSIONS if auto else OWN_YIELDS):
            # Another application needs the browser: the hold never blocks it (the
            # orchestrator's rule, round 1 of the review of #753). A Confirm given meanwhile
            # wins: the loop reads it next.
            given_up = await db(lambda s: _give_up(s, application_id, clock()))
            if given_up is not None:
                return given_up
            continue
        if now_m - last_keep >= KEEP_S:
            kept = await _keep(tools)
            if kept == "ended" or (kept is None and now_m - last_keep >= KEEP_LOST_S):
                return await db(lambda s: _end_lost(s, application_id, clock()))
            if kept is not None:
                last_keep = session.monotonic()
                await db(lambda s: _beat(s, application_id, clock()))
        await session.sleep(POLL_S)


async def _keep(tools: Any) -> str | None:
    """B36: one keep of the held lease. "held" while the person holds its input (browserd's
    timers wait then, and a tool call would wait for their Give back), "kept" on any answer of
    browserd's tool, a refusal or a page error included (the call reset its idle timer, and the
    Confirm reads the page again), "ended" once the lease is gone, None when browserd did not
    answer (tried again at the next poll)."""
    try:
        where = await tools.ask_state()
        if where in ("held", "ended"):
            return where
        await tools.call("browser_wait_for", {"time": 0.1})
    except BrowserError as exc:
        return "ended" if exc.code == "ended" else None
    except StoreUnavailableError:
        return None
    return "kept"


async def _go(
    session: ApplySession,
    application_id: uuid.UUID,
    capability: str | None,
    db: Db,
    clock: Callable[[], datetime],
    stop: Callable[[], Awaitable[str | None]],
    auto: str,
) -> str:
    """The page read again, the emergency stop, the arm, then the gate's click: "clicked", the
    state an end wrote, "paced" (Full auto: the host's slot is not free yet) or "retry" (Full
    auto refused at the arm and handed to Review first: the held session waits on)."""
    from app.apply import gate

    tools, ready = session.tools, session.ready or {}
    try:
        shot = await tools.call("browser_snapshot", {})
        if shot.get("error") == "person_used":  # their Give back: the page is read again
            shot = await tools.call("browser_snapshot", {})
    except BrowserError:
        return await db(lambda s: _end_lost(s, application_id, clock()))
    page = shot.get("snapshot") if shot.get("ok") else None
    if not isinstance(page, str) or bare(page) != bare(str(ready.get("page") or "")):
        return await db(lambda s: _changed(s, application_id, clock()))
    ref = find_again(page, str(ready.get("role")), str(ready.get("label")))
    if ref is None or not capability:
        return await db(lambda s: _changed(s, application_id, clock()))
    code = await stop()
    arm = _arm_held if auto == "go" else _arm
    armed = await db(lambda s: arm(s, application_id, clock(), code))
    if armed == State.ready.value and auto == "go":
        return "retry"
    if armed != "submitting":
        return armed
    # From here a send may have happened: every end is `submitted` or `submit_unknown`.
    session.armed, session.phase, session.stopped, session.done = True, "confirm", "", None
    session.read_since_submit.clear()
    try:
        clicked = await gate.review_click(tools, ref, capability, str(ready.get("label") or ""))
    except BrowserError:
        clicked = {"ok": False}
    session.clicked = bool(clicked.get("ok"))
    return "clicked"
