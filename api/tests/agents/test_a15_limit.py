"""Agents A15: a credential that hit its Claude session limit or spend limit waits for the reset
(app/agents/limits.py, runner.execute, runs.reap_stale, jobs reader.paused): the words read in a
table of real and near-miss inputs, the reset recorded on the credential, every run of that
credential held until then and counting no try, a friend's credential untouched, a 429 and a 529
keeping the short retry of A13; on the fake backend and a real Postgres."""

import asyncio
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import failures, limits, runner, runs
from app.agents.crypto import Keyring
from app.agents.models import AgentRun, ModelCredential, RunStatus
from app.apply import applier
from app.config import Settings
from app.jobs import reader
from tests.agents.run_helpers import (
    Backends,
    add_user,
    context,
    events,
    new_run,
    run_row,
    save_credential,
)
from tests.conftest import make_settings

T0 = datetime(2029, 12, 31, 23, 0, tzinfo=UTC)
SESSION_RESET = datetime(2030, 1, 1, 10, 20, tzinfo=UTC)  # limit_session_once.json's words
SPEND_RESET = datetime(2030, 1, 3, 2, 0, tzinfo=UTC)  # limit_spend.json's words


class Clock:
    def __init__(self, at: datetime = T0) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def move_to(self, at: datetime) -> None:
        self.at = at


# --- the words --------------------------------------------------------------------------------

REACHED = [
    "You've hit your session limit · resets 10:20am (UTC)",
    "You've hit your individual spend limit · ask your admin to raise it · your weekly limit "
    "resets Dec 12, 2am",
    "You've hit your limit · resets 5am (Europe/Paris)",
    "You have hit your session limit",
    "YOU'VE HIT YOUR SESSION LIMIT",
    "Claude AI usage limit reached|1893456000",
    "Claude usage limit reached. Your limit will reset at 3pm.",
    "5-hour limit reached ∙ resets 3pm",
    "Weekly limit reached · resets Oct 9, 2pm",
    "Opus weekly limit reached · resets Jan 2, 9am",
    "You've reached your usage limit",
    "You've hit your weekly limit · resets Jan 2 at 9am",
    "You've reached the spend limit set by your admin",
    "Session limit reached ∙ resets 11pm",
    "You've hit your Opus limit · resets 4pm",
    "You've hit your daily limit",
    "Spending limit reached for this organization",
    "API Error: You've hit your session limit · resets 10:20am (UTC)",
    "you've hit your session limit · resets 10:20am (utc)",
    "You’ve hit your session limit · resets 10:20am",
    "You've\thit your\nsession limit",
    "Error: Claude AI usage limit reached|1893456000",
    "Opus limit reached · resets 4pm",
    "You hit your session limit.",
    "You have reached your weekly limit, resets Jan 2, 9am",
    "Note: the run stopped.\nSession limit reached ∙ resets 11pm",
    "You've hit your Sonnet weekly limit · resets Jan 2, 9am",
    "You've hit your five-hour limit!",
]
NOT_REACHED = [
    "API Error: 429 rate_limit_error: This request would exceed your rate limit.",
    "API Error: 529 Overloaded",
    'API Error: 529 {"type":"error","error":{"type":"overloaded_error"}}',
    "You've hit your rate limit",
    "rate_limit",
    "Rate limited. Try again in 30 seconds.",
    "Prompt is too long",
    "You've reached the maximum context limit",
    "You've hit your token limit for this request",
    "The run reached its limit of 12 turns.",
    "Credit balance is too low",
    "limit",
    "",
    "Limitless ambition",
    "The session ended",
    "Unlimited usage",
    "API Error: 500 Internal server error",
    "This request would exceed the rate limit for your organization",
    "Spend wisely",
    "You've hit the target",
    # Ordinary errors that name some other limit (review of PR #991): the plan's words only.
    "You've hit the per-minute limit",
    "Error: hit your concurrency limit",
    "Reached the maximum turns limit",
    "Claude hit the max_tokens limit",
    "You've hit the output tokens limit",
    "You've reached the request size limit",
    "hit the tool call limit",
    "Error: reached the maximum budget limit for this run",
    "Error: the session limit for browser leases was reached",
    "Browser daily limit exceeded",
    "API Error: 400 messages: the usage limit of attachments",
    "You've hit the session limit for browser leases",
    "You've hit your session limit of 3 open tabs",
    "You've reached your weekly limit of saved searches",
    "Browser session limit reached",
    "Error: browser session limit reached",
    "The worker reached the session limit",
    "Your job reached the daily limit",
    "You've hit your file upload limit",
    "You've hit your API key limit",
    "You've reached the limit of 5 sessions",
    "You've hit your session limits",
    "Session limit exceeded",
    "Daily limit: 10 postings",
    "Weekly limit reached for saved searches",
    "Usage limit reached for attachments",
    "Rate limit reached",
    "Token limit reached",
    "Concurrency limit reached",
    "Context limit reached",
    "Request size limit reached · try a smaller file",
    "If you've hit your session limit, wait for the reset",
    "When you hit your usage limit the run waits",
    "You haven't hit your session limit",
    "You have not reached your usage limit",
    "You've almost hit your session limit",
    "The model wrote: you've hit your session limitless plan",
    "Your session limit is 5 hours",
    "Error: hit the 5-hour limit of the sandbox",
]


