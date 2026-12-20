"""A50: the apply agent finds the posting's own role on the employer's careers page or board when
the posting's site blocks it, leads it to another role or has no way to apply, and never applies
to another role (issue #1028, SPEC-apply "The employer's own form").

The sites are invented (`.test` hosts), modelled on tests/ats_forms/a50/: a job feed's listing
whose "Apply now" leads to the form of another role of the same employer, and the employer's
board on its application system, which holds the right role beside near titles. The session is
tested alone on a fake lease; the brief's board addresses on a real Postgres."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, role_match
from app.apply.models import Mode
from tests.apply.conftest import Person
from tests.apply.test_a5_run import started
from tests.apply.test_a19_applier import Stop
from tests.apply.test_a27_unknown_only_after_the_click import BUTTON, Board, go, svc

TITLE = "Applied Robotics Engineer"
LISTING = "https://feed.a50-jobs.test/jobs/applied-robotics-engineer-4242"
OTHER = "https://jobs.a50-ats.test/example-robotics/77/application"
BOARD = "https://jobs.a50-ats.test/example-robotics"
FORM = "https://jobs.a50-ats.test/example-robotics/42/application"
MANAGER = "https://jobs.a50-ats.test/example-robotics/43/application"
PAGES = {
    LISTING: f'- heading "{TITLE}" [level=1]\n- link "Apply now" [ref=e1]',
    OTHER: '- heading "Forward Deployed Engineer" [level=1]\n- textbox "Full name" [ref=e7]\n'
    '- button "Submit application" [ref=e2]',
    BOARD: '- heading "Open roles at Example Robotics" [level=1]\n'
    '- link "Forward Deployed Engineer" [ref=e3]\n- link "Applied Robotics Engineer" [ref=e4]\n'
    '- link "Applied Robotics Engineering Manager" [ref=e5]',
    FORM: f'- heading "{TITLE}" [level=1]\n- textbox "Full name" [ref=e7]\n'
    '- button "Submit application" [ref=e6]',
    MANAGER: '- heading "Applied Robotics Engineering Manager" [level=1]\n'
    '- textbox "Full name" [ref=e7]\n- button "Submit application" [ref=e8]',
}
SHORT = "https://short.a50-jobs.test/p/4242"
REDIRECTS = {SHORT: LISTING, SHORT + "/other": OTHER}
GOES = {"e1": OTHER, "e3": OTHER, "e4": FORM, "e5": MANAGER}
SENDS = frozenset({"e2", "e6", "e8"})
POSTING = {"title": TITLE, "company": "Example Robotics", "url": LISTING, "location": "Paris"}


class Site:
    """browserd's agent lease on the invented sites: each page a snapshot, `GOES` where a click
    leads, a click on a send refused `submit_permit` without the capability and recorded with
    it (the sites' received applications)."""

    def __init__(self) -> None:
        self.page = "about:blank"
        self.received: list[str] = []
        self.client, self.lease_id, self._token = self, "lease-a50", "t"

    async def _held(self) -> None:
        return None

    async def _tool(
        self, lease_id: str, token: str, name: str, args: dict[str, Any], capability: Any
    ) -> dict[str, Any]:
        return self.act(name, args, capability)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.act(name, args or {}, None)

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        ref = args.get("ref")
        if name == "browser_snapshot":
            text = PAGES.get(self.page, "")
            return {"ok": True, "url": self.page, "title": "x", "snapshot": text}
        if name == "browser_navigate":
            self.page = REDIRECTS.get(args["url"], args["url"])
            return {"ok": True, "url": self.page}
        if name == "browser_click" and ref in SENDS:
            if capability is None:
                return {"ok": False, "error": "submit_permit", "message": "Refused."}
            self.received.append(self.page)
            return {"ok": True, "url": self.page, "submit_clicked": True, "sent": True}
        if name == "browser_click":
            self.page = GOES.get(ref, self.page)
        return {"ok": True, "url": self.page}


def session(site: Site, *, review: bool = False) -> applier.ApplySession:
    async def arm() -> bool:
        return True

    return applier.ApplySession(
        tools=site,
        capability="cap",
        stop=Stop(),
        arm=arm,
        review=review,
        draw=lambda low, high: 0.0,
        posting=dict(POSTING),
    )


def run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


async def open_and_read(one: applier.ApplySession, url: str) -> None:
    await one.navigate(url)
    await one.snapshot()


def said(answer: tuple[str, bool]) -> dict[str, Any]:
    text, error = answer
    assert not error, text
    return json.loads(text)


# --- the role rule ----------------------------------------------------------------------------

SAME = [
    "Applied Robotics Engineer",
    "applied robotics engineer",
    "APPLIED ROBOTICS ENGINEER",
    "Applied Robotics Engineer (H/F)",
    "Applied Robotics Engineer H/F",
    "Applied Robotics Engineer (m/w/d)",
    "Applied Robotics Engineer, Paris",
    "Applied Robotics Engineer - Paris",
    "Applied Robotics Engineer | Paris | Hybrid",
    "Applied Robotics Engineer (Remote)",
    "Applied Robotics Engineer, CDI",
    "Applied Robotics Engineer, full time",
    "Applied Robotics Engineer at Example Robotics",
    "Applied Robotics Engineer chez Example Robotics",
    "Example Robotics: Applied Robotics Engineer",
    "Robotics Engineer, Applied",
    "Applied  Robotics   Engineer",
    "Applied Robotics Engineer (Paris or remote)",
    "Applied Robotics Engineer, Paris, Hybride",
    "Applied Robotics Engineer, télétravail",
    "Applied Robotics Engineer, temps plein",
    "Applied Robotics Engineer (all genders)",
]
OTHER_ROLES = [
    "Forward Deployed Engineer",
    "Forward Deployed Engineer MLE",
    "Applied Robotics Engineering Manager",
    "Senior Applied Robotics Engineer",
    "Junior Applied Robotics Engineer",
    "Lead Applied Robotics Engineer",
    "Staff Applied Robotics Engineer",
    "Applied Robotics Engineer Intern",
    "Applied Robotics Engineer, Stage",
    "Applied Robotics Engineer, Alternance",
    "Applied Robotics Engineer II",
    "Applied Robotics Engineer 2",
    "Applied Robotics Engineer, Lyon",
    "Applied Robotics Engineer, Inference team",
    "Robotics Engineer",
    "Applied Robotics",
    "Engineer",
    "Applied Robotic Engineer",
    "Applied Robotics Engineers",
    "Applied AI Engineer",
    "Ingénieur robotique appliquée",
    "",
    "   ",
    "!!!",
    "Head of Applied Robotics Engineering",
    "Applied Robotics Engineer, Freelance",
]


@pytest.mark.parametrize("page_title", SAME)
def test_the_posting_s_title_with_place_mode_or_employer_is_the_same_role(page_title: str) -> None:
    assert role_match.same_role(TITLE, page_title, company="Example Robotics", place="Paris")


@pytest.mark.parametrize("page_title", OTHER_ROLES)
def test_any_other_word_is_another_role(page_title: str) -> None:
    assert not role_match.same_role(TITLE, page_title, company="Example Robotics", place="Paris")


# (posting's title, page's title, employer, place): the employer's name and the place count only
# as whole runs, never their single words (review of PR 1030, round 1).
OTHER_ROLES_OF_THEIR_EMPLOYER = [
    ("Data Engineer", "Principal Data Engineer", "Principal Financial Group", ""),
    ("Data Engineer", "Senior Data Engineer", "Senior plc", ""),
    ("Software Engineer", "Lead Software Engineer", "Lead Bank", ""),
    ("Software Engineer", "Software Engineer New Grad", "", "New York, Grad"),
    ("Software Engineer", "Software Engineer New Grad", "", "Grad, New York"),
    ("Data Engineer", "Data Engineer, Senior", "Senior plc", ""),
    ("Data Engineer", "Senior Data Engineer at Senior plc", "Senior plc", ""),
    ("Data Engineer", "Data Engineer, Principal", "Principal Financial Group", ""),
    (
        "Data Engineer",
        "Principal Data Engineer, Principal Financial Group",
        "Principal Financial Group",
        "",
    ),
    ("Software Engineer", "Lead Software Engineer chez Lead Bank", "Lead Bank", ""),
    ("Software Engineer", "Software Engineer Bank", "Lead Bank", ""),
    ("Software Engineer", "Software Engineer, York", "", "New York"),
    ("Software Engineer", "Software Engineer, New", "", "New York"),
    ("Software Engineer", "New York Software Engineer", "", "New York"),
    ("Robotics Engineer", "Engineer at Example Robotics", "Example Robotics", ""),
    ("Software Engineer", "Software Engineer Example", "Example Robotics", ""),
]
SAME_OF_THEIR_EMPLOYER = [
    ("Data Engineer", "Data Engineer at Senior plc", "Senior plc", ""),
    ("Data Engineer", "Data Engineer, Principal Financial Group", "Principal Financial Group", ""),
    ("Software Engineer", "Lead Bank | Software Engineer", "Lead Bank", ""),
    ("Software Engineer", "Software Engineer (New York)", "", "New York, Grad"),
    ("Software Engineer", "Software Engineer, New York, Remote", "", "New York, NY"),
    (
        "Applied Robotics Engineer",
        "Applied Robotics Engineer at Example Robotics SAS",
        "Example Robotics SAS",
        "",
    ),
    (
        "Applied Robotics Engineer",
        "Applied Robotics Engineer at Example Robotics",
        "Example Robotics SAS",
        "",
    ),
]
# Arbeitnow and job board styles: the posting's own place, contract, mode and employer are not
# its role, so the board's bare title is the same role; a level, a team, another place or a
# contract of another kind in the posting's title stays wanted.
POSTING_SIDE = [
    ("Applied AI Engineer - Paris", "Applied AI Engineer", True),
    ("Applied AI Engineer, Paris, CDI", "Applied AI Engineer", True),
    ("Applied AI Engineer (Remote)", "Applied AI Engineer", True),
    ("Applied AI Engineer Remote", "Applied AI Engineer", True),
    ("Applied AI Engineer (m/w/d) - Paris", "Applied AI Engineer", True),
    ("Applied AI Engineer (H/F) - CDI - Paris", "Applied AI Engineer", True),
    ("Applied AI Engineer at Example Robotics", "Applied AI Engineer", True),
    ("Example Robotics | Applied AI Engineer | Paris | CDI", "Applied AI Engineer", True),
    ("Example Robotics: Applied AI Engineer", "Applied AI Engineer, Paris", True),
    ("Applied AI Engineer, full time, hybrid", "Applied AI Engineer (Hybrid)", True),
    ("Senior Applied AI Engineer - Paris", "Applied AI Engineer", False),
    ("Applied AI Engineer - Lyon", "Applied AI Engineer", False),
    ("Applied AI Engineer, Stage", "Applied AI Engineer", False),
    ("Applied AI Engineer (Freelance)", "Applied AI Engineer", False),
    ("Applied AI Engineer, Inference", "Applied AI Engineer", False),
    ("Applied AI Engineer II - Paris", "Applied AI Engineer", False),
    ("Paris", "Paris", False),
    ("CDI", "CDI", False),
    ("Remote", "Engineer", False),
    ("Example Robotics", "Example Robotics", False),
    ("Example Robotics, Paris, CDI", "Applied AI Engineer", False),
]


@pytest.mark.parametrize(("posting", "page", "company", "place"), OTHER_ROLES_OF_THEIR_EMPLOYER)
def test_the_employer_s_name_and_the_place_pass_only_whole(
    posting: str, page: str, company: str, place: str
) -> None:
    assert not role_match.same_role(posting, page, company=company, place=place)


@pytest.mark.parametrize(("posting", "page", "company", "place"), SAME_OF_THEIR_EMPLOYER)
def test_the_employer_s_whole_name_and_whole_place_pass(
    posting: str, page: str, company: str, place: str
) -> None:
    assert role_match.same_role(posting, page, company=company, place=place)


@pytest.mark.parametrize(("posting", "page", "same"), POSTING_SIDE)
def test_the_posting_s_own_decorations_are_not_its_role(
    posting: str, page: str, same: bool
) -> None:
    found = role_match.same_role(posting, page, company="Example Robotics", place="Paris")
    assert found is same


def test_a_posting_title_of_no_word_matches_nothing() -> None:
    assert not role_match.same_role("", TITLE)
    assert not role_match.same_role("---", TITLE)


def test_a_huge_title_is_read_in_bounds() -> None:
    assert not role_match.same_role(TITLE, TITLE + " x" * 100_000)


def test_the_boards_are_the_employer_s_on_each_system() -> None:
    found = role_match.board_addresses("Example Robotics SAS")
    assert "https://jobs.ashbyhq.com/example-robotics" in found
    assert "https://jobs.lever.co/examplerobotics" in found
    assert "https://job-boards.greenhouse.io/example-robotics" in found
    assert "https://apply.workable.com/example-robotics" in found
    assert "https://careers.smartrecruiters.com/examplerobotics" in found
    assert "https://www.welcometothejungle.com/fr/companies/example-robotics/jobs" in found
    assert "https://example-robotics.teamtailor.com/jobs" in found
    assert len(found) == 2 * len(role_match.BOARDS)
    assert role_match.board_addresses("Mistral") == [
        b.format(slug="mistral") for b in role_match.BOARDS
    ]
    assert role_match.board_addresses("") == []
    assert role_match.board_addresses("!!!") == []


# --- the session's tool rules -----------------------------------------------------------------


def test_the_listing_s_link_to_another_role_then_the_board_s_right_one() -> None:
    """The issue's Mistral case on the review lease (Full auto's): the listing leads to another
    role; its check says so and nothing there is named to the gate; the board's right role is
    checked, filled and named."""
    site = Site()
    one = session(site, review=True)

    async def agent() -> None:
        await open_and_read(one, LISTING)
        await one.interact("browser_click", {"ref": "e1"})
        await one.snapshot()
        other = said(one.role_check("Forward Deployed Engineer"))
        assert other["same_role"] is False
        assert TITLE in other["message"]
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        text, error = one.ready_at("e2", [])
        assert error
        assert "another role" in text
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e4"})
        await one.snapshot()
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        text, error = one.ready_at("e6", [])
        assert error  # the earlier check on this host said another role
        assert said(one.role_check(TITLE))["same_role"] is True
        text, error = one.ready_at("e6", [])
        assert one.ready is not None, text
        assert one.ready["url"] == FORM

    run(agent())
    assert site.received == []


def test_a_send_on_the_board_s_page_waits_for_the_check_in_one_click_apply() -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, LISTING)
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e4"})
        await one.snapshot()
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        refused = said_error(await one.interact("browser_click", {"ref": "e6"}))
        assert refused["error"] == "role_unchecked"
        assert "jobs.a50-ats.test" in refused["message"]
        assert "check the title on this page" in refused["message"]
        assert site.received == []
        assert not one.armed  # nothing armed: no possible send recorded
        assert said(one.role_check(TITLE))["same_role"] is True
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    assert site.received == [FORM]


