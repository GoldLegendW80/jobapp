"""Jobs J52: the career and culture reading rates every posting but a closed one, whatever its
status or criteria badge, and a search rates the postings it found before it ends (match.py
`_ratable`, `swept`, `SweepRater`; sweep.py `run_sweep`): which postings the backlog and a
search take, the reading served for a skipped and badged posting, the search's own rating with
the fake agent backend, a failed rating that leaves the search done, and the wake of Apply by
itself after the ratings."""

import secrets
import uuid
from datetime import date
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import failures, runs
from app.agents.crypto import Keyring
from app.agents.models import AgentRun, RunStatus
from app.agents.runner import RunContext
from app.apply import caps
from app.apply.caps_models import ApplySettings
from app.jobs import match, reader, scoring
from app.jobs.models import Job, JobEvent, JobEventKind, JobStatus, Sweep, SweepStatus
from tests.identity.api_helpers import Api
from tests.jobs import sweep_helpers as helpers
from tests.jobs.test_api import Signed, alice, seed
from tests.jobs.test_j38_match import (
    NOW,
    TEXT,
    add,
    given_ids,
    match_of,
    person,
    run_context,
    start,
)
from tests.jobs.test_reader import POSTING, VIE_URL

__all__ = ["alice", "run_context"]  # fixtures of other test files, used here by name


def stored_by_sweep(factory: sessionmaker[Session], user: uuid.UUID, *ids: uuid.UUID) -> uuid.UUID:
    """A running sweep of the person that stored `ids` (their `sweep` event)."""
    sweep_id = helpers.new_sweep(factory, user)
    with factory() as db, db.begin():
        for job_id in ids:
            db.add(
                JobEvent(
                    job_id=job_id,
                    user_id=user,
                    kind=JobEventKind.sweep,
                    data={"sweep_id": str(sweep_id)},
                )
            )
    return sweep_id


def finding(n: int) -> Any:
    return helpers.finding(
        f"Chargé de projets data {n} H/F",
        company=None,
        location="",
        url=f"{VIE_URL}{n}",
        text=f"{POSTING}Référence {n}",
    )


def jobs_match_runs(factory: sessionmaker[Session], user: uuid.UUID) -> list[AgentRun]:
    with factory() as db:
        found = list(
            db.scalars(
                sa.select(AgentRun).where(AgentRun.user_id == user, AgentRun.agent == match.NAME)
            )
        )
        for run in found:
            db.expunge(run)
        return found


# --- which postings ----------------------------------------------------------------------------


