"""The states of an application and the moves between them (SPEC-apply, "States").

`queued` → `filling` → `needs_person` or `ready` → `approved` (Review first) or `held` (Full
auto's hold) → `submitting` → `submitted`, `submit_unknown` or `refused_by_site`.
Besides: `rehearsed` (a dry run stopped before the click), `cancelled`, `blocked` (a guardrail
refused it, with its code), `posting_closed`.

`TRANSITIONS` is the whole table: a move not in it raises `TransitionError`, and `move` is the
one function that changes `applications.state`. The ends (`models.ENDED`: failed, rehearsed,
cancelled, blocked, posting_closed) have no way out, and neither has `submitted`, with one
exception: a Full auto rehearsal the person answers Yes to goes from `rehearsed` to `ready`
(A13a, `full_auto.confirm_rehearsal`; `move` refuses it in any other mode). A new attempt after
an end is a new application. Two rules of the spec are in the table itself:

- `submit_unknown` never goes back to `submitting`: the app never submits it again by itself.
  The person says "It was submitted" (to `submitted`) or "Try again", which is a new approval
  of the refilled form (to `ready`).
- `submitting` is reached only from `approved` or `held`, the two states that follow a decision.

Tightened by apply A6 (issue #296):
- `approved` and `held` are entered only by the gate's decision (`move(..., by_gate=True)`, which
  only `gate.decide` passes, after it spent an unused authorisation). Every way back to `ready`
  (`form_changed`, "Try again" after `submit_unknown` or `refused_by_site`) therefore needs a new
  approval before `submitting` again (test_try_again_needs_a_new_approval).
- `submitting` is committed just before the click, so it ends only in the three outcomes of a
  click: `submitted`, `submit_unknown`, `refused_by_site`. It never ends in a state that frees the
  unique indexes (cancelled, blocked, posting_closed, failed) as if nothing was sent; a crash
  after it is `submit_unknown` (`submit.py`). The one exception is a refusal proven to come
  before the click (`move`'s `click_refused`): back to `ready`, or `blocked` or `posting_closed`
  when the gate's checks again between the arm and the click refuse it as `recheck` would.
  The other: One click Apply's arm whose lease sent nothing since, by browserd's watch and the
  agent's own report (A35, `move(..., sent_nothing=True)`, AGENT_SENT_NOTHING), back to
  `filling`, then the end of a run that never armed.
  The third: the gate's click on the control Review first's agent named, whose page after
  proves a new step of the form (A41, `hand_back.give`, `move(..., gate_step=True)`), back to
  `filling` for the agent to go on; from then on an end that would say nothing was sent records
  `submit_unknown` through `submitting` (`hand_back.kept_unknown`, GATE_STEP_MOVES).
- A rehearsal (`dry_run`) never reaches `submitting`: the gate records `rehearsed` from
  `approved` after the refill and the read back, before the click. `ready` has no move to
  `rehearsed`: a rehearsal always passes the gate first.
- Apply myself (A9, `apply/manual.py`): the person clicks the site's own Submit, so the app
  records `submitted` from `queued`, `filling` or `needs_person` without `submitting` and
  without the gate (`MANUAL_SENT_FROM`), for a `manual` application only
  (test_the_manual_move_is_for_manual_applications_only).
- One click Apply's agent (A19, `applier.py`, owner 2026-11-05): the agent clicks Submit
  itself, so the app commits `submitting` from `filling` just before browserd lets its first
  act on a submit element through (`move(..., by_agent=True)`, for a `direct` application only,
  AGENT_MOVES); the outcomes are then the usual ones (test_a19_applier). After a control that
  may have sent the form, the person's Try again (gate.retry, or the answer to the question the
  agent asked there, applier.answer_question) moves `submit_unknown` to `queued` for one more
  run of the agent (`move(..., retried_by_person=True)`, PERSON_RETRIES), never the tick.
- Before the click the submit lease may stop: `approved` to `ready` (a difference on the read
  back, the approval spent), `needs_person` (a captcha on the refilled form), or an end.
- The person's Cancel at any moment (A24, owner 2026-11-26, `gate.stopped_by_person`): before
  an end, `cancelled`; from `submitting` the table's own `submit_unknown`. Only the person's "It
  was not sent" (`gate.not_sent`) moves `submit_unknown` to `cancelled`
  (`move(..., not_sent_by_person=True)`, PERSON_NOT_SENT), never the app. A confirmation the
  apply agent read before the Cancel reached its run is recorded over the Cancel's end, through
  `submitting` (`move(..., confirmed_before_cancel=True)`, SENT_BEFORE_CANCEL).
"""

