"""A second application to the same company is said, never refused (apply A28, issue #906; the
owner's decision of 2026-11-01 stands: an explicit Apply click is never refused for the company).
On a real Postgres through the routes: the second click's answer, the queue's cards and the bulk
Apply preview name the person's other applications to the same company, as Full auto's rule
recognises it (`caps.company_names`, `caps.same_company`), and nothing is held or asked. Every
account is `e2e-*@example.org`; the employers are invented, on the fake Ashby form."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import caps, same_company, service
from app.apply.caps_models import ApplySettings
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.jobs.sweep import UNKNOWN_EMPLOYER
from tests.apply.conftest import AT, Person
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import api_app, posting, stub
from tests.apply.test_apply_bulk import Signed

__all__ = ["api_app", "stub"]

ENGINEER = "Robotics Engineer"
INGENIEUR = "Ingénieur Robotique"
DASHES = ("—", "–", " - ")


def board(stub: str, org: str) -> str:
    """A form of the fake Ashby under its own organisation, so only the company names match."""
    return f"{stub}/ashby/{org}/{uuid.uuid4()}/application"


def click(signed: Signed, posting_id: uuid.UUID) -> dict[str, Any]:
    """The click on Apply on the job page."""
    answer = signed.api.post(
        f"/api/postings/{posting_id}/applications", token=signed.token, json={"mode": "apply"}
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def said(answer: dict[str, Any]) -> list[str]:
    return [w["sentence"] for w in answer["warnings"] if w["code"] == "same_company"]


def cards(signed: Signed) -> dict[str, list[str]]:
    queue = signed.api.get("/api/apply/queue", token=signed.token).json()
    return {item["title"]: item["same_company"] for item in queue["items"]}


def created(db: Session, application_id: str) -> dict[str, Any]:
    db.expire_all()
    return db.scalars(
        sa.select(ApplicationEvent.data).where(
            ApplicationEvent.application_id == uuid.UUID(application_id),
            ApplicationEvent.kind == "created",
        )
    ).one()


def sent(db: Session, application_id: str, at: datetime) -> None:
    db.execute(
        sa.update(Application)
        .where(Application.id == uuid.UUID(application_id))
        .values(state=State.submitted, submitted_at=at)
    )
    db.commit()


def no_dash(lines: list[str]) -> None:
    assert not [line for line in lines if any(dash in line for dash in DASHES)], lines


# --- the click, the queue and the preview --------------------------------------------------------


def test_the_second_click_and_the_queue_name_the_first_and_nothing_is_held(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    first = posting(db, user, board(stub, "board-one"), title=ENGINEER)
    second = posting(
        db, user, board(stub, "board-two"), title=INGENIEUR, company="Example Robotics SA"
    )
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        one = click(signed, first)
        assert said(one) == []
        two = click(signed, second)
        # Started as any click: One click Apply, queued, nothing to confirm.
        assert (two["mode"], two["state"]) == ("direct", "queued")
        assert said(two) == ["You also apply to Example Robotics with Robotics Engineer."]
        assert created(db, two["id"])["warnings"] == ["same_company"]
        assert created(db, two["id"])["same_company"] == [one["id"]]
        assert "same_company" not in created(db, one["id"])
        assert cards(signed) == {
            ENGINEER: ["You also apply to Example Robotics SA with Ingénieur Robotique."],
            INGENIEUR: ["You also apply to Example Robotics with Robotics Engineer."],
        }
    no_dash(said(two))
    # Once the first is sent, the second click is still never held back for the company, where
    # Full auto's own rule, unchanged, refuses a Like at the same company.
    sent(db, one["id"], AT - timedelta(days=1))
    assert caps.check(db, db.get_one(Application, uuid.UUID(two["id"])), AT) is None
    third = posting(db, user, board(stub, "board-three"), company="Example Robotics Inc.")
    liked = service.start(db, user, third, Mode.full_auto, False, now=AT, stub_base=stub)
    assert caps.check(db, liked.application, AT) == "full_auto_company"


def test_the_bulk_preview_says_both_before_anything_starts(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    first = posting(db, user, board(stub, "board-one"), title=ENGINEER)
    second = posting(
        db, user, board(stub, "board-two"), title=INGENIEUR, company="EXAMPLE ROBOTICS S.A."
    )
    other = posting(db, user, board(stub, "board-three"), title="ML Engineer", company="Northwind")
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        shown = signed.preview(first, second, other)
        assert db.scalar(sa.select(sa.func.count()).select_from(Application)) == 0
        items = {item["title"]: item["same_company"] for item in shown["items"]}
        assert items == {
            ENGINEER: ["You also apply to EXAMPLE ROBOTICS S.A. with Ingénieur Robotique."],
            INGENIEUR: ["You also apply to Example Robotics with Robotics Engineer."],
            "ML Engineer": [],
        }
        # Said, never left out: the click starts all three.
        assert shown["left_out"] == []
        started = signed.start(shown).json()
        assert started["started"] == 3
        assert cards(signed)[INGENIEUR] == [
            "You also apply to Example Robotics with Robotics Engineer."
        ]


def test_the_preview_names_an_open_application_and_a_sent_one_once(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    applied = posting(db, user, board(stub, "board-one"), title="Data Engineer")
    open_ = posting(db, user, board(stub, "board-two"), title="ML Engineer", company="Example")
    new = posting(
        db, user, board(stub, "board-three"), title=ENGINEER, company="Example Robotics SA"
    )
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        done = click(signed, applied)
        click(signed, open_)
        sent(db, done["id"], AT - timedelta(days=3))
        shown = signed.preview(new)
    item = shown["items"][0]
    # "Example" and "Example Robotics SA": one company for Full auto, so for these sentences too.
    assert item["same_company"][0] == "You also apply to Example with ML Engineer."
    assert item["same_company"][1:] == [
        "You applied to Example Robotics on 11 October 2026: Data Engineer."
    ]


def test_a_sent_application_the_postings_own_notice_tells_is_not_said_twice(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    applied = posting(db, user, board(stub, "board-one"), title="Data Engineer")
    new = posting(db, user, board(stub, "board-two"), title=ENGINEER, company="Example Robotics SA")
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        done = click(signed, applied)
        sent(db, done["id"], AT - timedelta(days=3))
        db.execute(
            sa.text("UPDATE jobs SET status = 'applied', applied_on = :d WHERE id = :j"),
            {"d": (AT - timedelta(days=3)).date(), "j": applied},
        )
        db.commit()
        shown = signed.preview(new)
        answer = click(signed, new)
    item = shown["items"][0]
    assert [n["job_id"] for n in item["notices"] if n["code"] == "applied_before"] == [str(applied)]
    assert item["same_company"] == []
    # The click's answer has no such notice beside it: it says it.
    assert said(answer) == ["You applied to Example Robotics on 11 October 2026: Data Engineer."]


# --- what is named ------------------------------------------------------------------------------


@pytest.mark.parametrize("unstated", [UNKNOWN_EMPLOYER, "", "  ", "employer NOT stated"])
def test_a_company_not_stated_says_nothing_and_is_named_by_none(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
    unstated: str,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    # One organisation for all three: only the stated name could make them one company.
    stated = posting(db, user, board(stub, "example-robotics"), title=ENGINEER)
    blank = posting(db, user, board(stub, "example-robotics"), title=INGENIEUR, company=unstated)
    blank_too = posting(db, user, board(stub, "example-robotics"), title="ML", company=unstated)
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        assert said(click(signed, stated)) == []
        assert said(click(signed, blank)) == []
        assert said(click(signed, blank_too)) == []
        assert set(map(tuple, cards(signed).values())) == {()}


def test_ended_rehearsed_old_and_others_applications_are_not_named(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a, person_b)
    user = person_a.user_id
    ended, rehearsed, old = (
        posting(db, user, board(stub, f"board-{n}"), title=f"Role {n}") for n in range(3)
    )
    theirs = posting(db, person_b.user_id, board(stub, "board-b"), title="Their Engineer")
    new = posting(db, user, board(stub, "board-new"), title=ENGINEER)
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        cancelled = click(signed, ended)
        db.execute(
            sa.update(Application)
            .where(Application.id == uuid.UUID(cancelled["id"]))
            .values(state=State.cancelled)
        )
        db.commit()
        service.start(db, user, rehearsed, Mode.review, True, now=AT, stub_base=stub)
        long_ago = click(signed, old)
        sent(db, long_ago["id"], AT - timedelta(days=30, seconds=1))
        click(Signed(client, person_b), theirs)
        assert said(click(signed, new)) == []


def test_the_days_are_the_persons_company_days_and_the_day_is_hers(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a)
    user = person_a.user_id
    db.add(ApplySettings(user_id=user, updated_at=AT, company_days=45))
    db.commit()
    older, newer = (posting(db, user, board(stub, f"board-{n}"), title=f"Role {n}") for n in "ab")
    new = posting(db, user, board(stub, "board-new"), title=ENGINEER)
    with TestClient(api_app, follow_redirects=False) as client:
        signed = Signed(client, person_a)
        first, second = click(signed, older), click(signed, newer)
        sent(db, first["id"], AT - timedelta(days=45))  # exactly the person's 45 days: named
        # 22:30 in UTC is half past midnight the next day in Paris, the default time zone.
        sent(db, second["id"], datetime(2026, 10, 3, 22, 30, tzinfo=UTC))
        assert said(click(signed, new)) == [
            "You applied to Example Robotics on 4 October 2026: Role b.",
            "You applied to Example Robotics on 30 August 2026: Role a.",
        ]


# --- the sentences ------------------------------------------------------------------------------


def _other(company: str, title: str, at: datetime, sent_on: Any = None) -> same_company.Other:
    names = same_company.names_of(company, "other", "https://careers.example.org/jobs/1")
    assert names is not None
    return same_company.Other(uuid.uuid4(), uuid.uuid4(), company, title, names, at, sent_on)


def test_at_most_three_are_said_open_ones_first_then_the_rest_counted() -> None:
    found = [_other("Example Robotics", f"Open {n}", AT - timedelta(hours=n)) for n in range(4)]
    found.append(_other("Example Robotics", "Sent", AT, (AT - timedelta(days=1)).date()))
    assert same_company.sentences(found) == [
        "You also apply to Example Robotics with Open 0.",
        "You also apply to Example Robotics with Open 1.",
        "You also apply to Example Robotics with Open 2.",
        "And 2 more applications to this company.",
    ]
    assert same_company.sentences(found[:4])[-1] == "And 1 more application to this company."
    assert same_company.sentences([]) == []


def test_a_name_is_one_line_and_bounded() -> None:
    title = "Robotics\nEngineer " + "x" * 300 + "."
    line = same_company.sentence(_other("Example\tRobotics", title, AT))
    assert line.startswith("You also apply to Example Robotics with Robotics Engineer xxx")
    assert "\n" not in line
    assert line.endswith("….")
    assert len(line) < 2 * same_company.NAME_MAX + 40
    assert same_company.sentence(_other("Example Robotics", "Engineer.", AT)).endswith(
        "with Engineer."
    )


ONE_COMPANY = [
    ("Example Robotics", "Example Robotics SA"),
    ("Example Robotics", "EXAMPLE ROBOTICS S.A."),
    ("Example", "Example Network SA"),
    ("Example Robotics GmbH & Co. KG", "example-robotics"),
    ("Exämple Robotics, Inc.", "example robotics"),
    ("Example Robotics Ltd", "Example Robotics Limited"),
    # Declared: Full auto's rule joins a name and the same name followed by more words.
    ("Example", "Example Bank"),
]
TWO_COMPANIES = [
    ("Example Robotics", "Northwind Labs"),
    ("Example Robotics Paris", "Example Robotics London"),
    ("Example Robotics", "Robotics Example"),
]


@pytest.mark.parametrize(("one", "two"), ONE_COMPANY + TWO_COMPANIES)
def test_the_same_company_is_full_autos(one: str, two: str) -> None:
    """The pairs Full auto's rule joins are the pairs these sentences join, both ways."""
    same = (one, two) in ONE_COMPANY
    url = "https://careers.example.org/jobs/1"
    full_auto = caps.same_company(
        caps.company_names(one, "other", url), caps.company_names(two, "other", url)
    )
    assert full_auto is same
    for a, b in ((one, two), (two, one)):
        named = same_company.matching(
            same_company.names_of(b, "other", url), uuid.uuid4(), [_other(a, ENGINEER, AT)]
        )
        assert bool(named) is same