def test_a_skipped_and_a_badged_posting_are_rated_a_closed_one_and_one_under_the_floor_not(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    _, keyring = run_context
    user = person(factory, keyring, "j52")
    skipped = add(factory, user, found_on=date(2026, 11, 22), status=JobStatus.skipped, fit=94)
    language = add(factory, user, found_on=date(2026, 11, 21), outside_criteria=["language"])
    staged = add(factory, user, found_on=date(2026, 11, 20), status=JobStatus.staged, fit=50)
    closed = add(factory, user, status=JobStatus.closed, fit=94)
    under = add(factory, user, status=JobStatus.skipped, fit=49, outside_criteria=["language"])
    [run_id] = start(factory)
    assert given_ids(factory, run_id) == [skipped, language, staged]
    assert match_of(factory, closed) is None
    assert match_of(factory, under) is None


def test_a_search_takes_its_own_postings_whatever_their_fit_but_a_closed_or_unread_one(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    _, keyring = run_context
    user = person(factory, keyring, "j52-swept")
    low = add(factory, user, found_on=date(2026, 11, 22), fit=12, status=JobStatus.skipped)
    badged = add(factory, user, found_on=date(2026, 11, 21), outside_criteria=["older"])
    given_up = add(factory, user, found_on=date(2026, 11, 20), read_at=None, read_attempts=3)
    left = [
        add(factory, user, status=JobStatus.closed),
        add(factory, user, read_at=None, read_attempts=0),  # the backlog rates it once read
        add(factory, user, match={"text": reader._digest(TEXT), "career": 70, "culture": 60}),
    ]
    another = add(factory, user, found_on=date(2026, 11, 23))  # stored by no sweep
    sweep_id = stored_by_sweep(factory, user, low, badged, given_up, *left)
    with factory() as db:
        assert match.swept(db, user, sweep_id) == [low, badged, given_up]
        # The sweep's own run binds while that sweep runs; a backlog run does not.
        ids = [str(low)]
        mine = AgentRun(user_id=user, input={"job_ids": ids, "sweep_id": str(sweep_id)})
        assert match.bind_ratings(db, mine) is not None
        assert match.bind_ratings(db, AgentRun(user_id=user, input={"job_ids": ids})) is None
        assert another not in match.swept(db, user, sweep_id)


# --- served --------------------------------------------------------------------------------------


def test_a_rated_skipped_and_badged_posting_serves_its_blend_and_every_score(
    api: Api, factory: sessionmaker[Session], alice: Signed
) -> None:
    reading = {
        "career": 90,
        "culture": 60,
        "strengths": ["Moves you to a lead role"],
        "gaps": ["Asks for German"],
        "rated_at": NOW.isoformat(),
        "text": reader._digest(TEXT),
        "tried": reader._digest(TEXT),
        "attempts": 1,
    }
    [posting] = seed(
        factory,
        alice.id,
        [
            {
                "slug": "skipped-badged",
                "fit": 83,
                "status": JobStatus.skipped,
                "outside_criteria": ["language"],
                "posting_text": TEXT,
                "match": reading,
            }
        ],
    )
    body = api.get("/api/jobs", token=alice.token).json()
    [row] = [item for item in body["items"] if item["slug"] == "skipped-badged"]
    blend = scoring.blend(83, 90, 60)
    assert (row["fit"], row["match_career"], row["match_culture"], row["blend"]) == (
        83,
        90,
        60,
        blend,
    )
    detail = api.get(f"/api/jobs/{posting.id}", token=alice.token).json()
    assert (detail["fit"], detail["blend"]) == (83, blend)
    assert (detail["match"]["career"], detail["match"]["culture"]) == (90, 60)


# --- a search rates its own postings before it ends ----------------------------------------------


def test_a_search_rates_the_postings_it_found_before_it_ends(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    user = person(factory, keyring, "j52-sweep")
    helpers.set_profile(factory, user, helpers.search())
    sweep_id = helpers.new_sweep(factory, user)
    seen: list[SweepStatus | None] = []
    rater = match.SweepRater(lambda: rc)

    async def rating(plan: Any, stats: Any, deadline: float) -> None:
        with factory() as db:
            seen.append(db.scalar(sa.select(Sweep.status).where(Sweep.id == sweep_id)))
        await rater(plan, stats, deadline)

    row = helpers.run(
        factory, sweep_id, finding(1), reader=reader.SweepReader(lambda: rc), rater=rating
    )
    assert seen == [SweepStatus.running]  # rated while the search still ran
    assert row.status is SweepStatus.done
    assert row.stats["rating"] == {"rated": 1, "left": 0}
    [job] = helpers.jobs_of(factory, user)
    stored = match_of(factory, job.id) or {}
    assert (stored["career"], stored["culture"]) == (82, 64)
    assert stored["text"] == reader._digest(job.posting_text or "")
    assert "run" not in stored
    [run] = jobs_match_runs(factory, user)
    # A step of the search's own run in Activity, as its reading runs are.
    assert (run.workflow, run.workflow_run_id, run.workflow_trigger) == (
        "job_search",
        sweep_id,
        "search",
    )
    assert run.input["sweep_id"] == str(sweep_id)


def test_a_failed_rating_leaves_the_search_done_and_its_postings_to_the_backlog(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    user = person(factory, keyring, "j52-refused")
    helpers.set_profile(factory, user, helpers.search())
    sweep_id = helpers.new_sweep(factory, user)
    found = [finding(n) for n in range(match.BATCH_MAX + 1)]
    refused = match.SweepRater(lambda: rc, script="refused")
    row = helpers.run(factory, sweep_id, *found, reader=read_all(factory, user), rater=refused)
    assert row.status is SweepStatus.done
    assert row.stats["rating"] == {
        "rated": 0,
        "left": match.BATCH_MAX + 1,
        "skipped": "provider_failure",
    }
    [run] = jobs_match_runs(factory, user)  # no second batch after a provider failure
    assert (run.status, run.error) == (RunStatus.failed, failures.REFUSED)
    for job in helpers.jobs_of(factory, user):
        held = match_of(factory, job.id) or {}
        # Let go of, its attempt given back: the backlog rates it as new.
        assert "run" not in held
        assert "career" not in held
        assert held.get("attempts", 0) == 0


def read_all(factory: sessionmaker[Session], user: uuid.UUID) -> Any:
    """A reader hook that marks every posting of the person read, with no run."""

    async def hook(plan: Any, stats: Any, deadline: float) -> None:
        with factory() as db, db.begin():
            db.execute(sa.update(Job).where(Job.user_id == user).values(read_at=NOW))

    return hook


def test_a_rating_out_of_time_or_without_a_credential_leaves_the_search_done(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    late = person(factory, keyring, "j52-late")
    helpers.set_profile(factory, late, helpers.search())
    sweep_id = helpers.new_sweep(factory, late)
    cut = match.SweepRater(lambda: rc, rating_s=0.0)
    row = helpers.run(factory, sweep_id, finding(1), reader=read_all(factory, late), rater=cut)
    assert row.status is SweepStatus.done
    assert row.stats["rating"] == {"rated": 0, "left": 1}
    [cut_run] = jobs_match_runs(factory, late)  # made, then cut by the bound
    assert cut_run.status not in (RunStatus.queued, RunStatus.running)
    [job] = helpers.jobs_of(factory, late)
    held = match_of(factory, job.id) or {}
    # A run the bound cut let go of the posting and gave its attempt back.
    assert "run" not in held
    assert held.get("attempts", 0) == 0
    keyless = person(factory, None, "j52-keyless")
    helpers.set_profile(factory, keyless, helpers.search())
    sweep_id = helpers.new_sweep(factory, keyless)
    rater = match.SweepRater(lambda: rc)
    row = helpers.run(factory, sweep_id, finding(2), reader=read_all(factory, keyless), rater=rater)
    assert row.status is SweepStatus.done
    assert row.stats["rating"] == {"rated": 0, "left": 1, "skipped": "no_credential"}
    assert jobs_match_runs(factory, keyless) == []


def test_a_rating_that_raises_never_fails_the_search(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    _, keyring = run_context
    user = person(factory, keyring, "j52-raises")
    helpers.set_profile(factory, user, helpers.search())
    sweep_id = helpers.new_sweep(factory, user)

    async def broken(plan: Any, stats: Any, deadline: float) -> None:
        raise RuntimeError("boom")

    row = helpers.run(factory, sweep_id, finding(1), rater=broken)
    assert row.status is SweepStatus.done
    assert len(helpers.jobs_of(factory, user)) == 1


def test_the_end_wakes_apply_by_itself_after_the_ratings(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    _, keyring = run_context
    user = person(factory, keyring, f"j52-wake-{secrets.token_hex(2)}")
    helpers.set_profile(factory, user, helpers.search())
    with factory() as db:
        caps.save_settings(db, user, NOW, paused=None, min_fit=None, score_apply=True)
        # Turning it on woke the person: cleared, so only the search's end wakes them here.
        db.execute(
            sa.update(ApplySettings).where(ApplySettings.user_id == user).values(score_due_at=None)
        )
        db.commit()

    def due() -> Any:
        with factory() as db:
            return db.scalar(
                sa.select(ApplySettings.score_due_at).where(ApplySettings.user_id == user)
            )

    sweep_id = helpers.new_sweep(factory, user)
    during: list[Any] = []

    async def rating(plan: Any, stats: Any, deadline: float) -> None:
        during.append(due())

    row = helpers.run(factory, sweep_id, finding(1), rater=rating)
    assert during == [None]  # not woken before the ratings were made
    assert row.status is SweepStatus.done
    assert due() is not None


def test_a_paused_rating_starts_no_run_and_leaves_the_search_done(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    user = person(factory, keyring, "j52-paused")
    helpers.set_profile(factory, user, helpers.search())
    with factory() as db:
        earlier = runs.create_run(
            db, user, match.NAME, None, {"job_ids": [str(uuid.uuid4())]}, match.MODEL, NOW
        )
        assert runs.fail_queued(db, earlier.id, failures.REFUSED, NOW)
        db.commit()
    sweep_id = helpers.new_sweep(factory, user)
    rater = match.SweepRater(lambda: rc)
    row = helpers.run(factory, sweep_id, finding(1), reader=read_all(factory, user), rater=rater)
    assert row.status is SweepStatus.done
    assert row.stats["rating"] == {"rated": 0, "left": 1, "skipped": "provider_failure"}
    assert [run.id for run in jobs_match_runs(factory, user)] == [earlier.id]
