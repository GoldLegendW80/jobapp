"""Failures, retries and "needs you" of the apply run (SPEC-apply, "Failures and retries"; apply
A10a). Pure rules and the few writes `run.py` asks for; no browser call here.

- **Retries before the click.** A fill that ends on a passing fault (`RETRYABLE`: a navigation
  timeout or failure, a 5xx page, browserd unavailable, the lease gone under the fill (a browser
  crash ends it), a stop or a dead worker) goes back to `queued` with `needs` = `retry` while
  retries are left: the waits are APPLY_RETRY_DELAYS_S (600 then 3,600 s), the first after
  attempt 1, the second after attempt 2; after the last it ends `failed` with its code. Any
  other code ends `failed` at once (an allow list: a code this module does not know is never
  retried), `internal_error` (a bug of our own code, which would repeat) included. `run.due`
  asks for a retry only once its time came (`retry_waiting`, by the clock it is given), so the
  person's next application goes meanwhile. A retry is a fill: it never moves an application
  past `ready`, so never to a click, and the authorisation of a Like or an approval is spent
  only by the gate.
- **The person.** `needs_person` keeps its reason in `needs`: `captcha`, `required_left`,
  `email_code`, `payment_requested`, `signin` (a wall the hand off of `signin.py` did not get
  past: the review queue's "Needs you: sign in to <host>", then a later hand off), and the run's
  own (`form_changed`, `no_adapter`, ...), and `forbidden` (the form answered 403; a 429 is
  retried as `http_429`). In Review first, for a step on the page (`WAIT_ON_PAGE`: a captcha,
  an e-mail code, a 403 page) the run keeps the lease and waits for the person at most
  APPLY_NEEDS_PERSON_WAIT_S, then the lease ends and the application keeps waiting. Full auto never
  waits: its item goes to the review queue (`full_auto.hand_over`).
- **A payment page** (`payment_page`): a field for a card number or a card's security code, or a
  card payment frame, ends the attempt as `needs_person: payment_requested`. The run reads the
  page before the adapter's or the form agent's fill, so a card shown at the start ends it with
  nothing typed; a card shown only after the fill ends it too, whatever state the fill reached.

Declared open points: the retry's time is counted from `updated_at`, which nothing writes on a
`queued` application before it is due; the wait for the person runs on the lease's active time,
since browserd has no wait for a captcha (only the sign in hand off suspends its timers), so a
lease that reaches its maximum ends the wait sooner; a payment asked in words only, with no card
field, is not seen.
"""

import re
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply.ats import base as ats_base
from app.apply.models import Application, ApplicationEvent, Mode, State

RETRY = "retry"
# Issue #871: the apply agent's run Anthropic refused as busy before any act. Its retries follow
# the agents' plan (agents/busy.py: Anthropic's delay, else 30 s, 2 then 8 minutes; 4 tries in
# 30 minutes), each one's time in its `retry` event's `due`, never the fill's delays.
ANTHROPIC_BUSY = "anthropic_busy"
HTTP_5XX = "http_5xx"
HTTP_429 = "http_429"
PAYMENT = "payment_requested"
RETRYABLE = frozenset(
    {
        "navigation_timeout",
        "navigation_failed",
        HTTP_5XX,
        HTTP_429,
        "unavailable",
        "ended",
        "interrupted",
    }
)
# The steps the person takes on the page itself, for which a Review first run keeps the lease.
WAIT_ON_PAGE = frozenset({"captcha", "email_code", "forbidden"})
WAIT_POLL_S = 5.0


def _setting(name: str) -> Any:
    from app.config import ConfigError, Settings, get_settings

    try:
        return getattr(get_settings(), name)
    except ConfigError:
        return Settings.model_fields[name].default


def _settings() -> Any:
    from app.config import ConfigError, Settings, get_settings

    try:
        return get_settings()
    except ConfigError:
        return Settings.model_construct()


def retry_delays() -> tuple[int, ...]:
    return tuple(int(part) for part in str(_setting("apply_retry_delays_s")).split(","))


def needs_person_wait_s() -> int:
    return int(_setting("apply_needs_person_wait_s"))


def retry_delay(attempt: int, code: str | None, delays: Sequence[int]) -> int | None:
    """The wait before the next attempt after attempt number `attempt` failed with `code`, or
    None when the application ends `failed`."""
    if code not in RETRYABLE or not 1 <= attempt <= len(delays):
        return None
    return delays[attempt - 1]


def after_failure(
    application: Application, code: str | None, now: datetime, delays: Sequence[int]
) -> tuple[State, dict[str, Any]]:
    """The state a failed fill moves to and its event's data. The caller moves it, under the
    application's row lock."""
    delay = retry_delay(application.attempt, code, delays)
    if delay is None:
        return State.failed, {}
    due = now + timedelta(seconds=delay)
    return State.queued, {"attempt": application.attempt, "delay_s": delay, "due": due.isoformat()}