def test_a_near_title_on_the_board_is_refused_at_the_send() -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        check = said(one.role_check("Applied Robotics Engineering Manager"))
        assert check["same_role"] is False
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        assert "another role" in refused["message"]

    run(agent())
    assert site.received == []


def test_the_title_checked_is_the_page_s_own() -> None:
    one = session(Site())

    async def agent() -> None:
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e3"})
        await one.snapshot()
        # The posting's title is not on this page: the agent cannot pass it off as the page's.
        text, error = one.role_check(TITLE)
        assert error
        assert text == applier.ROLE_NOT_SHOWN
        assert one.roles == {}
        assert one.role_check(None)[1]

    run(agent())


def test_another_address_of_the_posting_s_site_is_still_its_way() -> None:
    one = session(Site())

    async def agent() -> None:
        await open_and_read(one, LISTING + "?job=list")
        assert one.role_refusal() == ""
        await open_and_read(one, "https://feed.a50-jobs.test/jobs/")
        assert one.role_refusal() == ""
        await open_and_read(one, BOARD)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    run(agent())


def test_the_host_the_posting_s_own_address_ends_on_is_the_posting_s() -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = SHORT

    async def agent() -> None:
        await open_and_read(one, SHORT)  # redirected to the listing
        assert one.url == LISTING
        assert one.role_refusal() == ""
        # Another address of the short host, redirected elsewhere, is not the posting's way.
        await open_and_read(one, SHORT + "/other")
        assert one.url == OTHER
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    run(agent())