NOT_STATED = [
    UNKNOWN_EMPLOYER,
    "employer not stated",
    "EMPLOYER NOT STATED",
    "Employer Not Stated",
    "  Employer   not stated  ",
    "Employer-not-stated",
    "Employer not stated.",
    "Employer not stated Inc.",
    "Employér nöt stated",
    "",
    " ",
    "\t\n",
    "...",
    "-",
    "\u200b",
]
STATED = [
    "Example Robotics",
    "Example",
    "X",
    "Example 42",
    "Exämple",
    "Example (Paris)",
    "Example & Co",
    "SA",
    "Co",
    "Employer",
    "Not stated",
    "Employers Not Stated Robotics",
    "Stated Employer",
    "Пример",
    "例えば Robotics",
    "Example\u200bRobotics",
    "e2e Example",
    "Example Network SA",
    "Northwind",
    "Example GmbH",
]


@pytest.mark.parametrize("company", STATED)
def test_a_stated_company_has_names(company: str) -> None:
    assert same_company.stated(company)
    assert same_company.names_of(company, "other", "https://careers.example.org/jobs/1")


@pytest.mark.parametrize("company", NOT_STATED)
def test_a_company_not_stated_has_no_names(company: str) -> None:
    assert not same_company.stated(company)
    assert same_company.names_of(company, "ashby", "https://jobs.ashbyhq.com/example/1") is None
    assert same_company.matching(None, uuid.uuid4(), [_other("Example", ENGINEER, AT)]) == []


def test_full_autos_own_rule_still_joins_two_employers_not_stated() -> None:
    """Declared: Full auto's rule, unchanged, reads "Employer not stated" as a name; these
    sentences never do."""
    url = "https://careers.example.org/jobs/1"
    unstated = caps.company_names(UNKNOWN_EMPLOYER, "other", url)
    assert caps.same_company(unstated, caps.company_names(UNKNOWN_EMPLOYER, "other", url))
    assert same_company.names_of(UNKNOWN_EMPLOYER, "other", url) is None
