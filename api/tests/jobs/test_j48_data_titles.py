"""Jobs J48 (#987): a posting stored with the JSON text of a script's card as its title gets its
title back from the visible pass (app/jobs/visible_pass.py), and what derives from the title is
computed again; a data title holding no title is left as stored and counted. The finder's side is
api/tests/browser/test_j48_json_titles.py."""

import json
import uuid

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.jobs import data_title, posting_titles, scoring, visible_pass
from tests.jobs.conftest import new_user
from tests.jobs.sweep_helpers import search, set_profile
from tests.jobs.test_j39_pass import CLEAN, SKILLED, add, row_of, walk

# The titles of the audit of 2026-12-07, their companies and addresses invented.
STORED = [
    (
        json.dumps(
            {"title": "GTM AI Engineer", "company": "Example Robotics", "url": " "},
            separators=(",", ":"),
        ),
        "GTM AI Engineer",
    ),
    (
        '{"title":"Product Engineer - Agentic AI Squad ","company":"Invented Labs","url":" "}',
        "Product Engineer - Agentic AI Squad",
    ),
    (
        '{"title":"Forward Deployed Engineer, Paris","company":"Invented Labs","location":"Paris"}',
        "Forward Deployed Engineer, Paris",
    ),
]


@pytest.fixture
def person(factory: sessionmaker[Session]) -> uuid.UUID:
    user = new_user(factory, f"e2e-j48-titles-{uuid.uuid4().hex[:6]}@example.org")
    set_profile(factory, user, search())
    return user


@pytest.mark.parametrize(("stored", "title"), STORED)
def test_a_stored_data_title_gets_its_title_back_and_its_fit_again(
    factory: sessionmaker[Session], person: uuid.UUID, stored: str, title: str
) -> None:
    job_id = add(factory, person, CLEAN, title=stored)
    before = row_of(factory, job_id)
    assert before["title"] == stored
    walk(factory)
    after = row_of(factory, job_id)
    expected = scoring.score(CLEAN, SKILLED, title=title)
    assert after["title"] == title
    assert (after["fit"], after["competencies"]) == (expected.fit, list(expected.competencies))
    for name in ("posting_text", "updated_at", "read_at", "read_attempts", "status", "events"):
        assert after[name] == before[name], name


@pytest.mark.parametrize(
    ("inner", "company", "title", "company_after"),
    [
        ("Data Engineer H/F", "Example Robotics", "Data Engineer", "Example Robotics"),
        ("Data Engineer (CDI)", "Example Robotics", "Data Engineer", "Example Robotics"),
        (  # no employer stated: the organisation the title ends with is the company
            "Data Engineer H/F Invented Recruitment Solutions",
            "Employer not stated",
            "Data Engineer",
            "Invented Recruitment Solutions",
        ),
        (  # an employer stated: the title keeps what it names
            "Data Engineer H/F Invented Recruitment Solutions",
            "Example Robotics",
            None,
            "Example Robotics",
        ),
    ],
)
def test_the_title_given_back_is_cleaned_as_a_store_cleans_it(
    factory: sessionmaker[Session],
    person: uuid.UUID,
    inner: str,
    company: str,
    title: str | None,
    company_after: str | None,
) -> None:
    stored = json.dumps({"title": inner, "url": " "}, separators=(",", ":"))
    job_id = add(factory, person, CLEAN, title=stored, company=company)
    walk(factory)
    cleaned = posting_titles.clean(inner, company, None)
    after = row_of(factory, job_id)
    assert after["title"] == (title or cleaned.title)
    assert after["company"] == company_after
    assert not data_title.shaped(after["title"])


def test_a_data_title_with_no_title_is_left_and_counted(
    factory: sessionmaker[Session], person: uuid.UUID
) -> None:
    kept = add(factory, person, CLEAN, title='{"name":"Example Robotics","url":" "}')
    plain = add(factory, person, CLEAN, title="[Stage] Data Engineer")
    before = {job_id: row_of(factory, job_id) for job_id in (kept, plain)}
    state = visible_pass.State()
    walk(factory, state)
    assert row_of(factory, kept) == before[kept]  # not written: its version is the same
    assert row_of(factory, plain) == before[plain]
    assert state.left[kept] == "data_title"
    assert plain not in state.left


def test_after_the_repair_the_walk_writes_nothing(
    factory: sessionmaker[Session], person: uuid.UUID
) -> None:
    job_id = add(factory, person, CLEAN, title=STORED[0][0])
    walk(factory)
    repaired = row_of(factory, job_id)
    walk(factory)  # a restart walks once more
    assert row_of(factory, job_id) == repaired


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ('{"title":"GTM AI Engineer","company":"Example Robotics"}', "GTM AI Engineer"),
        ('  {"title": "  GTM   AI Engineer "}', "GTM AI Engineer"),
        ('{"company":"Example Robotics","title":"GTM AI Engineer"}', "GTM AI Engineer"),
        ('{"title":"GTM AI Engineer","company":"Exam', "GTM AI Engineer"),  # cut after it
        ('{"title":"Ing\\u00e9nieur IA","url":" "}', "Ingénieur IA"),
        ('{"title":"Data \\"Ops\\" Engineer"}', 'Data "Ops" Engineer'),
        ('{"company":"Example Robotics","title":"GTM AI Eng', None),  # cut, title not first
        ('{"title":""}', None),
        ('{"title":"   "}', None),
        ('{"title":42}', None),
        ('{"title":null}', None),
        ('{"title":{"text":"GTM AI Engineer"}}', None),
        ('{"title":"{\\"title\\":\\"x\\"}"}', None),  # a title that is data again
        ('[{"title":"GTM AI Engineer"}]', None),  # a list: which of its items is unknown
        ('{"name":"GTM AI Engineer"}', None),
        ('{"title":"GTM AI Engineer\\x"}', None),  # a broken escape
        ("GTM AI Engineer", None),
        ("{Tech} Lead", None),
        ("", None),
    ],
)
def test_the_title_a_data_title_gives(text: str, title: str | None) -> None:
    assert data_title.title_of(text) == title


@pytest.mark.parametrize(
    "text",
    [
        '{"title":"GTM AI Engineer"}',
        '{"title":"GTM AI Engineer","company":"Exam',
        '  { "title": "x" }',
        "{'title': 'GTM AI Engineer'}",
        '[{"title":"GTM AI Engineer"}]',
        '["GTM AI Engineer"]',
        "[[1, 2]]",
        "{{title}}",
        '{"":""}',
        '\n{"a":1}',
    ],
)
def test_a_data_shape_is_data(text: str) -> None:
    assert data_title.shaped(text)


@pytest.mark.parametrize(
    "text",
    [
        "GTM AI Engineer",
        "[Stage] Data Engineer",
        "[CDI] Ingénieur IA H/F",
        "[Remote] Backend Engineer",
        "{Tech} Lead",
        "{Dev} Ops Engineer",
        "[ Stage ] Data Engineer",
        "(Senior) Data Engineer",
        '"Head of Data"',
        "'Head of Data'",
        "Engineer {Platform}",
        "Engineer [Platform]",
        "Data Engineer (F/H)",
        "Développeur·se Python",
        "C++ Engineer",
        "AI/ML Engineer",
        ".NET Developer",
        "#1 Data Engineer",
        "Product Engineer - Agentic AI Squad",
        "Forward Deployed Engineer, Paris",
        "{",
        "[",
        "",
        "   ",
    ],
)
def test_a_title_is_no_data(text: str) -> None:
    assert not data_title.shaped(text)