def test_a_page_an_apply_link_led_to_on_another_site_needs_its_check() -> None:
    """The issue's Mistral case in One click Apply: the listing's own link leads to the form of
    another role on the employer's application system; a link is a way there as a navigation is,
    so the send waits for the check, which says another role, and nothing is sent."""
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, LISTING)
        await one.interact("browser_click", {"ref": "e1"})
        await one.snapshot()
        assert one.url == OTHER
        refused = said_error(await one.interact("browser_click", {"ref": "e2"}))
        assert refused["error"] == "role_unchecked"
        assert said(one.role_check("Forward Deployed Engineer"))["same_role"] is False
        refused = said_error(await one.interact("browser_click", {"ref": "e2"}))
        assert "another role" in refused["message"]
        assert not one.armed

    run(agent())
    assert site.received == []


def test_a_check_on_a_list_page_holds_for_no_other_page_of_its_host() -> None:
    """Application systems share a host across employers and roles: the board lists the
    posting's title beside near ones, so its check is true there; the Manager's form a click
    then opens on the same host is not checked, and its send is refused."""
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        assert said(one.role_check(TITLE))["same_role"] is True
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        assert one.url == MANAGER
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        assert "check the title on this page" in refused["message"]
        assert not one.armed

    run(agent())
    assert site.received == []