@pytest.mark.parametrize("words", REACHED)
def test_claude_code_s_words_for_a_plan_s_limit_are_read_as_a_limit(words: str) -> None:
    assert limits.reached(words)


@pytest.mark.parametrize("words", NOT_REACHED)
def test_a_rate_limit_an_overload_and_other_errors_are_no_limit(words: str) -> None:
    assert not limits.reached(words)


NOW = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
ANNOUNCED = [
    ("You've hit your session limit · resets 10:20am (UTC)", datetime(2026, 12, 12, 10, 20)),
    ("resets 10:20am", datetime(2026, 12, 12, 10, 20)),
    ("resets 7am (UTC)", datetime(2026, 12, 13, 7, 0)),  # past today: tomorrow
    ("resets 8am (UTC)", datetime(2026, 12, 13, 8, 0)),  # now exactly: tomorrow
    ("resets 12am", datetime(2026, 12, 13, 0, 0)),
    ("resets 12pm", datetime(2026, 12, 12, 12, 0)),
    ("resets 2:05 p.m.", datetime(2026, 12, 12, 14, 5)),
    ("resets 14:30 (UTC)", datetime(2026, 12, 12, 14, 30)),
    ("resets 5am (Europe/Paris)", datetime(2026, 12, 13, 4, 0)),
    ("resets 10am (Mars/Olympus)", datetime(2026, 12, 12, 10, 0)),  # unknown zone: UTC
    ("your weekly limit resets Dec 12, 2pm", datetime(2026, 12, 12, 14, 0)),
    ("your weekly limit resets Dec 14, 2am", datetime(2026, 12, 14, 2, 0)),
    ("resets December 15th, 9am", datetime(2026, 12, 15, 9, 0)),
    ("resets Jan 2 at 9am", None),  # 2027-01-02: past LIMIT_MAX, not believed
    ("resets Dec 12, 2am", None),  # past this year, next year is far: not believed
    ("Claude AI usage limit reached|1797073200", datetime(2026, 12, 12, 11, 0)),
    ("Claude AI usage limit reached|1700000000", None),  # in the past
    ("You've hit your session limit", None),
    ("resets in 3 hours", None),
    ("resets 5", None),
    ("resets 25:00", None),
    ("resets 13pm", None),
    ("resets Foo 3, 2am", None),
    ("resets Feb 30, 2am", None),
    ("", None),
]


@pytest.mark.parametrize(("words", "expected"), ANNOUNCED)
def test_the_announced_reset_is_the_next_one_after_now_in_utc(
    words: str, expected: datetime | None
) -> None:
    found = limits.announced(words, NOW)
    assert found == (expected.replace(tzinfo=UTC) if expected is not None else None)


def test_anthropic_s_own_reset_comes_before_the_words_and_a_far_one_is_not_believed() -> None:
    told = NOW + timedelta(hours=1)
    assert limits.reset_of("resets 10:20am", told, NOW) == told
    assert limits.reset_of("resets 10:20am", NOW + timedelta(days=30), NOW) == datetime(
        2026, 12, 12, 10, 20, tzinfo=UTC
    )
    assert limits.reset_of(None, None, NOW) is None


