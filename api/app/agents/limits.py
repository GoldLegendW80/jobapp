"""A credential that hit its Claude session limit or spend limit waits for the reset (agents A15,
issue #982, SPEC-agents.md "A15"). No SDK import: apply, documents and jobs read it too.

**The limit** (`reached`): Claude Code's own words for a usage limit of the plan ("You've hit
your session limit · resets 10:20am (UTC)", "You've hit your individual spend limit ... · your
weekly limit resets Dec 12, 2am"), never a rate limit of the API (a 429 "would exceed your rate
limit") nor an overload (529): those keep the short retry of agents A13 (busy.py).

**The reset** (`announced`): the time those words name, read in the zone they name (UTC when
they name none or one this server does not know), the next such time after now; Anthropic's own
`resets_at` of a refusing rate limit event comes first when the run had one. A reset in the past
or further than LIMIT_MAX away is not believed. Without one, the back off of BACKOFF_S: 15, 30,
then 60 minutes while the limits follow each other within STREAK of the last reset. A run
starts no new wait RUN_WAIT_MAX after its first one (`waited_out`): it fails busy, as a run that
cannot wait.

**One place** (`record`, `held_until`): `model_credentials.limited_until` of the person's
credential, written only on the credential the run used (`updated_at` unchanged): a new
credential has no limit, and each person's credential is their own, so a friend's runs never wait
for the owner's limit. A run of the credential that ends `done` after the reset clears it
(`clear`).
"""

import re
import uuid
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.agents.busy import LIMIT as LIMIT  # the `waiting` step's reason
from app.agents.busy import WAITING
from app.agents.models import AgentEvent, ModelCredential

BACKOFF_S = (900, 1800, 3600)
STREAK = timedelta(hours=1)
LIMIT_MAX = timedelta(days=8)
RUN_WAIT_MAX = timedelta(hours=24)
TEXT_MAX = 2000

# Claude Code's two forms for a limit of the plan, an allow list of its words: "You've hit your
# [plan words] limit" and "[Claude [AI]] <plan words> limit reached", each ending where its
# sentence or a "· resets" ends. Any other word before "limit" (rate, tokens, turns) is no limit.
_PLAN = r"(?:session|usage|spend|spending|individual|weekly|daily|5-hour|five-hour|opus|sonnet)"
_END = r"(?=[ \t]*(?:$|[·∙.,;:!|(]|set\s+by\b|resets?\b|for\s+this\s+organi[sz]ation\b))"
_REACHED = re.compile(
    rf"\byou(?:['\u2019]ve|\s+have)?\s+(?:hit|reached)\s+(?:your|the)\s+"
    rf"(?:{_PLAN}\s+){{0,3}}limit{_END}"
    rf"|^[ \t]*(?:(?:API\s+)?Error:\s*)?(?:Claude\s+(?:AI\s+)?)?(?:{_PLAN}\s+){{1,3}}"
    rf"limit\s+reached{_END}",
    re.IGNORECASE | re.MULTILINE,
)
# Words that make the sentence a condition, not a refusal ("If you've hit your session limit, ...").
_CONDITIONS = frozenset({"if", "when", "once", "unless", "until", "before", "after", "whether"})

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_RESETS = re.compile(
    r"\bresets?\s+(?:at\s+|on\s+)?"
    r"(?:(?P<month>[a-z]{3,9})\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?:at\s+)?)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm|a\.m\.|p\.m\.)?"
    r"(?!\s*(?:%|hours?|h\b|minutes?|min|days?))"
    r"(?:\s*\((?P<zone>[^()]{1,40})\))?",
    re.IGNORECASE,
)
# The CLI's older words: "Claude AI usage limit reached|<unix seconds>".
_EPOCH = re.compile(r"limit reached\|(?P<epoch>\d{9,11})\b", re.IGNORECASE)


def reached(text: str | None) -> bool:
    """Whether Claude Code's words say the credential hit a usage limit of its plan."""
    if not text:
        return False
    text = text[:TEXT_MAX]
    for found in _REACHED.finditer(text):
        before = text[: found.start()].split()
        if not before or before[-1].lower().strip(",;:") not in _CONDITIONS:
            return True
    return False


def _zone(name: str | None) -> tzinfo:
    if not name or name.strip().upper() in ("UTC", "GMT", "Z"):
        return UTC
    try:
        return ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _believed(at: datetime, now: datetime) -> datetime | None:
    return at if now < at <= now + LIMIT_MAX else None