def test_a_check_on_a_list_page_names_no_other_page_to_the_gate() -> None:
    site = Site()
    one = session(site, review=True)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        assert said(one.role_check(TITLE))["same_role"] is True
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None

    run(agent())
    assert site.received == []


@pytest.mark.parametrize("moved", ["?step=2", "?job=43", "#apply", "/review", "/"])
def test_a_check_holds_for_its_address_alone_query_included(moved: str) -> None:
    site = Site()
    one = session(site)
    PAGES[FORM + moved] = PAGES[FORM]

    async def agent() -> None:
        await open_and_read(one, FORM)
        assert said(one.role_check(TITLE))["same_role"] is True
        assert one.role_refusal() == ""
        await open_and_read(one, FORM + moved)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    try:
        run(agent())
    finally:
        del PAGES[FORM + moved]


def test_a_check_on_the_posting_s_host_makes_its_other_pages_need_one() -> None:
    one = session(Site())
    PAGES[LISTING + "/other"] = PAGES[OTHER]

    async def agent() -> None:
        await open_and_read(one, LISTING)
        assert said(one.role_check(TITLE))["same_role"] is True
        await open_and_read(one, LISTING + "/other")
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="feed.a50-jobs.test")

    try:
        run(agent())
    finally:
        del PAGES[LISTING + "/other"]