def test_the_back_off_without_a_reset_is_15_then_30_then_60_minutes_while_limits_follow() -> None:
    assert limits.backoff(None, None, NOW) == 900
    assert limits.backoff(NOW, 900, NOW) == 1800
    assert limits.backoff(NOW, 1800, NOW) == 3600
    assert limits.backoff(NOW, 3600, NOW) == 3600
    # After an announced reset (no back off), or long after the last one: the first step.
    assert limits.backoff(NOW, None, NOW) == 900
    assert limits.backoff(NOW - timedelta(hours=1, seconds=1), 1800, NOW) == 900
    assert limits.backoff(NOW - timedelta(hours=1), 1800, NOW) == 3600


def test_refusals_at_one_moment_share_the_first_step_of_the_back_off(
    factory: sessionmaker[Session], keyring: Keyring
) -> None:
    owner = _person(factory, keyring)
    with factory() as db:
        used = db.get(ModelCredential, owner)
        assert used is not None
        checked_at = used.updated_at
    first_step = T0 + timedelta(seconds=900)
    # The CV and the letter of one Apply, and a chat, meet the limit at once: one 15 minute hold.
    for _ in range(3):
        with factory() as db:
            assert limits.record(db, owner, checked_at, None, T0) == first_step
            db.commit()
    assert _limited(factory, owner) == (first_step, 900)
    # One second before its end the hold still stands; at its end the next refusal steps up.
    with factory() as db:
        assert limits.record(db, owner, checked_at, None, first_step - timedelta(seconds=1)) == (
            first_step
        )
        assert limits.record(db, owner, checked_at, None, first_step) == first_step + timedelta(
            seconds=1800
        )
        db.commit()
    assert _limited(factory, owner) == (first_step + timedelta(seconds=1800), 1800)


# --- the runs ---------------------------------------------------------------------------------


@pytest.fixture
def keyring(key: str) -> Keyring:
    return Keyring.from_text(key)


@pytest.fixture
def settings(migrated_url: str, key: str, tmp_path: Path) -> Settings:
    scratch = tmp_path / "scratch"
    scratch.mkdir(exist_ok=True)
    return make_settings(migrated_url, credentials_key=key, agents_scratch_dir=str(scratch))


def _person(factory: sessionmaker[Session], keyring: Keyring) -> uuid.UUID:
    user = add_user(factory, f"e2e-limit-{uuid.uuid4().hex[:8]}@example.org")
    save_credential(factory, keyring, user)
    return user


def _rc(settings: Settings, factory: Any, keyring: Keyring, clock: Clock, backends: Any) -> Any:
    return replace(context(settings, factory, keyring, backends), clock=clock)


def _run(rc: Any, run_id: uuid.UUID, **kw: Any) -> RunStatus | None:
    return asyncio.run(runner.execute(rc, run_id, **kw))


def _waits(factory: sessionmaker[Session], run_id: uuid.UUID) -> list[dict[str, Any]]:
    return [data for kind, data in events(factory, run_id) if kind == "waiting"]


def _limited(factory: sessionmaker[Session], user: uuid.UUID) -> tuple[Any, Any]:
    with factory() as db:
        row = db.get(ModelCredential, user)
        assert row is not None
        return row.limited_until, row.limited_backoff_s