from datetime import datetime

from app.apply.models import ENDED, Application, Mode, State

S = State

# Before the click, a fill may stop for good at any point: the person cancels, a guardrail
# refuses, the posting closed, the retries ran out.
_STOPS = frozenset({S.cancelled, S.blocked, S.posting_closed, S.failed})

TRANSITIONS: dict[State, frozenset[State]] = {
    # filling: a lease took it. queued again: a retry of A10 before the click.
    S.queued: frozenset({S.filling}) | _STOPS,
    S.filling: frozenset({S.queued, S.needs_person, S.ready}) | _STOPS,
    S.needs_person: frozenset({S.queued, S.filling, S.ready}) | _STOPS,
    # filling: refilled (an edit, or the submit lease of an approval reopening the form).
    # Never `rehearsed` directly: a rehearsal ends only after the gate (A5 stops a dry run at
    # `ready`, the submit lease records `rehearsed` from `approved` or `held`).
    S.ready: frozenset({S.queued, S.filling, S.needs_person, S.approved, S.held}) | _STOPS,
    # ready: the approval no longer matches (form_changed on the refill), back to the queue.
    # needs_person: a captcha on the refilled form. cancelled: the kill switch, checked again
    # just before the click.
    S.approved: frozenset({S.ready, S.needs_person, S.submitting, S.rehearsed}) | _STOPS,
    # ready: Full auto's refusal sends the item to the review queue, never to the bin.
    S.held: frozenset({S.ready, S.needs_person, S.submitting, S.rehearsed}) | _STOPS,
    # The three uncertain/observed outcomes. Only a refusal proven to come before the click can
    # leave otherwise (move's click_refused, NO_CLICK_TO): browserd's input refusal, or the
    # gate's checks again under its locks between the arm and the click.
    S.submitting: frozenset({S.submitted, S.submit_unknown, S.refused_by_site}),
    S.refused_by_site: frozenset({S.ready, S.filling, S.cancelled}),
    S.submit_unknown: frozenset({S.submitted, S.ready}),
    S.submitted: frozenset(),
    **{end: frozenset() for end in ENDED},
    # The Yes to a Full auto rehearsal: to the review queue, `mode` review and `dry_run` false.
    S.rehearsed: frozenset({S.ready}),
}

# Apply myself: the person sent it from the live view, the one way to `submitted` past the gate.
MANUAL_SENT_FROM = frozenset({S.queued, S.filling, S.needs_person})

# One click Apply's agent (A19): its own first act on a submit element, never another mode's.
# A20: Review first's run, from `ready` too: a held session lost after a step act browserd traced
# records the possible send (confirm.lost), never a click. A32: Full auto's run on that lease.
AGENT_MOVES = {S.filling: frozenset({S.submitting}), S.ready: frozenset({S.submitting})}
# The apply agent (A19, Review first's A20): the person's Try again after a send it could not
# confirm (applier.retry, only for an application the agent ran).
PERSON_RETRIES = {S.submit_unknown: frozenset({S.queued})}
# The person's "It was not sent" (A24): their own word frees the posting for their next Apply.
PERSON_NOT_SENT = {S.submit_unknown: frozenset({S.cancelled})}
# A24: the apply agent read the site's confirmation before the person's Cancel reached its run:
# the send it confirmed is recorded over the Cancel's end (applier.finish), never a click.
SENT_BEFORE_CANCEL = {
    S.cancelled: frozenset({S.submitting}),
    S.submit_unknown: frozenset({S.submitting}),
}

# Issue #871: a run after the person's Try again on `submit_unknown` (`submitted_at` kept) that
# ends `failed` before any send of its own ends `submit_unknown` again (`run._end`), never
# `failed`: the earlier click may have sent it.
STILL_UNKNOWN = {
    S.queued: frozenset({S.submit_unknown}),
    S.filling: frozenset({S.submit_unknown}),
    S.needs_person: frozenset({S.submit_unknown}),
    S.ready: frozenset({S.submit_unknown}),
    # The gate's decision on a Try again that kept `submitted_at`: a lost session or a changed
    # form ends it from `approved` or `held` too (`confirm.lost`, `confirm._changed`).
    S.approved: frozenset({S.submit_unknown}),
    S.held: frozenset({S.submit_unknown}),
}

# A35: One click Apply's arm whose lease sent nothing since (`applier.sent_nothing`, browserd's
# watch of every request and form): the run ends as one that never armed.
AGENT_SENT_NOTHING = {S.submitting: frozenset({S.filling})}