def test_no_posting_title_no_role_rule() -> None:
    one = session(Site())
    one.posting = {}
    one.url = OTHER
    assert one.role_refusal() == ""


def test_the_report_names_the_page_the_send_was_made_on() -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        said(one.role_check(TITLE))  # the list's check: true, and no send there
        await one.interact("browser_click", {"ref": "e4"})
        await one.snapshot()
        said(one.role_check(TITLE))
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    one.read.add(FORM)
    one.read_since_submit.add(FORM)
    assert one.finish("submitted", "Sent the form.", FORM) == ("Recorded. Stop now.", False)
    assert one.done is not None
    assert one.done[1] == (
        f"Applied on the employer's page {FORM} (Applied Robotics Engineer). Sent the form."
    )


def test_a_send_on_the_posting_s_own_page_names_no_employer_page() -> None:
    site = Site()
    one = session(site)
    PAGES[LISTING] = PAGES[LISTING] + '\n- button "Submit application" [ref=e2]'

    async def agent() -> None:
        await open_and_read(one, BOARD)
        said(one.role_check(TITLE))
        await open_and_read(one, LISTING)
        _, error = await one.interact("browser_click", {"ref": "e2"})
        assert not error

    try:
        run(agent())
    finally:
        PAGES[LISTING] = PAGES[LISTING].rsplit("\n", 1)[0]
    assert site.received == [LISTING]
    one.read.add(LISTING)
    one.read_since_submit.add(LISTING)
    assert one.finish("submitted", "Sent the form.", LISTING) == ("Recorded. Stop now.", False)
    assert one.done is not None
    assert one.done[1] == "Sent the form."