def test_a_session_limit_holds_every_run_of_the_credential_until_its_reset_and_no_other(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock, backends = Clock(), Backends()
    rc = _rc(settings, factory, keyring, clock, backends)
    owner, friend = _person(factory, keyring), _person(factory, keyring)
    first = new_run(factory, owner, {"message": "hello", "script": "limit_session_once"})

    assert _run(rc, first, may_wait=True, paced=True) is RunStatus.queued
    assert run_row(factory, first).status is RunStatus.queued
    assert _waits(factory, first) == [
        {
            "reason": "limit",
            "at": SESSION_RESET.isoformat(),
            "retry": "refused",
            "try": 1,
            "of": 4,
            "paced": True,
        }
    ]
    assert _limited(factory, owner) == (SESSION_RESET, None)
    assert len(backends.made) == 1

    # Another run of the same credential is held at its claim: no call into the limit.
    second = new_run(factory, owner, {"message": "again"})
    assert _run(rc, second, may_wait=True, paced=True) is RunStatus.queued
    assert _waits(factory, second)[-1]["reason"] == "limit"
    assert _waits(factory, second)[-1]["retry"] == "held"
    assert len(backends.made) == 1

    # A friend's credential is not paused by the owner's limit.
    other = new_run(factory, friend, {"message": "hi"})
    assert _run(rc, other, may_wait=True, paced=True) is RunStatus.done
    assert len(backends.made) == 2

    # One second before the reset: still held. At the reset: both start and succeed.
    clock.move_to(SESSION_RESET - timedelta(seconds=1))
    assert _run(rc, first, may_wait=True) is RunStatus.queued
    assert len(backends.made) == 2
    clock.move_to(SESSION_RESET)
    assert _run(rc, first, may_wait=True) is RunStatus.done
    assert _run(rc, second, may_wait=True) is RunStatus.done
    row = run_row(factory, first)
    assert (row.status, row.error, row.output) == (
        RunStatus.done,
        None,
        {"text": "You said: hello"},
    )
    # A run done after the reset clears the limit, so the next back off starts from its first.
    assert _limited(factory, owner) == (None, None)


def test_a_limit_wait_counts_no_try_however_many_times_the_limit_comes_back(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock = Clock()
    rc = _rc(settings, factory, keyring, clock, Backends())
    owner = _person(factory, keyring)
    run_id = new_run(factory, owner, {"message": "hello", "script": "limit_no_reset"})
    expected = []
    for step in (900, 1800, 3600, 3600, 3600, 3600):
        expected.append(clock.at + timedelta(seconds=step))
        assert _run(rc, run_id, may_wait=True) is RunStatus.queued
        assert _waits(factory, run_id)[-1]["at"] == expected[-1].isoformat()
        assert _limited(factory, owner) == (expected[-1], step)
        clock.move_to(expected[-1])
    # Six limits, well past A13's four tries in 30 minutes: still waiting, never failed.
    assert run_row(factory, run_id).status is RunStatus.queued
    assert all(wait["try"] == 1 for wait in _waits(factory, run_id))


def test_a_run_starts_no_new_limit_wait_a_day_after_its_first_and_fails_busy(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock, backends = Clock(), Backends()
    rc = _rc(settings, factory, keyring, clock, backends)
    owner = _person(factory, keyring)
    met = new_run(factory, owner, {"message": "hello", "script": "limit_no_reset"})
    held = new_run(factory, owner, {"message": "hello", "script": "limit_no_reset"})
    assert _run(rc, met, may_wait=True) is RunStatus.queued
    assert _run(rc, held, may_wait=True) is RunStatus.queued
    assert _waits(factory, held)[-1]["retry"] == "held"
    # One second short of a day since its first limit wait: the limit comes back, it waits again.
    clock.move_to(T0 + limits.RUN_WAIT_MAX - timedelta(seconds=1))
    assert _run(rc, met, may_wait=True) is RunStatus.queued
    # A day after: a limit that never lifts makes it fail busy, as a run that cannot wait.
    clock.move_to(T0 + limits.RUN_WAIT_MAX)
    assert _run(rc, met, may_wait=True) is RunStatus.failed
    assert run_row(factory, met).error == failures.BUSY
    # A run held at its claim a day ago is held no more: it fails busy, with no call into the limit.
    with factory() as db:
        db.execute(
            sa.update(ModelCredential)
            .where(ModelCredential.user_id == owner)
            .values(limited_until=SPEND_RESET + timedelta(days=1), limited_backoff_s=None)
        )
        db.commit()
    made = len(backends.made)
    assert _run(rc, held, may_wait=True) is RunStatus.failed
    assert (run_row(factory, held).error, len(backends.made)) == (failures.BUSY, made)


def test_a_spend_limit_waits_for_the_weekly_reset_its_words_name(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock = Clock()
    rc = _rc(settings, factory, keyring, clock, Backends())
    owner = _person(factory, keyring)
    run_id = new_run(factory, owner, {"message": "hello", "script": "limit_spend"})
    assert _run(rc, run_id, may_wait=True) is RunStatus.queued
    assert _waits(factory, run_id)[-1]["at"] == SPEND_RESET.isoformat()
    assert _limited(factory, owner) == (SPEND_RESET, None)
    # Six hours later the reaper's bound of a queued run does not fail a run waiting for a reset.
    later = T0 + timedelta(hours=7)
    plain = new_run(factory, owner, {"message": "never started"})
    with factory() as db:
        db.execute(
            sa.update(AgentRun)
            .where(AgentRun.id.in_((run_id, plain)))
            .values(created_at=T0 - timedelta(minutes=1))
        )
        runs.reap_stale(db, later, timedelta(hours=1), timedelta(hours=6))
        db.commit()
    assert run_row(factory, run_id).status is RunStatus.queued
    assert (run_row(factory, plain).status, run_row(factory, plain).error) == (
        RunStatus.failed,
        runs.LOST,
    )


def test_a_run_that_cannot_wait_fails_unstarted_and_hands_the_reset_to_its_caller(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock, backends = Clock(), Backends()
    rc = _rc(settings, factory, keyring, clock, backends)
    owner = _person(factory, keyring)
    # The run that meets the limit, as the apply agent runs: in its caller's process, no wait.
    met = new_run(factory, owner, {"message": "hello", "script": "limit_session_once"})
    assert _run(rc, met) is RunStatus.failed
    assert (run_row(factory, met).error, _limited(factory, owner)[0]) == (
        failures.BUSY,
        SESSION_RESET,
    )
    # The next one makes no call at all, and its caller reads the reset there.
    held = new_run(factory, owner, {"message": "hello", "script": "limit_session_once"})
    assert _run(rc, held) is RunStatus.failed
    assert len(backends.made) == 1
    assert run_row(factory, held).error == failures.BUSY
    with factory() as db:
        for run_id in (met, held):
            ran = applier.ran_of(db, run_id)
            assert ran.stopped == "anthropic_busy"
    # The hiring panel's runs wait only within their job's own bound: one past it fails as busy.
    panel = new_run(factory, owner, {"message": "hello"})
    until = T0 + timedelta(minutes=4)
    assert _run(rc, panel, may_wait=True, wait_until=until) is RunStatus.failed
    assert len(backends.made) == 1


def test_a_429_and_a_529_keep_the_short_retry_and_record_no_limit(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    clock = Clock()
    rc = _rc(settings, factory, keyring, clock, Backends())
    owner = _person(factory, keyring)
    run_id = new_run(factory, owner, {"message": "hello", "script": "busy_once"})
    assert _run(rc, run_id, may_wait=True) is RunStatus.queued
    [wait] = _waits(factory, run_id)
    assert (wait["reason"], wait["at"]) == ("busy", (T0 + timedelta(seconds=30)).isoformat())
    assert _limited(factory, owner) == (None, None)


def test_the_limit_belongs_to_the_credential_the_run_used(
    settings: Settings, factory: sessionmaker[Session], keyring: Keyring
) -> None:
    owner = _person(factory, keyring)
    with factory() as db:
        used = db.get(ModelCredential, owner)
        assert used is not None
        checked_at = used.updated_at
        assert limits.record(db, owner, checked_at, SESSION_RESET, T0) == SESSION_RESET
        # A later limit that ends sooner keeps the later reset.
        assert limits.record(db, owner, checked_at, T0 + timedelta(hours=1), T0) == SESSION_RESET
        db.commit()
    # A new credential saved meanwhile has no limit, and the old run's limit is not written on it.
    save_credential(factory, keyring, owner)
    assert _limited(factory, owner) == (None, None)
    with factory() as db:
        assert limits.record(db, owner, checked_at, SESSION_RESET, T0) is None
        db.commit()
    assert _limited(factory, owner) == (None, None)


def test_the_posting_reader_s_backlog_pauses_until_the_reset(
    factory: sessionmaker[Session], keyring: Keyring
) -> None:
    owner = _person(factory, keyring)
    with factory() as db:
        assert not reader.paused(db, owner, T0)
        db.execute(
            sa.update(ModelCredential)
            .where(ModelCredential.user_id == owner)
            .values(limited_until=SESSION_RESET)
        )
        db.commit()
        assert reader.paused(db, owner, SESSION_RESET - timedelta(seconds=1))
        assert not reader.paused(db, owner, SESSION_RESET)
