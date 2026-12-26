"""A53: the role check reads a posting's title without its source decorations (issue #1034).

Production, 2026-12-22: a posting stored with a feed's decorated title (a leading team tag in
brackets, then the role, then `¦ company ¦ place,country ¦ date ¦`) was refused on the employer's
own form for the same role, whose heading is the title without the trailing segments. The titles,
employers and sites here are invented, shaped like that one."""

from __future__ import annotations

from typing import Any

import pytest

from app.apply import applier, role_match
from tests.apply import test_a50_employer_form as a50

ROLE = "Développeur(se) IA / AI Engineer"
HEADING = f"[ EXAMPLE FORCE ] - {ROLE}"
DECORATED = f"{HEADING} ¦ EXAMPLE GROUP ¦ Paris,FR ¦ 2026-11-17 ¦"
COMPANY = "Example Group"
PLACE = "Paris"

# (posting's title, page's title, employer, place): the same role once decorations are off.
SAME = [
    (DECORATED, HEADING, COMPANY, PLACE),
    (DECORATED, HEADING, "Example", PLACE),
    (DECORATED, HEADING, "Example Group SAS", PLACE),
    (DECORATED, HEADING, "EXAMPLE GROUP", "Paris, Île-de-France, France"),
    (DECORATED, f"[example force]: {ROLE}", COMPANY, PLACE),
    (DECORATED.replace("¦", "|"), HEADING, COMPANY, PLACE),
    (DECORATED.replace(" ¦ ", "¦"), HEADING, COMPANY, PLACE),
    (HEADING, DECORATED, COMPANY, PLACE),
    (f"{HEADING} ¦ Example Group ¦ Paris, France ¦ 2026-11-17 ¦", HEADING, COMPANY,
     "Paris, France"),
    ("[Example AI] Engineer", "[ example ai ] - Engineer", "Example", PLACE),
    ("[Example Security] Software Engineer", "Software Engineer", "Example Security", PLACE),
    ("Applied AI Engineer ¦ Example Robotics ¦ Paris, France ¦ 17/11/2026", "Applied AI Engineer",
     "Example Robotics", PLACE),
    ("Applied AI Engineer | Paris | 2026-11-17T09:30:00Z", "Applied AI Engineer",
     "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ 17.11.2026 ¦", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ 2026/11/17", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ Paris,FR ¦", "Applied AI Engineer, Paris", "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ London, United Kingdom", "Applied AI Engineer", "Example Robotics",
     "London"),
    ("Applied AI Engineer ¦ Paris, Île-de-France, FR", "Applied AI Engineer", "Example Robotics",
     "Paris, Île-de-France, France"),
    ("Applied AI Engineer", "Applied AI Engineer | Example Robotics | Paris, FR | 2026-11-17",
     "Example Robotics", PLACE),
    ("[Inference] Applied AI Engineer", "[Inference] Applied AI Engineer", "Example Robotics",
     PLACE),
    ("Applied AI Engineer | Example Robotics Group", "Applied AI Engineer", "Example Robotics",
     PLACE),
]  # fmt: skip
TEAM = "[ EXAMPLE CONSULTING ] - AI Engineer"
# Another team's tag, or a tag on one title only, is a role part the other title does not hold.
OTHER_TEAMS = [
    ("[Example AI] Engineer", "[Example Data] Engineer", "Example", "Paris, France"),
    ("[Example Data] Engineer", "[Example Platform] Engineer", "Example", "Paris, France"),
    ("[Example Frontend] Developer", "[Example Backend] Developer", "Example", "Paris, France"),
    ("[Example Cloud] Software Engineer", "[Example Payments] Software Engineer", "Example",
     "Paris, France"),
    ("[ EXAMPLE FORCE ] - AI Engineer ¦ EXAMPLE GROUP ¦ Paris,FR ¦ 2026-11-17 ¦", TEAM,
     "Example Group", "Paris, France"),
    ("[Cloud Security] Software Engineer", "[Cloud Platform] Software Engineer",
     "Cloud Software Group", "Paris, France"),
    ("[Example Security] Software Engineer", "Software Engineer", "Example", "Paris, France"),
    ("Software Engineer", "[Example Security] Software Engineer", "Example", "Paris, France"),
    (DECORATED, ROLE, COMPANY, PLACE),
    (DECORATED, f"{ROLE} (H/F)", COMPANY, PLACE),
    (ROLE, DECORATED, COMPANY, PLACE),
    ("Applied AI Engineer", "[Example Labs] Applied AI Engineer", "Example Robotics", PLACE),
    ("[ Example Labs ] - Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[EXAMPLE   LABS] Applied AI Engineer", "Applied AI Engineer", "Example Robotics SAS", PLACE),
    ("[ Example Labs ] ¦ Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example Labs] Applied AI Engineer", "[Example Research] Applied AI Engineer",
     "Example Robotics", PLACE),
    ("[Example Labs] Applied AI Engineer", "[Example] Applied AI Engineer", "Example Robotics",
     PLACE),
]  # fmt: skip
OTHER_ROLES = [
    *OTHER_TEAMS,
    (DECORATED.replace("AI Engineer", "Data Engineer"), HEADING, COMPANY, PLACE),
    (DECORATED, "[ EXAMPLE FORCE ] - Data Engineer", COMPANY, PLACE),
    (DECORATED, f"[ EXAMPLE FORCE ] - Senior {ROLE}", COMPANY, PLACE),
    (DECORATED, f"{HEADING} ¦ Lyon,FR", COMPANY, PLACE),
    (DECORATED, f"{HEADING}, Stage", COMPANY, PLACE),
    (DECORATED, HEADING, "", PLACE),
    (DECORATED, HEADING, COMPANY, "Lyon"),
    (DECORATED, ROLE, "Other Robotics", PLACE),
    ("[Senior] Applied AI Engineer", "Applied AI Engineer", "Senior plc", PLACE),
    ("[Senior Labs] Applied AI Engineer", "Applied AI Engineer", "Senior plc", PLACE),
    ("[Example Senior] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example Interns] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example Data Engineer] AI Engineer", "AI Engineer", "Example Robotics", PLACE),
    ("[Example Staff] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example 2] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example II] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Example] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[Other Labs] Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("[The Labs] Applied AI Engineer", "Applied AI Engineer", "The Example Company", PLACE),
    ("[Chef Labs] Applied AI Engineer", "Applied AI Engineer", "Chef Robotics", PLACE),
    ("(Example Labs) Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer [Example Labs]", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer", "[Example Senior] Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | 2026", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | 2026-13-45", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | 17 Nov 2026", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer 2026-11-17", "Applied AI Engineer", "Example Robotics", PLACE),
    ("2026-11-17 | Applied AI Engineer", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | FR", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | Paris, IT", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer | Lyon, FR", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ Paris,FR,Lyon", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer ¦ Paris,FR ¦ Inference", "Applied AI Engineer", "Example Robotics",
     PLACE),
    ("Applied AI Engineer ¦ Stage ¦ 2026-11-17", "Applied AI Engineer", "Example Robotics",
     PLACE),
    ("Applied AI Engineer | Senior", "Applied AI Engineer", "Senior plc", PLACE),
    ("Applied AI Engineer | Example", "Applied AI Engineer", "Example Group", PLACE),
    ("Applied AI Engineer | Example Robotics Labs", "Applied AI Engineer", "Example Robotics",
     PLACE),
    ("Applied AI Engineer | Group", "Applied AI Engineer", "Example Robotics", PLACE),
    ("Applied AI Engineer", "Applied AI Engineer ¦ Lyon,FR ¦ 2026-11-17", "Example Robotics",
     PLACE),
    ("Applied AI Engineer", "Applied AI Engineer ¦ Inference ¦ 2026-11-17", "Example Robotics",
     PLACE),
    ("[ Example Labs ] ¦ 2026-11-17", "Applied AI Engineer", "Example Robotics", PLACE),
    ("¦ ¦ 2026-11-17 ¦", "2026-11-17", "Example Robotics", PLACE),
]  # fmt: skip


@pytest.mark.parametrize(("posting", "page", "company", "place"), SAME)
def test_the_source_decorations_are_not_the_role(
    posting: str, page: str, company: str, place: str
) -> None:
    assert role_match.same_role(posting, page, company=company, place=place)


@pytest.mark.parametrize(("posting", "page", "company", "place"), OTHER_ROLES)
def test_another_role_inside_the_same_decorations_is_refused(
    posting: str, page: str, company: str, place: str
) -> None:
    assert not role_match.same_role(posting, page, company=company, place=place)


def test_the_decorations_leave_the_role_s_words() -> None:
    words = role_match.role_words(DECORATED, COMPANY, PLACE)
    assert words == [["example", "force"], ["developpeur"], ["se"], ["ia"], ["ai", "engineer"]]
    assert words == role_match.role_words(HEADING, COMPANY, PLACE)
    left = role_match.undecorated(DECORATED, COMPANY, PLACE)
    assert left.startswith("[ EXAMPLE FORCE ]")
    assert "Paris" not in left
    assert "2026" not in left


def test_another_role_s_heading_is_named_so() -> None:
    found = {"company": COMPANY, "place": PLACE}
    assert not role_match.names_another_role(HEADING, DECORATED, **found)
    assert not role_match.names_another_role(f"Apply for {HEADING}", DECORATED, **found)
    assert role_match.names_another_role("[ EXAMPLE FORCE ] - Data Engineer", DECORATED, **found)
    assert role_match.names_another_role(TEAM, DECORATED, **found)
    assert role_match.names_another_role(
        "[Example Platform] Engineer", "[Example Data] Engineer", company="Example"
    )
    assert "engineer" in role_match.job_nouns(DECORATED, **found)
    assert "17" not in role_match.job_nouns(DECORATED, **found)


def test_a_huge_decorated_title_is_read_in_bounds() -> None:
    long = DECORATED + " ¦ 2026-11-17" * 50_000
    # The title is cut at TITLE_MAX, inside a date: the cut date is no date, so a role word.
    assert not role_match.same_role(long, HEADING, company=COMPANY, place=PLACE)
    assert not role_match.same_role(HEADING, HEADING + " ¦ x" * 50_000, company=COMPANY)


LISTING = "https://feed.a53-jobs.test/jobs/developpeur-ia-ai-engineer-4242"
FORM = "https://jobs.a53-ats.test/example-group/4242/apply"
OTHER_FORM = "https://jobs.a53-ats.test/example-group/77/apply"


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(a50.PAGES, LISTING, f'- heading "{DECORATED}" [level=1]')
    monkeypatch.setitem(
        a50.PAGES,
        FORM,
        f'- heading "{HEADING}" [level=2]\n- textbox "Full name" [ref=e7]\n'
        '- button "Submit application" [ref=e6]',
    )
    monkeypatch.setitem(
        a50.PAGES,
        OTHER_FORM,
        '- heading "[ EXAMPLE FORCE ] - Data Engineer" [level=2]\n'
        '- textbox "Full name" [ref=e7]\n- button "Submit application" [ref=e2]',
    )


def session(site: a50.Site) -> applier.ApplySession:
    async def arm() -> bool:
        return True

    posting = {"title": DECORATED, "company": COMPANY, "url": LISTING, "location": PLACE}
    return applier.ApplySession(
        tools=site, capability="cap", stop=a50.Stop(), arm=arm, review=True,
        draw=lambda low, high: 0.0, posting=posting,
    )  # fmt: skip


@pytest.mark.usefixtures("pages")
def test_the_employer_s_form_of_the_same_role_passes_the_check() -> None:
    """The production case on Full auto's lease: the decorated posting, then the employer's form
    whose heading is its title without the feed's segments; its check says same role and the
    form's send is named to the gate."""
    site = a50.Site()
    one = session(site)

    async def agent() -> None:
        await a50.open_and_read(one, LISTING)
        await a50.open_and_read(one, FORM)
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        assert a50.said(one.role_check(HEADING))["same_role"] is True
        text, _ = one.ready_at("e6", [])
        assert one.ready is not None, text
        assert one.ready["url"] == FORM

    a50.run(agent())
    assert site.received == []


@pytest.mark.usefixtures("pages")
def test_another_role_s_form_in_the_same_decorations_stays_refused() -> None:
    site = a50.Site()
    one = session(site)

    async def agent() -> None:
        await a50.open_and_read(one, LISTING)
        await a50.open_and_read(one, OTHER_FORM)
        check: dict[str, Any] = a50.said(one.role_check("[ EXAMPLE FORCE ] - Data Engineer"))
        assert check["same_role"] is False
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        text, error = one.ready_at("e2", [])
        assert error
        assert "another role" in text
        assert one.ready is None
        assert not one.armed

    a50.run(agent())
    assert site.received == []