def test_the_page_address_drops_its_query() -> None:
    assert applier.page_address(FORM + "?token=abc#top") == FORM
    assert applier.page_address("javascript:alert(1)") == ""
    assert applier.page_address("not an address") == ""


def said_error(answer: tuple[str, bool]) -> dict[str, Any]:
    text, error = answer
    assert error, text
    return json.loads(text)


# --- the prompt and the brief -----------------------------------------------------------------

PROMPT = " ".join(applier.PROMPT.split())


def test_the_prompt_sends_the_agent_to_the_employer_s_own_form() -> None:
    for words in (
        "a security check that does not clear, a sign in with no way to apply without an account",
        "its apply link leads to the form of another role",
        "or when it has no way to apply",
        "employer_boards in your first message",
        "Ashby, Lever, Greenhouse, Workable, SmartRecruiters, Welcome to the Jungle, Teamtailor",
        "the posting's own title, in the posting's words",
        "never a role you guess is close",
        "call apply_role_check with the job title the page shows",
        "When it answers another role, never apply there",
        "Name the page you applied on, its address and its title, in your report",
        '"No page of the same role was found on the employer\'s own careers page or board."',
    ):
        assert words in PROMPT, words
    assert PROMPT.index("employer_boards") < PROMPT.index("When your first message has")


def test_the_tool_is_the_agent_s() -> None:
    from app.apply import applier_tools

    assert "apply_role_check" in applier.TOOLS
    assert "apply_role_check" in applier_tools.SCHEMAS
    assert applier_tools.SCHEMAS["apply_role_check"]["required"] == ["title"]


def test_the_brief_holds_the_employer_s_boards(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    seen: dict[str, Any] = {}

    async def agent(one: applier.ApplySession, message: str) -> applier.Ran:
        seen.update(json.loads(message))
        seen["posting_kept"] = dict(one.posting)
        one.finish("failed", "Nothing tried.", "", sent="no")
        return applier.Ran(1, 1)

    go(svc(factory, Board(BUTTON), agent), app_id)
    company = seen["posting"]["company"]
    assert seen["employer_boards"] == role_match.board_addresses(company)
    assert seen["employer_boards"]
    assert seen["posting_kept"]["title"] == seen["posting"]["title"]
    assert seen["posting_kept"]["location"] == seen["posting"]["location"]
