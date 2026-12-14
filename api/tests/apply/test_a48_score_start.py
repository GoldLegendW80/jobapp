"""Apply by itself from a combined score (apply A48, issue #1021), on a real Postgres, A5's fill on
A4's modelled Ashby form and A6's fake submit form, each step on an injected clock: the setting
off by default, which postings qualify, the trigger after a search and after a rating, once per
posting, the documents before the application, and Full auto's decision and click with the
score's own authorisation. No browser, no model, no company."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, caps, full_auto, score_start
from app.apply.caps_models import ApplySettings, LikeMode, ScoreStart
from app.apply.models import Application, AuthorisationKind, Mode, State
from app.documents.models import DocumentGeneration, GenerationTrigger
from app.jobs import match, reader, scoring, sweep
from app.jobs.models import Job, JobStatus
from tests.apply.a5_support import FakeAgent
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import WHY, application, events, fill, located, run_ashby, services
from tests.apply.test_a6_gate import stub
from tests.apply.test_a13_full_auto import WHY_TEXT, answered, authorisations, job, reviewed
from tests.apply.test_start import rules

__all__ = ["stub"]

HOUR = timedelta(hours=1)
RATED = {"career": 95, "culture": 95, "strengths": [], "gaps": [], "rated_at": AT.isoformat()}
SCORE = scoring.blend(90, 95, 95)


def turn_on(db: Session, person: Person, threshold: int | None = None, **values: Any) -> None:
    """The setting on since an hour before AT, Full auto after a Like left off."""
    caps.save_settings(
        db,
        person.user_id,
        AT - HOUR,
        paused=None,
        min_fit=None,
        score_apply=True,
        score_apply_from=threshold,
    )
    if values:
        db.execute(
            sa.update(ApplySettings).where(ApplySettings.user_id == person.user_id).values(**values)
        )
    db.commit()


def rate(db: Session, posting_id: uuid.UUID, fit: int = 90, match_: Any = RATED) -> None:
    db.execute(sa.update(Job).where(Job.id == posting_id).values(fit=fit, match=match_))
    db.commit()


def wake(db: Session, person: Person) -> None:
    score_start.wake(db, person.user_id, AT)
    db.commit()


def tick(factory: sessionmaker[Session], stub: str, most: int = score_start.TICK_MAX) -> int:
    return score_start.tick(factory, AT, most, stub_base=stub)


def applications(db: Session, person: Person) -> list[Application]:
    db.expire_all()
    return list(db.scalars(sa.select(Application).where(Application.user_id == person.user_id)))


def due(db: Session, person: Person) -> Any:
    db.expire_all()
    return db.scalar(
        sa.select(ApplySettings.score_due_at).where(ApplySettings.user_id == person.user_id)
    )


def marker(db: Session, person: Person, posting_id: uuid.UUID) -> ScoreStart | None:
    db.expire_all()
    return db.get(ScoreStart, (person.user_id, posting_id))


def bare_posting(db: Session, person: Person, title: str) -> uuid.UUID:
    """A second posting of the person, with no document, rated at SCORE."""
    found = db.execute(
        sa.text(
            "INSERT INTO jobs (user_id, slug, company, title, url, posting_text, location) "
            "VALUES (:u, :s, 'Example Logistics', :t, :url, 'Build agents.', 'Paris, France') "
            "RETURNING id"
        ),
        {
            "u": person.user_id,
            "s": f"example-logistics-{uuid.uuid4().hex[:8]}",
            "t": title,
            "url": f"https://jobs.ashbyhq.com/example-logistics/{uuid.uuid4()}",
        },
    ).scalar_one()
    db.commit()
    rate(db, found)
    return found


# --- the setting ---------------------------------------------------------------------------------


def test_the_setting_is_off_by_default_and_a_wake_marks_nobody(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    values = caps.settings_of(db, person_a.user_id)
    assert (values.score_apply_since, values.score_apply_from) == (None, 90)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert due(db, person_a) is None
    assert tick(factory, stub) == 0
    assert applications(db, person_a) == []


def test_turning_it_on_records_the_time_once_and_off_clears_it(
    db: Session, person_a: Person
) -> None:
    turn_on(db, person_a)
    caps.save_settings(
        db, person_a.user_id, AT, paused=None, min_fit=None, score_apply=True, score_apply_from=80
    )
    db.commit()
    values = caps.settings_of(db, person_a.user_id)
    assert (values.score_apply_since, values.score_apply_from) == (AT - HOUR, 80)
    caps.save_settings(db, person_a.user_id, AT, paused=None, min_fit=None, score_apply=False)
    db.commit()
    values = caps.settings_of(db, person_a.user_id)
    assert (values.score_apply_since, values.score_apply_from) == (None, 80)


# --- which postings ------------------------------------------------------------------------------


def test_an_unrated_posting_waits_for_its_rating_whatever_its_keyword_fit(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    rate(db, person_a.posting_id, fit=100, match_=None)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    assert applications(db, person_a) == []
    assert marker(db, person_a, person_a.posting_id) is None


def test_below_the_threshold_starts_nothing_and_at_it_starts(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a, threshold=SCORE + 1)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    turn_on_from(db, person_a, SCORE)
    wake(db, person_a)
    assert tick(factory, stub) == 1
    [found] = applications(db, person_a)
    assert (found.mode, found.state, found.posting_id) == (
        Mode.full_auto,
        State.queued,
        person_a.posting_id,
    )


def turn_on_from(db: Session, person: Person, threshold: int) -> None:
    db.execute(
        sa.update(ApplySettings)
        .where(ApplySettings.user_id == person.user_id)
        .values(score_apply_from=threshold)
    )
    db.commit()


def test_a_passed_an_applied_or_an_outside_criteria_posting_never_starts(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    passed = bare_posting(db, person_a, "Agent Engineer")
    outside = bare_posting(db, person_a, "Robotics Engineer")
    applied = bare_posting(db, person_a, "Platform Engineer")
    db.execute(sa.update(Job).where(Job.id == passed).values(status=JobStatus.skipped))
    db.execute(sa.update(Job).where(Job.id == outside).values(outside_criteria=["location"]))
    db.execute(sa.update(Job).where(Job.id == applied).values(status=JobStatus.applied))
    db.commit()
    assert score_start.eligible(db, person_a.user_id, 0) == []
    for posting_id in (passed, outside, applied):
        assert score_start.start_one(db, person_a.user_id, posting_id, AT, stub) in (
            "passed",
            "not_open",
        )
    assert applications(db, person_a) == []


def test_the_pause_starts_nothing_and_keeps_the_person_due(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a, paused=True)
    rate(db, person_a.posting_id)
    wake(db, person_a)
    assert tick(factory, stub) == 0
    assert due(db, person_a) == AT
    assert applications(db, person_a) == []


# --- the trigger ---------------------------------------------------------------------------------


def test_a_stored_rating_wakes_the_person_and_the_tick_starts_it(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    rate(db, person_a.posting_id, match_=None)
    text = db.scalar(sa.select(Job.posting_text).where(Job.id == person_a.posting_id)) or ""
    row = match.Row.model_validate(
        {
            "index": 0,
            "career": 95,
            "culture": 95,
            "strengths": ["Builds agents"],
            "gaps": ["No robotics"],
            "permit": None,
        }
    )
    why = match._store(
        factory, person_a.user_id, person_a.posting_id, reader._digest(text), row, [], [], AT
    )
    assert why is None
    assert due(db, person_a) == AT
    assert tick(factory, stub) == 1
    assert due(db, person_a) is None


def test_a_search_that_ends_wakes_the_person(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    sweep_id = db.execute(
        sa.text(
            "INSERT INTO sweeps (user_id, status, trigger, started_at) "
            "VALUES (:u, 'running', 'manual', :at) RETURNING id"
        ),
        {"u": person_a.user_id, "at": AT},
    ).scalar_one()
    db.commit()
    sweep.finish_done(factory, sweep_id, sweep.Stats(), AT)
    assert due(db, person_a) == AT


def test_each_posting_starts_once_across_ticks_and_wakes(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    rate(db, person_a.posting_id)
    for _ in range(3):
        wake(db, person_a)
        tick(factory, stub)
    [found] = applications(db, person_a)
    row = marker(db, person_a, person_a.posting_id)
    assert row is not None
    assert (row.outcome, row.application_id, row.score, row.threshold) == (
        score_start.STARTED,
        found.id,
        SCORE,
        90,
    )
    # A worker that died before clearing the wake: the next tick finds nothing left to start.
    assert score_start.start_one(db, person_a.user_id, person_a.posting_id, AT, stub) == "applied"
    assert len(applications(db, person_a)) == 1


def test_a_guard_that_lets_it_pass_by_is_looked_at_again_only_when_the_score_changes(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    rate(db, person_a.posting_id)
    db.execute(
        sa.update(Job)
        .where(Job.id == person_a.posting_id)
        .values(posting_text="Example Robotics builds weapons. You will build agents.")
    )
    db.commit()
    rules(db, person_a.user_id, "No weapons roles: weapons")
    wake(db, person_a)
    assert tick(factory, stub) == 0
    row = marker(db, person_a, person_a.posting_id)
    assert row is not None
    assert row.outcome == "never_apply_text"
    assert score_start.eligible(db, person_a.user_id, 90) == []
    rate(db, person_a.posting_id, match_={**RATED, "career": 100})
    [pick] = score_start.eligible(db, person_a.user_id, 90)
    assert pick.score == scoring.blend(90, 100, 95)


def test_at_most_the_tick_s_count_starts_and_the_rest_waits_for_the_next(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    rate(db, person_a.posting_id)
    bare_posting(db, person_a, "Agent Engineer")
    wake(db, person_a)
    assert tick(factory, stub, most=1) == 1
    assert due(db, person_a) == AT
    assert tick(factory, stub, most=1) == 1
    assert due(db, person_a) is None
    assert len(applications(db, person_a)) == 2


# --- documents, then Full auto -------------------------------------------------------------------


def test_the_missing_documents_are_asked_as_a_click_asks_them_before_the_application(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    posting_id = bare_posting(db, person_a, "Agent Engineer")
    assert score_start.start_one(db, person_a.user_id, posting_id, AT, stub) == "started"
    [found] = applications(db, person_a)
    [started] = [e for e in events(db, found.id) if e.kind == score_start.EVENT]
    assert started.data["documents"] == ["cv", "letter"]
    assert (started.data["score"], started.data["threshold"]) == (SCORE, 90)
    triggers = db.scalars(
        sa.select(DocumentGeneration.trigger).where(DocumentGeneration.user_id == person_a.user_id)
    ).all()
    assert triggers
    assert set(triggers) == {GenerationTrigger.click}
    assert applier.origin(db, found) == "score"
    assert score_start.reason_of(db, found) == (
        f"Applied by itself: combined score {SCORE}, your threshold 90"
    )


def filled(db: Session, factory: sessionmaker[Session], person: Person, stub: str) -> uuid.UUID:
    located(db, person)
    rate(db, person.posting_id)
    assert score_start.start_one(db, person.user_id, person.posting_id, AT, stub) == "started"
    [found] = applications(db, person)
    agent = FakeAgent(lambda q: (WHY_TEXT, "motivation") if q.label == WHY else ("leave", ""))
    assert fill(services(factory, run_ashby(), None, agent, stub_base=stub), found.id) == "ready"
    answered(db, found.id)
    return found.id


def test_the_score_is_the_approval_end_to_end_on_the_fake_form_with_full_auto_off(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a, mode_after_like=LikeMode.review)
    app_id = filled(db, factory, person_a, stub)
    assert job(factory, stub, app_id, AT + HOUR)[0] == "held"
    [row] = authorisations(db, app_id)
    assert row.kind is AuthorisationKind.full_auto_score
    written, form = job(factory, stub, app_id, AT + HOUR)
    assert written == "submitted"
    assert [c["what"] for c in form.gate_clicks] == ["submit"]


def test_a_score_below_the_threshold_at_the_decision_goes_to_the_review_queue(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    app_id = filled(db, factory, person_a, stub)
    turn_on_from(db, person_a, SCORE + 1)
    assert job(factory, stub, app_id, AT + HOUR)[0] == "score_below"
    reviewed(db, app_id, "score_below")
    assert authorisations(db, app_id) == []


def test_the_setting_turned_off_before_the_decision_sends_it_to_the_review_queue(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    app_id = filled(db, factory, person_a, stub)
    caps.save_settings(db, person_a.user_id, AT, paused=None, min_fit=None, score_apply=False)
    db.commit()
    assert job(factory, stub, app_id, AT + HOUR)[0] == "score_apply_off"
    reviewed(db, app_id, "score_apply_off")


def test_an_e_mail_application_started_by_a_score_waits_for_the_person(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    turn_on(db, person_a)
    app_id = filled(db, factory, person_a, stub)
    db.execute(sa.update(Application).where(Application.id == app_id).values(ats="email"))
    db.commit()
    found = application(db, app_id)
    posting = db.get(Job, found.posting_id)
    assert posting is not None
    assert full_auto.checks(db, found, posting, AT) == "score_email"