def retry_waiting(now: datetime | None, delays: Sequence[int]) -> sa.ColumnElement[bool]:
    """True for a `queued` application whose retry's time has not come (`now` None: the
    database's clock)."""
    wait = sa.case(
        *((Application.attempt == i, delay) for i, delay in enumerate(delays, start=1)),
        else_=0,
    )
    since = sa.func.make_interval(0, 0, 0, 0, 0, 0, sa.cast(wait, sa.Float))
    clock: Any = sa.func.now() if now is None else sa.literal(now, sa.DateTime(timezone=True))
    # Never null: the tick negates it, and a null would hide every application without `needs`.
    retrying = sa.func.coalesce(Application.needs, "") == RETRY
    # ANTHROPIC_BUSY: the `due` its last retry event wrote (none: due now).
    due = (
        sa.select(sa.func.max(sa.cast(ApplicationEvent.data["due"].astext, sa.DateTime(True))))
        .where(
            ApplicationEvent.application_id == Application.id,
            ApplicationEvent.kind == RETRY,
            ApplicationEvent.data["code"].astext == ANTHROPIC_BUSY,
        )
        .correlate(Application)
        .scalar_subquery()
    )
    anthropic = sa.func.coalesce(Application.error_code, "") == ANTHROPIC_BUSY
    waits = sa.case(
        (anthropic, sa.func.coalesce(due > clock, sa.false())),
        else_=Application.updated_at + since > clock,
    )
    return sa.and_(retrying, waits)


def anthropic_busy_at(
    db: Session, application: Application, now: datetime, provider_at: datetime | None
) -> datetime | None:
    """When an application whose apply agent Anthropic refused as busy before any act at `now`
    tries again (`busy.plan` over its earlier such refusals of the window), Anthropic's
    `provider_at` first when it gave one; None when its tries or its time are used up."""
    from app.agents import busy

    limits = busy.bounds(_settings())
    since = now - timedelta(seconds=limits.window_s)
    refused = db.scalars(
        sa.select(ApplicationEvent.at)
        .where(
            ApplicationEvent.application_id == application.id,
            ApplicationEvent.kind == RETRY,
            ApplicationEvent.data["code"].astext == ANTHROPIC_BUSY,
            ApplicationEvent.at >= since,
            # Agents A15: a wait for a usage limit's reset counts no try.
            sa.func.coalesce(ApplicationEvent.data["limit"].astext, "") != "true",
        )
        .order_by(ApplicationEvent.at)
    ).all()
    provider = (provider_at - now).total_seconds() if provider_at is not None else None
    return busy.plan(list(refused), now, provider, limits)


def limit_at(db: Session, application: Application, now: datetime) -> datetime | None:
    """Agents A15: when the application's person's credential may start runs again after a
    session or spend limit; None when nothing holds it."""
    from app.agents import limits

    return limits.held_until(db, application.user_id, now)


def needs_count(db: Session, user_id: uuid.UUID) -> int:
    """How many of the person's applications wait in `needs_person` (the app shell's dot), and
    the apply agent's waits after an act on a submit element (A25, `submitting`)."""
    return int(
        db.execute(
            sa.select(sa.func.count()).where(
                Application.user_id == user_id,
                Application.mode != Mode.manual,
                sa.or_(
                    Application.state == State.needs_person,
                    sa.and_(
                        Application.state == State.submitting,
                        Application.needs == "agent_waits",
                    ),
                ),
            )
        ).scalar_one()
    )


# --- a payment page ----------------------------------------------------------------------------

_CARD = r"(?:(?:credit|debit|bank|payment) )?card"
_PAYMENT_FIELD = re.compile(
    rf"{_CARD} (?:number|no|#)|{_CARD} security code"
    r"|cvv2?|cvc2?|cvn|card verification (?:code|value|number)"
    r"|numero de (?:la )?carte(?: (?:bancaire|de credit|de paiement))?"
    r"|cryptogramme(?: visuel)?|code de securite de la carte"
)
_PAYMENT_FRAME = re.compile(r"secure (?:card )?(?:payment|card number) input frame")
_FIELD_ROLES = frozenset({"textbox", "spinbutton"})


def _plain(name: str) -> str:
    folded = ats_base.fold(ats_base.label_of(name)[0])
    kept = "".join(c if c.isalnum() or c in " #" else " " for c in folded)
    return " ".join(kept.split())


def payment_page(snapshot: str) -> bool:
    """The page asks for a card: a text field named, whole, as a card's number or security code
    (English or French), or a card payment frame. A label it does not name is no payment."""
    for node in ats_base.parse_snapshot(snapshot).walk():
        if node.role in _FIELD_ROLES and _PAYMENT_FIELD.fullmatch(_plain(node.name)):
            return True
        if node.role == "iframe" and _PAYMENT_FRAME.fullmatch(_plain(node.name)):
            return True
    return False