def announced(text: str | None, now: datetime) -> datetime | None:
    """The reset the words name, the next one after `now`; None when they name none, or one that
    is past or further than LIMIT_MAX."""
    if not text:
        return None
    text = text[:TEXT_MAX]
    epoch = _EPOCH.search(text)
    if epoch is not None:
        return _believed(datetime.fromtimestamp(int(epoch.group("epoch")), UTC), now)
    found = _RESETS.search(text)
    if found is None:
        return None
    hour, minute = int(found.group("hour")), int(found.group("minute") or 0)
    half = (found.group("half") or "").lower().replace(".", "")
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    if not half and found.group("minute") is None:
        return None  # a bare number ("resets 5") names no time
    zone = _zone(found.group("zone"))
    local = now.astimezone(zone)
    month_name = found.group("month")
    if month_name is not None:
        month = _MONTHS.get(month_name.lower())
        if month is None:
            return None
        day = int(found.group("day"))
        for year in (local.year, local.year + 1):
            try:
                at = datetime(year, month, day, hour, minute, tzinfo=zone)
            except ValueError:
                return None
            if at > now:
                return _believed(at, now)
        return None
    at = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if at <= now:
        at = (local + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return _believed(at, now)


def reset_of(text: str | None, provider_at: datetime | None, now: datetime) -> datetime | None:
    """The reset a run was told: Anthropic's own `resets_at` first, else the words'."""
    if provider_at is not None and (at := _believed(provider_at, now)) is not None:
        return at
    return announced(text, now)


def backoff(previous_until: datetime | None, previous_s: int | None, now: datetime) -> int:
    """The back off of a limit with no reset named: the next of BACKOFF_S while the previous
    limit's end is within STREAK of `now`, else the first."""
    if previous_until is None or previous_s is None or now - previous_until > STREAK:
        return BACKOFF_S[0]
    later = [step for step in BACKOFF_S if step > previous_s]
    return later[0] if later else BACKOFF_S[-1]


def record(
    db: Session,
    user_id: uuid.UUID,
    checked_at: datetime,
    reset: datetime | None,
    now: datetime,
) -> datetime | None:
    """Write the limit on the person's credential when it is still the one the run used
    (`updated_at` = `checked_at`), under its row lock; a limit already recorded that ends later
    is kept, and so is a hold not ended yet when no reset is named. The time the credential's
    runs wait for; None when the credential changed. The caller commits."""
    row = db.execute(
        sa.select(ModelCredential.limited_until, ModelCredential.limited_backoff_s)
        .where(ModelCredential.user_id == user_id, ModelCredential.updated_at == checked_at)
        .with_for_update()
    ).one_or_none()
    if row is None:
        return None
    if reset is not None:
        until, step = reset, None
    elif row.limited_until is not None and row.limited_until > now:
        # Runs refused at once by one limit (a CV and its letter) share its hold: no next step.
        return row.limited_until
    else:
        step = backoff(row.limited_until, row.limited_backoff_s, now)
        until = now + timedelta(seconds=step)
    if row.limited_until is not None and row.limited_until > until:
        return row.limited_until
    db.execute(
        sa.update(ModelCredential)
        .where(ModelCredential.user_id == user_id)
        .values(limited_until=until, limited_backoff_s=step)
        .execution_options(synchronize_session=False)
    )
    return until


def held_until(db: Session, user_id: uuid.UUID, now: datetime) -> datetime | None:
    """When the person's credential may start runs again; None when it may now."""
    until = db.scalar(
        sa.select(ModelCredential.limited_until).where(ModelCredential.user_id == user_id)
    )
    return until if until is not None and until > now else None


def held(user_id: sa.ColumnElement[uuid.UUID], now: datetime | None) -> sa.ColumnElement[bool]:
    """True for a person whose credential waits for its reset (`now` None: the database's
    clock), for a query over the person's rows."""
    clock = sa.func.now() if now is None else sa.literal(now, sa.DateTime(timezone=True))
    return sa.exists().where(
        ModelCredential.user_id == user_id, ModelCredential.limited_until > clock
    )


def clear(db: Session, user_id: uuid.UUID, checked_at: datetime, now: datetime) -> bool:
    """A run of the credential ended `done` once its limit had passed: the back off starts
    again from its first step. A run that ends `done` before the reset made its calls before
    the limit, and clears nothing. The caller commits."""
    result = db.execute(
        sa.update(ModelCredential)
        .where(
            ModelCredential.user_id == user_id,
            ModelCredential.updated_at == checked_at,
            ModelCredential.limited_until <= now,
        )
        .values(limited_until=None, limited_backoff_s=None)
        .execution_options(synchronize_session=False)
    )
    return bool(result.rowcount)


def waited_out(db: Session, run_id: uuid.UUID, now: datetime) -> bool:
    """Whether the run's first wait for a usage limit's reset began RUN_WAIT_MAX or more before
    `now`: it waits no more, so a limit that never lifts cannot keep it queued for good."""
    first = db.scalar(
        sa.select(sa.func.min(AgentEvent.at)).where(
            AgentEvent.run_id == run_id,
            AgentEvent.kind == WAITING,
            AgentEvent.data["reason"].astext == LIMIT,
        )
    )
    return first is not None and now - first >= RUN_WAIT_MAX