# A41: the gate's click led to a new step of the form (`hand_back.give`): the agent goes on
# filling; after it, an end that would say nothing was sent is `submit_unknown` instead
# (`hand_back.kept_unknown`), through `submitting`.
GATE_STEP_MOVES = {
    S.submitting: frozenset({S.filling}),
    **{s: frozenset({S.submitting}) for s in (S.filling, S.ready, S.approved, S.held)},
}

# Where a `submitting` with no click goes (`move(..., click_refused=True)`): back to `ready`, or
# the end `recheck` gives the same refusal before the arm (never apply, a closed posting).
NO_CLICK_TO = frozenset({S.ready, S.blocked, S.posting_closed})

# The states in which the app has clicked Submit: they hold the posting for good.
CLICKED = frozenset({S.submitted, S.submit_unknown})
# The states only the gate's decision enters.
DECIDED = frozenset({S.approved, S.held})


class TransitionError(ValueError):
    """A move that the table does not allow. Its message names the two states only."""


def allowed(current: State, to: State) -> bool:
    return to in TRANSITIONS[current]


def move(
    application: Application,
    to: State,
    now: datetime,
    *,
    by_gate: bool = False,
    click_refused: bool = False,
    by_agent: bool = False,
    retried_by_person: bool = False,
    not_sent_by_person: bool = False,
    confirmed_before_cancel: bool = False,
    sent_nothing: bool = False,
    still_unknown: bool = False,
    gate_step: bool = False,
) -> None:
    """Move `application` to `to`, or raise TransitionError. The caller holds its row lock and
    commits. `submitted_at` is set when the move records the click, and kept after it. Only the
    gate's decision passes `by_gate` (into `approved` or `held`); a rehearsal never moves to
    `submitting`. Only the submit driver sets `click_refused`, for a refusal proven to come
    before the click (browserd's native input refusal, the checks again between the arm and the
    click): `submitting` then moves to one of NO_CLICK_TO, the original approval stays spent, a
    fresh approval is required, and no version is frozen."""
    current = State(application.state)
    sent_by_person = (
        application.mode is Mode.manual and to is S.submitted and current in MANUAL_SENT_FROM
    )
    no_click = click_refused and current is S.submitting and to in NO_CLICK_TO
    # A20: in Review first's agent run only to record a send the site showed before any Confirm
    # (applier._finish_review), never to click: that agent's lease has no capability.
    agent_click = (
        by_agent
        and application.mode in (Mode.direct, Mode.review, Mode.full_auto)
        and to in AGENT_MOVES.get(current, ())
    )
    person_retry = (
        retried_by_person
        and application.mode in (Mode.direct, Mode.review)
        and to in PERSON_RETRIES.get(current, ())
    )
    said_not_sent = not_sent_by_person and to in PERSON_NOT_SENT.get(current, ())
    nothing_left = (
        sent_nothing
        and application.mode is Mode.direct
        and to in AGENT_SENT_NOTHING.get(current, ())
    )
    agent_confirmed = (
        confirmed_before_cancel
        and application.mode in (Mode.direct, Mode.review, Mode.full_auto)
        and to in SENT_BEFORE_CANCEL.get(current, ())
    )
    # Issue #871: the person's Try again after a possible send whose run then failed before any
    # send of its own: the earlier click may still have sent it, so it stays maybe sent.
    kept_unknown = (
        still_unknown
        and application.submitted_at is not None
        and to in STILL_UNKNOWN.get(current, ())
    )
    stepped_on = (
        gate_step
        and application.mode in (Mode.review, Mode.full_auto)
        and not application.dry_run
        and to in GATE_STEP_MOVES.get(current, ())
    )
    if not (
        sent_by_person
        or kept_unknown
        or stepped_on
        or no_click
        or agent_click
        or person_retry
        or said_not_sent
        or nothing_left
        or agent_confirmed
        or allowed(current, to)
    ):
        raise TransitionError(f"an application cannot move from {current.value} to {to.value}")
    if to in DECIDED and not by_gate:
        raise TransitionError(
            f"an application cannot move from {current.value} to {to.value} without a decision"
        )
    if current is S.rehearsed and application.mode is not Mode.full_auto:
        raise TransitionError(
            f"an application cannot move from {current.value} to {to.value} outside Full auto"
        )
    if to is S.submitting and application.dry_run:
        raise TransitionError(
            f"an application cannot move from {current.value} to {to.value} in a rehearsal"
        )
    application.state = to
    application.updated_at = now
    if to in CLICKED and application.submitted_at is None:
        application.submitted_at = now
