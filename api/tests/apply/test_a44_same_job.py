"""No second application to the same job (apply A44, issue #985). The keys' accept and refuse
table (pure), then on a real Postgres: a Like, in Full auto and Review first, refuses another
posting of a job applied to or under way (`same_job`, or the Like's `same_role_live` for one under
way), and a click of the person (the Apply button, its Review first, Apply myself) is warned in
one sentence and goes on. Every account is `e2e-*@example.org`; the employers are invented."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import guardrails, likes, same_job, service
from app.apply.caps_models import ApplySettings, LikeMode
from app.apply.models import Application, Mode, State
from app.jobs.models import Job
from tests.apply.conftest import AT, Person
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import api_app, applications, form, like, posting, refused, stub
from tests.apply.test_a28_same_company import created
from tests.apply.test_apply_bulk import Signed

__all__ = ["api_app", "stub"]

SENTENCE = "You already applied, or are applying, to this job through another posting."
DASHES = ("—", "–", " - ")

# --- the keys -------------------------------------------------------------------------------------

BASE = ("United Media", "Data Engineer", "Paris, France")

SAME = [
    ("Unitedmedia", "Data Engineer", "Paris, France"),
    ("UNITED MEDIA", "data engineer", "Paris, France"),
    ("united media", "Data Engineer", "Lyon"),
    ("United-Media", "Data Engineer", "Paris, France"),
    ("United.Media", "Data Engineer", "Paris, France"),
    ("United Media SAS", "Data Engineer", "Paris, France"),
    ("Unitedmedia Inc.", "Data Engineer", "Paris, France"),
    ("  United   Media ", "  Data   Engineer ", "Paris, France"),
    ("United Media", "Data Engineer (H/F)", "Paris, France"),
    ("United Media", "Data Engineer (m/w/d)", "Paris, France"),
    ("United Media", "Data-Engineer", "Paris, France"),
    ("United Media", "DataEngineer", "Paris, France"),
    ("United Media", "Data Engineer.", "Paris, France"),
    ("United Media", "Data / Engineer", "Paris, France"),
    ("Ünited Média", "Dâta Engïneer", "Paris, France"),
    ("United Media", "Data Engineer", ""),
    ("United Media", "Data Engineer", "Remote"),
    # J25's key, in the same place: "Group" is one of its generic words.
    ("United Media Group", "Data Engineer", "Paris, France"),
]

NOT_SAME = [
    ("United Media", "Senior Data Engineer", "Paris, France"),
    ("United Media", "Data Engineer II", "Paris, France"),
    ("United Media", "Data Engineer Intern", "Paris, France"),
    ("United Media", "Data Engineers", "Paris, France"),
    ("United Media", "Data Analyst", "Paris, France"),
    ("United Media", "Engineer Data", "Paris, France"),
    ("United Media", "Ingénieur Données", "Paris, France"),
    ("United Media", "Data Engineer 2", "Paris, France"),
    ("United Medias", "Data Engineer", "Paris, France"),
    ("United Medial", "Data Engineer", "Paris, France"),
    ("Media United", "Data Engineer", "Paris, France"),
    ("Other Media", "Data Engineer", "Paris, France"),
    ("United", "Data Engineer", "Paris, France"),
    ("United Media Group", "Data Engineer", "Lyon"),
    ("", "Data Engineer", "Paris, France"),
    ("Employer not stated", "Data Engineer", "Paris, France"),
    ("United Media", "", "Paris, France"),
    ("United Media", "...", "Paris, France"),
]


def same(a: tuple[str, str, str], b: tuple[str, str, str]) -> bool:
    return bool(same_job.keys(*a) & same_job.keys(*b))


@pytest.mark.parametrize("other", SAME)
def test_the_same_job_whatever_its_spelling(other: tuple[str, str, str]) -> None:
    assert same(BASE, other)
    assert same(other, BASE)


@pytest.mark.parametrize("other", NOT_SAME)
def test_another_job_is_not_the_same(other: tuple[str, str, str]) -> None:
    assert not same(BASE, other)
    assert not same(other, BASE)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # J25's key: the employer without its generic words, the cleaned title, the same place.
        (
            ("LHH Recruitment Solutions", "Data Scientist H/F", "Saint-Denis (974)"),
            ("LHH", "Data scientist", "Saint-Denis, La Réunion"),
        ),
        (
            ("Example Robotics Group", "Data Engineer (CDI)", "Lyon"),
            ("Example Robotics", "Data Engineer", "Lyon"),
        ),
    ],
)
def test_j25s_key_links_one_job_of_two_boards(
    first: tuple[str, str, str], second: tuple[str, str, str]
) -> None:
    assert same_job.name_key(first[0], first[1]) != same_job.name_key(second[0], second[1])
    assert same(first, second)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # J25 needs the same place; the name key needs the same employer.
        (
            ("LHH Recruitment Solutions", "Data Scientist", "Saint-Denis (974)"),
            ("LHH", "Data scientist", "Lyon"),
        ),
        # Two postings whose employer is not stated are never one job.
        (("Employer not stated", "Data Engineer", "Lyon"), ("", "Data Engineer", "Lyon")),
        (("", "Data Engineer", "Lyon"), ("", "Data Engineer", "Lyon")),
    ],
)
def test_without_a_shared_key_two_postings_are_two_jobs(
    first: tuple[str, str, str], second: tuple[str, str, str]
) -> None:
    assert not same(first, second)


def test_the_sentences_have_no_dash() -> None:
    for line in (guardrails.SENTENCES["same_job"], guardrails.WARNINGS["same_job"]):
        assert line == SENTENCE
        assert not any(dash in line for dash in DASHES)


# --- the start, on a real Postgres ---------------------------------------------------------------


def _set(db: Session, application_id: uuid.UUID, **values: Any) -> None:
    db.execute(sa.update(Application).where(Application.id == application_id).values(**values))
    db.commit()


def _first(db: Session, person: Person, stub: str, **kw: Any) -> uuid.UUID:
    """The person's first application, on "United Media" (One click Apply's start)."""
    job = posting(db, person.user_id, form(stub), company="United Media", title="Data Engineer")
    started = service.start(
        db, person.user_id, job, Mode.direct, False, now=AT, warn_same_job=True, **kw
    )
    return started.application.id


def _second(db: Session, person: Person, stub: str, **kw: Any) -> uuid.UUID:
    return posting(
        db,
        person.user_id,
        form(stub),
        company=kw.pop("company", "Unitedmedia"),
        title=kw.pop("title", "Data Engineer"),
        **kw,
    )


def _full_auto(db: Session, person: Person) -> None:
    db.add(
        ApplySettings(
            user_id=person.user_id,
            mode_after_like=LikeMode.full_auto,
            full_auto_since=AT - timedelta(days=1),
            updated_at=AT,
        )
    )
    db.commit()


@pytest.mark.parametrize(
    ("state", "sent_days_ago"),
    [
        (State.submitted, 0),
        (State.submitted, 180),
        (State.submit_unknown, 3),
    ],
)
def test_a_like_skips_a_job_already_sent_under_another_spelling(
    db: Session, person_a: Person, stub: str, state: State, sent_days_ago: int
) -> None:
    first = _first(db, person_a, stub)
    _set(db, first, state=state, submitted_at=AT - timedelta(days=sent_days_ago))
    error = refused(db, person_a, _second(db, person_a, stub))
    assert (error.refusal.code, error.refusal.application_id) == ("same_job", first)
    assert error.refusal.sentence == SENTENCE
    assert likes.sentence("same_job") == SENTENCE
    assert [a.id for a in applications(db, person_a.user_id)] == [first]


def test_full_auto_skips_it_too(db: Session, person_a: Person, stub: str) -> None:
    _full_auto(db, person_a)
    first = _first(db, person_a, stub)
    _set(db, first, state=State.submitted, submitted_at=AT)
    second = _second(db, person_a, stub)
    with pytest.raises(service.RefusedError) as caught:
        service.start(db, person_a.user_id, second, Mode.full_auto, False, now=AT, stub_base=stub)
    db.rollback()
    assert caught.value.refusal.code == "same_job"
    assert refused(db, person_a, second).refusal.code == "same_job"
    assert [a.id for a in applications(db, person_a.user_id)] == [first]


@pytest.mark.parametrize(
    "state",
    [
        State.queued,
        State.filling,
        State.needs_person,
        State.ready,
        State.approved,
        State.held,
        State.submitting,
    ],
)
def test_a_like_skips_a_job_under_way_under_another_spelling(
    db: Session, person_a: Person, stub: str, state: State
) -> None:
    first = _first(db, person_a, stub)
    _set(db, first, state=state)
    error = refused(db, person_a, _second(db, person_a, stub))
    # The Like's own refusal of one under way, read with A44's keys (`same_job.role_keys`).
    assert (error.refusal.code, error.refusal.application_id) == ("same_role_live", first)
    assert [a.id for a in applications(db, person_a.user_id)] == [first]


@pytest.mark.parametrize(
    ("state", "sent_days_ago", "dry_run"),
    [
        (State.failed, None, False),
        (State.cancelled, None, False),
        (State.blocked, None, False),
        (State.posting_closed, None, False),
        (State.submitted, 181, False),
    ],
)
def test_an_ended_old_or_rehearsed_application_holds_nothing(
    db: Session,
    person_a: Person,
    stub: str,
    state: State,
    sent_days_ago: int | None,
    dry_run: bool,
) -> None:
    first = _first(db, person_a, stub)
    sent = AT - timedelta(days=sent_days_ago) if sent_days_ago is not None else None
    _set(db, first, state=state, submitted_at=sent, dry_run=dry_run)
    liked = like(db, person_a, _second(db, person_a, stub))
    assert liked.application.state is State.queued


def test_a_rehearsal_is_never_the_same_job(db: Session, person_a: Person, stub: str) -> None:
    first = _first(db, person_a, stub)
    _set(db, first, dry_run=True)
    second = db.get_one(Job, _second(db, person_a, stub))
    assert same_job.other(db, person_a.user_id, second, AT) is None
    _set(db, first, dry_run=False)
    assert same_job.other(db, person_a.user_id, second, AT) == first


def test_another_job_at_the_same_employer_is_liked(
    db: Session, person_a: Person, stub: str
) -> None:
    first = _first(db, person_a, stub)
    _set(db, first, state=State.submitted, submitted_at=AT)
    liked = like(db, person_a, _second(db, person_a, stub, title="Senior Data Engineer"))
    assert liked.application.state is State.queued


def test_j25s_key_skips_one_job_found_on_two_boards(
    db: Session, person_a: Person, stub: str
) -> None:
    job = posting(
        db,
        person_a.user_id,
        form(stub),
        company="LHH Recruitment Solutions",
        title="Data Scientist H/F",
    )
    other = posting(db, person_a.user_id, form(stub), company="LHH", title="Data scientist")
    db.execute(
        sa.text("UPDATE jobs SET location = :l WHERE id = :i"),
        [
            {"l": "Saint-Denis (974)", "i": job},
            {"l": "Saint-Denis, La Réunion", "i": other},
        ],
    )
    db.commit()
    first = service.start(db, person_a.user_id, job, Mode.direct, False, now=AT).application.id
    _set(db, first, state=State.submitted, submitted_at=AT)
    assert refused(db, person_a, other).refusal.code == "same_job"


def _click(signed: Signed, posting_id: uuid.UUID, mode: str = "apply") -> dict[str, Any]:
    answer = signed.api.post(
        f"/api/postings/{posting_id}/applications", token=signed.token, json={"mode": mode}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def _warned(answer: dict[str, Any]) -> list[str]:
    return [w["sentence"] for w in answer["warnings"] if w["code"] == "same_job"]


@pytest.mark.parametrize("sent", [False, True])
def test_the_apply_button_warns_and_goes_on(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
    sent: bool,
) -> None:
    _password(factory, person_a)
    first = _first(db, person_a, stub)
    if sent:
        _set(db, first, state=State.submitted, submitted_at=AT)
    second = _second(db, person_a, stub)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = _click(Signed(client, person_a), second)
    # One click Apply, queued: nothing to confirm, the click is still the approval.
    assert (answer["mode"], answer["state"]) == ("direct", "queued")
    assert _warned(answer) == [SENTENCE]
    event = created(db, answer["id"])
    assert "same_job" in event["warnings"]
    assert event["same_job"] == str(first)
    assert len(applications(db, person_a.user_id)) == 2


def test_review_first_from_the_apply_button_warns_and_goes_on(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    db.add(ApplySettings(user_id=person_a.user_id, review_before_send=True, updated_at=AT))
    db.commit()
    _first(db, person_a, stub)
    second = _second(db, person_a, stub)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = _click(Signed(client, person_a), second)
    assert (answer["mode"], answer["state"]) == ("review", "queued")
    assert _warned(answer) == [SENTENCE]


@pytest.mark.parametrize("mode", ["review", "manual"])
def test_the_routes_other_starts_warn_too(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
    mode: str,
) -> None:
    _password(factory, person_a)
    _first(db, person_a, stub)
    second = _second(db, person_a, stub)
    with TestClient(api_app, follow_redirects=False) as client:
        answer = _click(Signed(client, person_a), second, mode)
    assert answer["mode"] == mode
    assert _warned(answer) == [SENTENCE]


def test_a_click_on_another_job_says_nothing_of_it(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    _first(db, person_a, stub)
    second = _second(db, person_a, stub, title="Data Analyst")
    with TestClient(api_app, follow_redirects=False) as client:
        answer = _click(Signed(client, person_a), second)
    assert _warned(answer) == []
    assert "same_job" not in created(db, answer["id"])


def test_one_selection_of_two_spellings_applies_once(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    one = _second(db, person_a, stub, company="United Media")
    two = _second(db, person_a, stub)
    with TestClient(api_app, follow_redirects=False) as client:
        shown = Signed(client, person_a).preview(one, two)
    assert [item["posting_id"] for item in shown["items"]] == [str(one)]
    assert [(o["posting_id"], o["code"]) for o in shown["left_out"]] == [
        (str(two), "same_role_live")
    ]
