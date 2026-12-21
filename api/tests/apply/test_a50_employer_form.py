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
AGGREGATOR = "https://www.a50-aggregator.test/land/ad/4242"
REDIRECTS = {SHORT: LISTING, SHORT + "/other": OTHER, AGGREGATOR: FORM}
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
        self.fails: dict[str, str] = {}  # a click's ref, the error browserd answers it with
        self.loading: dict[str, list[str]] = {}  # an address, its snapshots before it loaded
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
            early = self.loading.get(self.page)
            text = early.pop(0) if early else PAGES.get(self.page, "")
            return {"ok": True, "url": self.page, "title": "x", "snapshot": text}
        if name == "browser_navigate":
            self.page = REDIRECTS.get(args["url"], args["url"])
            return {"ok": True, "url": self.page}
        if name == "browser_click" and ref in self.fails:
            if self.fails[ref] not in applier.REFUSED_FIRST:
                self.page = GOES.get(ref, self.page)  # it moved the page, then timed out
            return {"ok": False, "error": self.fails[ref], "message": "Failed."}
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
    # A mode or contract word before or between the role's words is one of them (round 2).
    ("Site Reliability Engineer", "Reliability Engineer", False),
    ("Hybrid Cloud Engineer", "Cloud Engineer", False),
    ("Onsite Support Engineer", "Support Engineer", False),
    ("Full Stack Engineer", "Stack Engineer", False),
    ("Remote Data Engineer", "Data Engineer", False),
    ("Full Time Data Engineer", "Data Engineer", False),
    ("CDI Data Engineer", "Data Engineer", False),
    ("Data Remote Engineer", "Data Engineer", False),
    ("Site Reliability Engineer", "Site Reliability Engineer (Remote)", True),
    ("Site Reliability Engineer, Paris", "Site Reliability Engineer", True),
    ("Full Stack Engineer", "Full-Stack Engineer", True),
    ("Full Stack Engineer, full time", "Full Stack Engineer", True),
    ("Hybrid Cloud Engineer Remote", "Hybrid Cloud Engineer", True),
    ("Data Engineer full time remote", "Data Engineer", True),
    ("Data Engineer, remote or hybrid", "Data Engineer", True),
    ("Head of Data", "Data", False),
]
# The page's side of the same rule: a mode or contract word ahead of the role's words is its own.
PAGE_SIDE_OTHER_ROLES = [
    ("Reliability Engineer", "Site Reliability Engineer"),
    ("Cloud Engineer", "Hybrid Cloud Engineer"),
    ("Support Engineer", "Onsite Support Engineer"),
    ("Stack Engineer", "Full Stack Engineer"),
    ("Data Engineer", "Remote Data Engineer"),
    ("Data Engineer", "Data Hybrid Engineer"),
    ("Data Engineer", "Permanent Data Engineer"),
    ("Data Engineer", "Temps plein Data Engineer"),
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


@pytest.mark.parametrize(("posting", "page"), PAGE_SIDE_OTHER_ROLES)
def test_a_mode_word_ahead_of_the_page_s_role_is_its_role(posting: str, page: str) -> None:
    assert not role_match.same_role(posting, page, company="Example Robotics", place="Paris")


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
    filled, checked and named."""
    site = Site()
    one = session(site, review=True)

    async def agent() -> None:
        await open_and_read(one, LISTING)
        await one.interact("browser_click", {"ref": "e1"})
        await one.snapshot()
        other = said(one.role_check("Forward Deployed Engineer"))
        assert other["same_role"] is False
        assert TITLE in other["message"]
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline"})
        assert not error
        text, error = one.ready_at("e2", [])
        assert error
        assert "another role" in text
        assert one.ready is None
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e4"})
        await one.snapshot()
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error  # filling waits for nothing: only the send and apply_ready do
        text, error = one.ready_at("e6", [])
        assert error
        assert "check the title on this page" in text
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


def test_a_typed_address_passes_only_as_the_posting_s_own() -> None:
    one = session(Site())

    async def agent() -> None:
        await open_and_read(one, LISTING + "?job=list")
        assert one.role_refusal() == ""
        await open_and_read(one, LISTING + "/apply#form")
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="feed.a50-jobs.test")
        await open_and_read(one, "https://feed.a50-jobs.test/jobs/")
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="feed.a50-jobs.test")
        await open_and_read(one, BOARD)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    run(agent())


POSTING_PATH = "https://jobs.a50-ats.test/acme/42"
GH_JID = "https://careers.a50-robotics.test/jobs/search?gh_jid=42"


@pytest.mark.parametrize(
    ("checked", "url", "same"),
    [
        (POSTING_PATH, POSTING_PATH, True),
        (POSTING_PATH, POSTING_PATH + "/", True),
        (POSTING_PATH, POSTING_PATH + "?utm_source=feed", True),
        (POSTING_PATH, POSTING_PATH + "#apply", True),
        (POSTING_PATH, "http://jobs.a50-ats.test/acme/42", True),
        (POSTING_PATH, "https://JOBS.A50-ATS.TEST/acme/42", True),
        (POSTING_PATH, "https://jobs.a50-ats.test/acme/%34%32", True),
        (POSTING_PATH, POSTING_PATH + "/application", False),
        (POSTING_PATH, POSTING_PATH + "/apply/step-2?x=1#top", False),
        (POSTING_PATH, "https://jobs.a50-ats.test/acme/420", False),
        (POSTING_PATH, "https://jobs.a50-ats.test/acme/42-manager", False),
        (POSTING_PATH, "https://jobs.a50-ats.test/acme", False),
        (POSTING_PATH, "https://jobs.a50-ats.test/acme/43", False),
        (POSTING_PATH, "https://jobs.a50-ats.test/", False),
        (POSTING_PATH, "https://jobs.a50-ats.test.a50-evil.test/acme/42", False),
        (POSTING_PATH, "https://www.jobs.a50-ats.test/acme/42", False),
        (POSTING_PATH, "javascript:alert(1)", False),
        (POSTING_PATH, "about:blank", False),
        (POSTING_PATH, "", False),
        (GH_JID, GH_JID, True),
        (GH_JID, GH_JID + "&tab=apply", True),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search?tab=apply&gh_jid=42#form", True),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search?gh_jid=43", False),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search?gh_jid=420", False),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search?gh_jid=", False),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search?GH_JID=42", False),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search", False),
        (GH_JID, "https://careers.a50-robotics.test/jobs/search/43?gh_jid=42", False),
        ("https://careers.a50-robotics.test/?job=42", "https://careers.a50-robotics.test/", False),
        (
            "https://careers.a50-robotics.test/?job=42",
            "https://careers.a50-robotics.test/?job=43",
            False,
        ),
        (
            "https://careers.a50-robotics.test/?job=42",
            "https://careers.a50-robotics.test/jobs/43?job=42",
            False,
        ),
    ],
)
def test_a_checked_address_is_its_host_path_and_query_pairs(
    checked: str, url: str, same: bool
) -> None:
    found = applier.address_of(checked)
    assert found is not None
    assert applier.same_page(url, found) is same


def test_the_host_the_posting_s_own_address_ends_on_is_the_posting_s() -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = SHORT

    async def agent() -> None:
        await open_and_read(one, SHORT)  # redirected to the listing
        assert one.url == LISTING
        assert one.role_refusal() == ""
        # Another address of the short host, redirected elsewhere, is not on the checked trail.
        await open_and_read(one, SHORT + "/other")
        assert one.url == OTHER
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    run(agent())


def test_a_redirect_to_a_shared_host_passes_its_landing_page_alone() -> None:
    """Review round 2: the aggregator's address redirects to the role's form on an application
    system; that host holds every role of the employer: the board and the Manager's form need
    their own check, and the Manager's send is refused with nothing sent."""
    site = Site()
    one = session(site)
    one.posting["url"] = AGGREGATOR

    async def agent() -> None:
        await open_and_read(one, AGGREGATOR)
        assert one.url == FORM
        assert one.role_refusal() == ""
        await open_and_read(one, BOARD)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")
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


def test_a_redirect_to_a_shared_host_names_no_other_role_to_the_gate() -> None:
    site = Site()
    one = session(site, review=True)
    one.posting["url"] = AGGREGATOR

    async def agent() -> None:
        await open_and_read(one, AGGREGATOR)
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error  # the landing page is checked
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None

    run(agent())
    assert site.received == []


def test_the_redirect_s_landing_page_sends_without_a_check() -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = AGGREGATOR

    async def agent() -> None:
        await open_and_read(one, AGGREGATOR)
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    assert site.received == [FORM]


def test_a_posting_on_a_shared_host_then_its_board_needs_the_check() -> None:
    """The posting itself is on an application system (Lever, Greenhouse, Ashby), closed: the
    fallback to the employer's board on that host gives no pass to the board's other roles."""
    site = Site()
    one = session(site)
    one.posting["url"] = FORM

    async def agent() -> None:
        await open_and_read(one, FORM)
        assert one.role_refusal() == ""
        await open_and_read(one, BOARD)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        assert not one.armed

    run(agent())
    assert site.received == []


def test_a_posting_on_a_shared_host_names_no_board_role_to_the_gate() -> None:
    site = Site()
    one = session(site, review=True)
    one.posting["url"] = FORM

    async def agent() -> None:
        await open_and_read(one, FORM)
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None

    run(agent())


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("browser_type", {"ref": "e7", "text": "Adaline Example"}),
        ("browser_select_option", {"ref": "e7", "values": ["Paris"]}),
        ("browser_check", {"ref": "e7"}),
        ("browser_file_upload", {"ref": "e7", "paths": ["cv.pdf"]}),
    ],
)
def test_review_first_fills_an_unchecked_page_and_names_it_only_after_its_check(
    tool: str, args: dict[str, Any]
) -> None:
    """Review round 3: no act that fills waits for the check (a wizard's steps and a board's
    search box show no title); apply_ready does."""
    site = Site()
    one = session(site, review=True)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e4"})
        await one.snapshot()
        answer = await one.interact(tool, args)
        assert "role_unchecked" not in answer[0]
        assert one.form_acts == 1
        text, error = one.ready_at("e6", [])
        assert error
        assert "check the title on this page" in text
        assert said(one.role_check(TITLE))["same_role"] is True
        text, error = one.ready_at("e6", [])
        assert one.ready is not None, text

    run(agent())
    assert site.received == []


def test_one_click_apply_fills_before_the_check_and_holds_the_send() -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        await one.interact("browser_click", {"ref": "e5"})
        await one.snapshot()
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"

    run(agent())
    assert site.received == []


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
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline"})
        assert not error
        one.filled.append(
            {"step": TITLE, "key": "e7", "label": "Full name", "kind": "text", "value": "x"}
        )
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None

    run(agent())
    assert site.received == []


@pytest.mark.parametrize(
    ("checked", "moved", "holds"),
    [
        ("", "?step=2", True),
        ("", "?job=43", True),
        ("", "#apply", True),
        ("", "/", True),
        ("", "/review", False),
        ("?gh_jid=42", "?gh_jid=42&tab=apply", True),
        ("?gh_jid=42", "?gh_jid=43", False),
        ("?gh_jid=42", "", False),
    ],
)
def test_a_check_holds_for_its_address_and_its_query_pairs(
    checked: str, moved: str, holds: bool
) -> None:
    site = Site()
    one = session(site)
    for added in {checked, moved} - {""}:
        PAGES[FORM + added] = PAGES[FORM]

    async def agent() -> None:
        await open_and_read(one, FORM + checked)
        assert said(one.role_check(TITLE))["same_role"] is True
        assert one.role_refusal() == ""
        await open_and_read(one, FORM + moved)
        unchecked = applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")
        assert one.role_refusal() == ("" if holds else unchecked)

    try:
        run(agent())
    finally:
        for added in {checked, moved} - {""}:
            del PAGES[FORM + added]


def test_a_typed_address_on_the_posting_s_host_starts_an_unchecked_trail() -> None:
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


def test_a_click_from_a_checked_page_carries_its_check_into_the_report(trail: None) -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, WIZARD)  # a typed address: not the posting's
        said(one.role_check(TITLE))
        await one.interact("browser_click", {"ref": "e10"})
        await one.interact("browser_click", {"ref": "e11"})
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    assert site.received == [STEP_2]
    one.read.add(STEP_2)
    assert one.finish("submitted", "Sent the form.", STEP_2) == ("Recorded. Stop now.", False)
    assert one.done is not None
    assert one.done[1].startswith(
        f"Applied on the employer's page {CAREERS}/apply/step-2 ({TITLE})."
    )


def test_a_check_on_a_board_passes_nothing_to_the_role_its_click_opens() -> None:
    """Review round 4: a page that lists roles never joins the trail, so its check holds for
    itself alone; the posting's own role a click then opens is checked on its own page."""
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, BOARD)
        said(one.role_check(TITLE))
        assert one.role_refusal() == ""  # the board itself, by its own check
        await one.interact("browser_click", {"ref": "e4"})  # its heading is the posting's title
        assert one.url == FORM
        refused = said_error(await one.interact("browser_click", {"ref": "e6"}))
        assert refused["error"] == "role_unchecked"
        await one.snapshot()
        await open_and_read(one, BOARD)
        assert one.role_refusal() == ""  # read again, the board keeps its own check

    run(agent())
    assert site.received == []


# --- the checked trail (review round 3) -------------------------------------------------------

CLOSED = "https://jobs.a50-ats.test/example-robotics/42"
CAREERS = "https://careers.a50-robotics.test"
GH = CAREERS + "/jobs/search"
WIZARD = CAREERS + "/jobs/42"
STEP_1 = CAREERS + "/apply?job=42"
STEP_2 = CAREERS + "/apply/step-2?job=42"
SIMILAR = CAREERS + "/jobs/43"
TRAIL_PAGES = {
    GH + "?gh_jid=42": f'- heading "{TITLE}" [level=1]\n'
    '- link "Applied Robotics Engineering Manager" [ref=e9]\n'
    '- button "Submit application" [ref=e6]',
    GH + "?gh_jid=42&tab=apply": f'- heading "{TITLE}" [level=1]',
    GH + "?gh_jid=43": PAGES[MANAGER],
    GH: '- heading "Open roles at Example Robotics" [level=1]\n'
    f'- link "{TITLE}" [ref=e13]\n- link "Applied Robotics Engineering Manager" [ref=e9]',
    WIZARD: f'- heading "{TITLE}" [level=1]\n- link "Apply" [ref=e10]\n'
    '- link "Applied Robotics Engineering Manager" [ref=e12]',
    STEP_1: '- textbox "Full name" [ref=e7]\n- button "Next" [ref=e11]',
    STEP_2: '- heading "Review your application" [level=1]\n- button "Submit application" [ref=e6]',
    SIMILAR: PAGES[MANAGER],
}
TRAIL_GOES = {"e9": GH + "?gh_jid=43", "e10": STEP_1, "e11": STEP_2, "e12": SIMILAR}


@pytest.fixture
def trail(monkeypatch: pytest.MonkeyPatch) -> None:
    for url, page in TRAIL_PAGES.items():
        monkeypatch.setitem(PAGES, url, page)
    for ref, url in TRAIL_GOES.items():
        monkeypatch.setitem(GOES, ref, url)
    monkeypatch.setitem(REDIRECTS, CLOSED, BOARD)


def test_a_closed_posting_s_redirect_to_the_board_passes_no_other_role(trail: None) -> None:
    """Review round 3, blocking 1: a closed Greenhouse posting redirects to the employer's
    board; the landing is checked for itself alone, and the Manager's form a click opens there
    names another role in its heading: its send is refused, nothing sent."""
    site = Site()
    one = session(site)
    one.posting["url"] = CLOSED

    async def agent() -> None:
        await open_and_read(one, CLOSED)
        assert one.url == BOARD
        # A landing that lists roles is not checked (review round 4).
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")
        await one.interact("browser_click", {"ref": "e5"})
        assert one.url == MANAGER
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        assert "check the title on this page" in refused["message"]
        assert not one.armed

    run(agent())
    assert site.received == []


def test_a_closed_posting_s_redirect_names_no_other_role_to_the_gate(trail: None) -> None:
    site = Site()
    one = session(site, review=True)
    one.posting["url"] = CLOSED

    async def agent() -> None:
        await open_and_read(one, CLOSED)
        await one.interact("browser_click", {"ref": "e5"})
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None

    run(agent())
    assert site.received == []


def test_a_closed_posting_s_board_leads_by_a_click_to_the_right_role(trail: None) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = CLOSED

    async def agent() -> None:
        await open_and_read(one, CLOSED)
        await one.interact("browser_click", {"ref": "e4"})
        assert one.url == FORM
        assert said(one.role_check(TITLE))["same_role"] is True
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    assert site.received == [FORM]


def test_another_gh_jid_on_the_posting_s_path_is_another_role(trail: None) -> None:
    """Review round 3, blocking 2: the employer's page embeds its Greenhouse board, each role
    under its own `gh_jid`: neither a click nor a typed address to `?gh_jid=43` passes."""
    site = Site()
    one = session(site)
    one.posting["url"] = GH + "?gh_jid=42"

    async def agent() -> None:
        await open_and_read(one, GH + "?gh_jid=42")
        assert one.role_refusal() == ""
        await one.interact("browser_click", {"ref": "e9"})
        assert one.url == GH + "?gh_jid=43"
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        await open_and_read(one, GH + "?gh_jid=43")
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        await open_and_read(one, GH)
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host=CAREERS[8:])
        assert not one.armed

    run(agent())
    assert site.received == []


@pytest.mark.parametrize("how", ["navigate", "click"])
def test_a_check_on_a_board_of_no_query_passes_no_gh_jid_of_another_role(
    trail: None, how: str
) -> None:
    """The board's list shows the posting's title, so its check is true; it holds for the board
    alone (review round 4): no page of its path with more query pairs inherits it."""
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, GH)
        assert said(one.role_check(TITLE))["same_role"] is True
        if how == "navigate":
            await open_and_read(one, GH + "?gh_jid=43")
        else:
            await one.interact("browser_click", {"ref": "e9"})  # the board's Manager link
            assert one.url == GH + "?gh_jid=43"
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        await open_and_read(one, GH + "?gh_jid=42")
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host=CAREERS[8:])

    run(agent())
    assert site.received == []


def test_another_role_s_check_on_the_board_does_not_refuse_the_posting(trail: None) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = GH + "?gh_jid=42"

    async def agent() -> None:
        await open_and_read(one, GH)
        check = said(one.role_check("Applied Robotics Engineering Manager"))
        assert check["same_role"] is False
        await open_and_read(one, GH + "?gh_jid=42")
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error
        await open_and_read(one, GH + "?gh_jid=42&tab=apply")
        assert one.role_refusal() == ""

    run(agent())
    assert site.received == [GH + "?gh_jid=42"]


@pytest.mark.parametrize("review", [False, True])
def test_a_wizard_of_the_posting_s_site_applies_with_no_title_check(
    trail: None, review: bool
) -> None:
    """Review round 3, blocking 3: the posting's Apply leads to a form on another path of its
    site, whose steps show no title or a step's heading; each step is reached by a click."""
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        await one.interact("browser_click", {"ref": "e10"})
        assert one.url == STEP_1
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        await one.interact("browser_click", {"ref": "e11"})
        assert one.url == STEP_2
        assert one.role_refusal() == ""
        if review:
            text, error = one.ready_at("e6", [])
            assert one.ready is not None, text
        else:
            _, error = await one.interact("browser_click", {"ref": "e6"})
            assert not error
        assert one.roles == {}

    run(agent())
    assert site.received == ([] if review else [STEP_2])


def test_a_similar_job_linked_from_the_posting_is_another_role(trail: None) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        await one.interact("browser_click", {"ref": "e12"})
        assert one.url == SIMILAR
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"

    run(agent())
    assert site.received == []


@pytest.mark.parametrize("how", ["navigate", "back", "tab", "person"])
def test_a_page_not_reached_by_the_agent_s_click_starts_an_unchecked_trail(
    trail: None, how: str
) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        await one.interact("browser_click", {"ref": "e10"})
        assert one.role_refusal() == ""
        if how == "navigate":
            await open_and_read(one, STEP_2)
        else:
            site.page = STEP_2
            if how == "back":
                await one.interact("browser_navigate_back", {})
            elif how == "tab":
                await one.interact("browser_tabs", {"action": "select", "index": 1})
            else:
                one.must_read = True  # the person took the browser over and moved it
                await one.snapshot()
        assert one.url == STEP_2
        refused = said_error(await one.interact("browser_click", {"ref": "e6"}))
        assert refused["error"] == "role_unchecked"

    run(agent())
    assert site.received == []


def test_a_click_that_leaves_the_host_starts_an_unchecked_trail() -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, LISTING)
        await one.interact("browser_click", {"ref": "e1"})
        assert one.url == OTHER
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")

    run(agent())


def test_the_trail_goes_on_from_a_page_whose_check_was_the_posting_s(trail: None) -> None:
    site = Site()
    one = session(site)

    async def agent() -> None:
        await open_and_read(one, WIZARD)  # not the posting's address: a typed one
        assert one.role_refusal()
        assert said(one.role_check(TITLE))["same_role"] is True
        await one.interact("browser_click", {"ref": "e10"})
        await one.interact("browser_click", {"ref": "e11"})
        _, error = await one.interact("browser_click", {"ref": "e6"})
        assert not error

    run(agent())
    assert site.received == [STEP_2]


@pytest.mark.parametrize(
    "heading",
    [
        "Applied Robotics Engineering Manager",
        "Senior Applied Robotics Engineer",
        "Robotics Engineers",
        "Head of Growth",
        "Chef de projet (H/F)",
        "Ingénieure logiciel",
        "Développeur Python",
        "Stagiaire marketing",
        "Werkstudent IT",
        "Product Owner",
        "Senior Data Scientist",
        "Lead Developer",
        "Directeur commercial",
        "Chargée de recrutement",
        "Responsable RH",
        "Software Engineering Intern",
        "Data Analysts",
        "VP Engineering",
        "Account Executive",
        "Office Manager, Paris",
        "Engineer",
        "APPLIED ROBOTICS ENGINEERING MANAGER",
        # Review round 4: the wider nouns, and a lead before another role.
        "Member of Technical Staff",
        "Technical Staff",
        "Business Partner",
        "HR Business Partner",
        "Sales Associate",
        "Research Fellow",
        "Developer Advocate",
        "Growth Hacker",
        "Customer Support Agent",
        "Agent de sécurité",
        "Registered Nurse",
        "Teacher",
        "Infirmière",
        "Professeur de mathématiques",
        "Enseignant",
        "Membre de l'équipe technique",
        "Mitarbeiter Vertrieb",
        "Softwareentwickler (m/w/d)",
        "Projektleiterin",
        "Kauffrau für Büromanagement",
        "Apply for Applied Robotics Engineering Manager",
        "Apply to Senior Applied Robotics Engineer",
        "Postuler : Chef de projet",
        "Candidature : Data Engineer",
        "Bewerbung als Werkstudent",
        # Review round 5.
        "Chief of Staff",
        "Chief Executive",
    ],
)
def test_a_heading_that_names_another_role_ends_the_trail(heading: str) -> None:
    assert role_match.names_another_role(heading, TITLE, company="Example Robotics", place="Paris")


@pytest.mark.parametrize(
    "heading",
    [
        TITLE,
        f"{TITLE}, Paris",
        f"{TITLE} at Example Robotics",
        "",
        "Review your application",
        "My Information",
        "Personal data",
        "Step 2 of 4",
        "Stage 2 sur 4",
        "Upload your resume",
        "Vos informations",
        "Candidature",
        "Open roles at Example Robotics",
        "Example Robotics careers",
        "Sign in",
        "Create your account",
        "Thank you",
        "Apply",
        "Postuler",
        "Your application",
        "Education",
        "Work experience",
        "Expérience professionnelle",
        "Questions",
        "Voluntary self identification",
        "Coordonnées",
        "Step 2: Documents",
        "Join our team",
        # Review round 4: the step headings the wider nouns must not read as a role.
        "Become a member",
        "Become a partner",
        "Our partners",
        "Partner with us",
        "Member login",
        "Members area",
        "Team members",
        "Staff only",
        "Join our staff",
        "Our fellow applicants",
        "Ansprechpartner",
        "Lebenslauf",
        "Driver's licence",
        "Cookie settings",
        # The posting's title after a lead (false refusals of round 3).
        "Apply for Applied Robotics Engineer",
        "Apply to Applied Robotics Engineer",
        "Apply now: Applied Robotics Engineer",
        "Apply for Applied Robotics Engineer at Example Robotics",
        "Application for Applied Robotics Engineer",
        "Postuler : Applied Robotics Engineer",
        "Postuler à l'offre : Applied Robotics Engineer",
        "Postuler pour le poste d'Applied Robotics Engineer",
        "Candidature : Applied Robotics Engineer",
        "Candidature au poste de Applied Robotics Engineer",
        "Bewerbung als Applied Robotics Engineer",
        "Apply for this job",
        "Candidature spontanée",
        "Postuler à cette offre",
    ],
)
def test_a_heading_of_no_other_role_keeps_the_trail(heading: str) -> None:
    assert not role_match.names_another_role(
        heading, TITLE, company="Example Robotics", place="Paris"
    )


def test_the_posting_s_own_last_role_word_reads_as_a_job_title() -> None:
    assert role_match.reads_as_role("Growth", "Head of Growth")
    assert role_match.reads_as_role("Robotics", "Applied Robotics")
    assert not role_match.reads_as_role("Robotics", "Applied Robotics Engineer")


def test_the_main_heading_is_the_first_of_level_one_else_the_title() -> None:
    page = '- heading "Jobs" [level=2]\n- heading "Data \\"Lead\\"" [level=1] [ref=e3]'
    assert applier.main_heading(page, "Doc") == 'Data "Lead"'
    assert applier.main_heading('- heading "Jobs" [level=2]', "Doc") == "Doc"
    assert applier.main_heading('- heading "[level=1]" [level=2]', "Doc") == "Doc"


# --- review round 4: routes, pages that list roles, the landing, scripts, failed acts ---------

ROUTE = CAREERS + "/careers#/jobs/42"
ROUTE_LIST = CAREERS + "/careers#/jobs"
ROUTE_OTHER = CAREERS + "/careers#/jobs/43"
GENERIC_FORM = "https://jobs.a50-ats.test/example-robotics/44/apply"
BRAND_FORM = "https://jobs.a50-ats.test/example-robotics/45/apply"
BOARD_MTS = "https://jobs.a50-ats.test/example-robotics?team=research"
MTS = "https://jobs.a50-ats.test/example-robotics/46/application"
EMBED = CAREERS + "/open-roles"
SCRIPTED = CAREERS + "/jobs/44/apply"
EXPIRED = AGGREGATOR + "/expired"
MANAGER_BELOW = (
    '- heading "Applied Robotics Engineering Manager" [level=2]\n'
    '- textbox "Full name" [ref=e7]\n- button "Submit application" [ref=e8]'
)
ROUND_4_PAGES = {
    FORM: PAGES[FORM] + '\n- link "All jobs" [ref=e15]',
    ROUTE: f'- heading "{TITLE}" [level=1]\n- link "All jobs" [ref=e21]\n'
    '- button "Submit application" [ref=e6]',
    ROUTE_LIST: '- heading "Jobs" [level=1]\n'
    '- link "Applied Robotics Engineering Manager" [ref=e22]',
    ROUTE_OTHER: PAGES[MANAGER],
    WIZARD + "#apply": TRAIL_PAGES[WIZARD],
    GENERIC_FORM: '- heading "Application form" [level=1]\n' + MANAGER_BELOW,
    BRAND_FORM: '- heading "Example Robotics" [level=1]\n' + MANAGER_BELOW,
    SCRIPTED: '- heading "Application form" [level=1]\n' + MANAGER_BELOW,
    BOARD_MTS: '- heading "Open roles at Example Robotics" [level=1]\n'
    f'- link "{TITLE}" [ref=e4]\n- link "Member of Technical Staff" [ref=e20]',
    MTS: '- heading "Member of Technical Staff" [level=1]\n- textbox "Full name" [ref=e7]\n'
    '- button "Submit application" [ref=e8]',
    # A Greenhouse embed: the parent page keeps its own h1, the role's sits in the iframe.
    EMBED + "?gh_jid=42": '- heading "Careers at Example Robotics" [level=1]\n'
    '- link "All roles" [ref=e16]\n- iframe [ref=e17]:\n'
    f'  - heading "{TITLE}" [level=1]\n  - textbox "Full name" [ref=e7]\n'
    '  - button "Submit application" [ref=e6]',
    EMBED: '- heading "Careers at Example Robotics" [level=1]\n- iframe [ref=e17]:\n'
    f'  - link "{TITLE}" [ref=e18]\n'
    '  - link "Applied Robotics Engineering Manager" [ref=e19]',
    EMBED + "?gh_jid=43": '- heading "Careers at Example Robotics" [level=1]\n'
    '- iframe [ref=e17]:\n  - heading "Applied Robotics Engineering Manager" [level=1]\n'
    '  - textbox "Full name" [ref=e7]\n  - button "Submit application" [ref=e8]',
}
ROUND_4_GOES = {
    "e15": BOARD,
    "e16": EMBED,
    "e18": EMBED + "?gh_jid=42",
    "e19": EMBED + "?gh_jid=43",
    "e20": MTS,
    "e21": ROUTE_LIST,
    "e22": ROUTE_OTHER,
}


@pytest.fixture
def round4(trail: None, monkeypatch: pytest.MonkeyPatch) -> None:
    for url, page in ROUND_4_PAGES.items():
        monkeypatch.setitem(PAGES, url, page)
    for ref, url in ROUND_4_GOES.items():
        monkeypatch.setitem(GOES, ref, url)
    monkeypatch.setitem(REDIRECTS, EXPIRED, MANAGER)


async def refused_both_ways(one: applier.ApplySession) -> None:
    """The send of the page reached is refused in One click Apply; apply_ready on the review
    lease."""
    if one.review:
        _, error = await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        assert not error
        text, error = one.ready_at("e8", [])
        assert error
        assert "check the title on this page" in text
        assert one.ready is None
    else:
        refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
        assert refused["error"] == "role_unchecked"
        assert not one.armed


@pytest.mark.parametrize("review", [False, True])
def test_a_route_in_the_fragment_is_part_of_the_address(round4: None, review: bool) -> None:
    """Review round 4, blocking 1: a careers app that routes by the fragment puts every role
    under one path; the list at `#/jobs` and another role at `#/jobs/43` are other pages."""
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = ROUTE

    async def agent() -> None:
        await open_and_read(one, ROUTE)
        assert one.role_refusal() == ""
        await one.interact("browser_click", {"ref": "e21"})
        assert one.url == ROUTE_LIST
        await one.interact("browser_click", {"ref": "e22"})
        assert one.url == ROUTE_OTHER
        await refused_both_ways(one)
        await open_and_read(one, ROUTE)
        assert one.role_refusal() == ""  # the posting's own route, read again

    run(agent())
    assert site.received == []


def test_an_anchor_in_the_fragment_stays_aside(round4: None) -> None:
    one = session(Site())
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        await open_and_read(one, WIZARD + "#apply")
        assert one.role_refusal() == ""

    run(agent())


@pytest.mark.parametrize(
    ("checked", "url", "same"),
    [
        (ROUTE, ROUTE, True),
        (ROUTE, ROUTE + "/", True),
        (ROUTE, CAREERS + "/careers/#/jobs/42", True),
        (ROUTE, ROUTE + "?ref=feed", True),
        (ROUTE, CAREERS + "/careers?ref=feed#/jobs/42", True),
        (ROUTE, CAREERS + "/careers#/jobs/%34%32", True),
        (ROUTE, ROUTE_OTHER, False),
        (ROUTE, ROUTE_LIST, False),
        (ROUTE, CAREERS + "/careers", False),
        (ROUTE, CAREERS + "/careers#apply", False),
        (ROUTE, CAREERS + "/careers#!/jobs/42", False),
        (ROUTE, CAREERS + "/careers#/jobs/42/apply", False),
        (CAREERS + "/careers#!/jobs/42", CAREERS + "/careers#!/jobs/42/", True),
        (CAREERS + "/careers#!/jobs/42", CAREERS + "/careers#!/jobs/43", False),
        (CAREERS + "/careers#/jobs?id=42", CAREERS + "/careers#/jobs?id=42&tab=apply", True),
        (CAREERS + "/careers#/jobs?id=42", CAREERS + "/careers#/jobs?id=43", False),
        (CAREERS + "/careers#/jobs?id=42", CAREERS + "/careers#/jobs", False),
        (POSTING_PATH, POSTING_PATH + "#apply", True),
        (POSTING_PATH, POSTING_PATH + "#section-2", True),
        (POSTING_PATH, POSTING_PATH + "#", True),
        (POSTING_PATH, POSTING_PATH + "#/", True),
        (POSTING_PATH, POSTING_PATH + "#!", True),
        (POSTING_PATH, POSTING_PATH + "#!/", True),
        (POSTING_PATH, POSTING_PATH + "#/jobs/43", False),
        (POSTING_PATH, POSTING_PATH + "#!/jobs/43", False),
    ],
)
def test_a_route_fragment_is_matched_as_a_path(checked: str, url: str, same: bool) -> None:
    found = applier.address_of(checked)
    assert found is not None
    assert applier.same_page(url, found) is same


PROBES = {
    # (a) the posting's form, "All jobs" by a click, the Manager's form under a generic h1
    "a": (FORM, [("open", FORM), ("click", "e15"), ("click", "e5")], GENERIC_FORM),
    # (b) the closed posting's landing on the board, then the same form
    "b": (CLOSED, [("open", CLOSED), ("click", "e5")], GENERIC_FORM),
    # (c) the board's check, then the Manager's form whose h1 is the employer's name
    "c": (LISTING, [("open", BOARD), ("check", TITLE), ("click", "e5")], BRAND_FORM),
    # (d) a Greenhouse embed: the bare board, then another gh_jid, under the parent's h1
    "d": (EMBED + "?gh_jid=42", [("open", EMBED + "?gh_jid=42"), ("click", "e16"),
                                 ("click", "e19")], EMBED + "?gh_jid=43"),
    # (e) a board whose other role is "Member of Technical Staff"
    "e": (FORM, [("open", FORM), ("click", "e15"), ("click", "e20")], MTS),
}  # fmt: skip


@pytest.mark.parametrize("review", [False, True])
@pytest.mark.parametrize("probe", sorted(PROBES))
def test_a_page_that_lists_roles_passes_nothing_on(
    round4: None, monkeypatch: pytest.MonkeyPatch, probe: str, review: bool
) -> None:
    """Review round 4, blocking 2: a board never joins the trail, so the role a click opens
    from it is checked on its own page, whatever its main heading."""
    posting, steps, reached = PROBES[probe]
    monkeypatch.setitem(GOES, "e5", reached if probe in "abc" else GOES["e5"])
    if probe == "e":
        monkeypatch.setitem(GOES, "e15", BOARD_MTS)
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = posting

    async def agent() -> None:
        for act, value in steps:
            if act == "open":
                await open_and_read(one, value)
            elif act == "check":
                assert said(one.role_check(value))["same_role"] is True
            else:
                await one.interact("browser_click", {"ref": value})
        assert one.url == reached
        await refused_both_ways(one)

    run(agent())
    assert site.received == []


@pytest.mark.parametrize(
    ("page", "lists"),
    [
        (PAGES[BOARD], True),
        (TRAIL_PAGES[GH], True),
        (ROUND_4_PAGES[EMBED], True),  # the board inside an iframe
        (ROUND_4_PAGES[BOARD_MTS], True),
        (TRAIL_PAGES[WIZARD] + '\n- link "Senior Applied Robotics Engineer" [ref=e23]', True),
        (f'- link "{TITLE}" [ref=e1]\n- link "{TITLE}" [ref=e2]', True),
        ('- link "Softwareentwickler (m/w/d)" [ref=e1]\n- link "Data Scientist" [ref=e2]', True),
        ('- link "Robotics Engineers" [ref=e1]\n- link "Office Managers" [ref=e2]', True),
        (
            '- list:\n  - listitem:\n    - link "Applied Robotics Engineer Paris Full-time" '
            '[ref=e1]:\n      - heading "Applied Robotics Engineer" [level=3]\n'
            '  - listitem:\n    - link "Data Scientist Remote" [ref=e2]',
            True,
        ),
        (TRAIL_PAGES[WIZARD], False),  # one role link: the posting's page with a similar job
        (TRAIL_PAGES[STEP_1], False),  # a wizard's step
        (TRAIL_PAGES[STEP_2], False),
        (PAGES[FORM], False),
        (f'- heading "{TITLE}" [level=1]\n- link "{TITLE}" [ref=e1]', False),
        ('- link "Careers" [ref=e1]\n- link "Engineering" [ref=e2]\n- link "Life" [ref=e3]', False),
        ('- link "Become a member" [ref=e1]\n- link "Our partners" [ref=e2]', False),
        ('- button "Data Engineer" [ref=e1]\n- button "Data Scientist" [ref=e2]', False),
        ('- heading "Data Engineer" [level=3]\n- heading "Data Scientist" [level=3]', False),
        ("", False),
    ],
)
def test_a_page_lists_roles_with_two_role_links(page: str, lists: bool) -> None:
    assert applier.lists_roles(page, POSTING) is lists


@pytest.mark.parametrize("review", [False, True])
def test_the_posting_s_own_page_with_similar_jobs_passes_its_apply_on(
    round4: None, monkeypatch: pytest.MonkeyPatch, review: bool
) -> None:
    """The one exception to a list: the posting's own address, whose "Similar jobs" block
    must not stop its Apply."""
    similar = '\n- link "Senior Applied Robotics Engineer" [ref=e23]'
    monkeypatch.setitem(PAGES, WIZARD, TRAIL_PAGES[WIZARD] + similar)
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        assert applier.lists_roles(one.page, one.posting)
        assert not one.listing
        await one.interact("browser_click", {"ref": "e10"})
        await one.interact("browser_type", {"ref": "e7", "text": "Adaline Example"})
        await one.interact("browser_click", {"ref": "e11"})
        assert one.role_refusal() == ""
        if review:
            one.ready_at("e6", [])
            assert one.ready is not None
        else:
            _, error = await one.interact("browser_click", {"ref": "e6"})
            assert not error

    run(agent())
    assert site.received == ([] if review else [STEP_2])
    assert one.roles == {}


@pytest.mark.parametrize("review", [False, True])
def test_a_landing_whose_heading_names_another_role_is_not_checked(
    round4: None, review: bool
) -> None:
    """Review round 4, follow up: an expired ad redirected to another role's form."""
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = EXPIRED

    async def agent() -> None:
        await open_and_read(one, EXPIRED)
        assert one.url == MANAGER
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host="jobs.a50-ats.test")
        await refused_both_ways(one)

    run(agent())
    assert site.received == []


def test_a_script_that_moves_the_page_starts_an_unchecked_trail(round4: None) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        site.page = SCRIPTED  # the script's location.assign, on the same host
        _, error = await one.interact(
            "browser_evaluate", {"function": "() => location.assign('/jobs/44/apply')"}
        )
        assert not error
        assert one.url == SCRIPTED
        await refused_both_ways(one)

    run(agent())
    assert site.received == []


def test_a_script_on_a_checked_page_keeps_its_check(round4: None) -> None:
    site = Site()
    one = session(site)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        await one.interact("browser_click", {"ref": "e10"})
        await one.interact("browser_click", {"ref": "e11"})
        _, error = await one.interact("browser_evaluate", {"function": "() => scrollTo(0, 0)"})
        assert not error
        assert one.role_refusal() == ""

    run(agent())


@pytest.mark.parametrize("review", [False, True])
def test_an_act_that_fails_leaves_the_page_unchecked(round4: None, review: bool) -> None:
    """A click that moved the page then timed out: the page reached is not read, so it is not
    the last page read's either."""
    site = Site()
    site.fails["e12"] = "timeout"
    one = session(site, review=review)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        assert one.role_refusal() == ""
        _, error = await one.interact("browser_click", {"ref": "e12"})
        assert error
        assert site.page == SIMILAR
        assert one.role_refusal() == applier.ROLE_UNCHECKED.format(host=CAREERS[8:])
        if not review:
            refused = said_error(await one.interact("browser_click", {"ref": "e8"}))
            assert refused["error"] == "role_unchecked"

    run(agent())
    assert site.received == []


def test_a_refusal_before_the_act_keeps_the_page_s_check(round4: None) -> None:
    site = Site()
    site.fails["e12"] = "stale_ref"
    one = session(site)
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        _, error = await one.interact("browser_click", {"ref": "e12"})
        assert error
        assert one.role_refusal() == ""

    run(agent())


# --- review round 5: the posting's own page as a list, a list that loads late ---------------

CLOSED_EMBED = (
    '- heading "Careers at Example Robotics" [level=1]\n- iframe [ref=e17]:\n'
    '  - heading "The job you are looking for is no longer open." [level=1]\n'
    '  - link "Forward Deployed Engineer" [ref=e3]\n'
    '  - link "Applied Robotics Engineering Manager" [ref=e19]'
)
CLOSED_WIZARD = (
    '- heading "This job is no longer available" [level=1]\n'
    '- heading "Open positions" [level=2]\n- link "Forward Deployed Engineer" [ref=e3]\n'
    '- link "Applied Robotics Engineering Manager" [ref=e12]'
)
EMBED_LOADING = '- heading "Careers at Example Robotics" [level=1]\n- iframe [ref=e17]'
EMBED_LANDING = CAREERS + "/apply/42"


@pytest.mark.parametrize("review", [False, True])
@pytest.mark.parametrize("probe", ["P1", "P1b"])
def test_a_closed_posting_s_own_page_that_lists_roles_passes_nothing_on(
    round4: None, monkeypatch: pytest.MonkeyPatch, probe: str, review: bool
) -> None:
    """Review round 5, blocking 1: a closed posting that stays on its own address and shows the
    employer's open roles there is a list, so the role a click opens from it is checked on its
    own page, whatever its main heading."""
    if probe == "P1":
        posting, ref, reached = EMBED + "?gh_jid=42", "e19", EMBED + "?gh_jid=43"
        monkeypatch.setitem(PAGES, posting, CLOSED_EMBED)
    else:
        posting, ref, reached = WIZARD, "e12", SIMILAR
        monkeypatch.setitem(PAGES, WIZARD, CLOSED_WIZARD)
        monkeypatch.setitem(PAGES, SIMILAR, ROUND_4_PAGES[GENERIC_FORM])
    site = Site()
    one = session(site, review=review)
    one.posting["url"] = posting

    async def agent() -> None:
        await open_and_read(one, posting)
        assert one.listing
        assert one.role_refusal() == ""  # the posting's own address keeps its own check
        await one.interact("browser_click", {"ref": ref})
        assert one.url == reached
        await refused_both_ways(one)

    run(agent())
    assert site.received == []


@pytest.mark.parametrize("review", [False, True])
@pytest.mark.parametrize("probe", ["P2", "P2b"])
def test_a_page_whose_list_loads_late_leaves_the_trail(
    round4: None, monkeypatch: pytest.MonkeyPatch, probe: str, review: bool
) -> None:
    """Review round 5, blocking 2: the embed's board is first read while its iframe is empty,
    so it joins the trail; the read that shows its list takes it off, and another gh_jid under
    its path inherits nothing."""
    site = Site()
    site.loading[EMBED] = [EMBED_LOADING]
    if probe == "P2b":
        monkeypatch.setitem(REDIRECTS, EMBED_LANDING, EMBED)
    posting = EMBED + "?gh_jid=42" if probe == "P2" else EMBED_LANDING
    one = session(site, review=review)
    one.posting["url"] = posting

    async def agent() -> None:
        await one.navigate(posting)
        if probe == "P2":
            await one.snapshot()
            await one.interact("browser_click", {"ref": "e16"})
        assert one.url == EMBED
        assert one.page == EMBED_LOADING
        assert one.role_refusal() == ""  # it joined the trail while it listed nothing
        await one.snapshot()
        assert one.listing
        assert applier.address_of(EMBED) not in one.trail
        await one.interact("browser_click", {"ref": "e19"})
        assert one.url == EMBED + "?gh_jid=43"
        await refused_both_ways(one)

    run(agent())
    assert site.received == []


@pytest.mark.parametrize(
    ("page", "shows"),
    [
        (PAGES[FORM], True),
        (TRAIL_PAGES[WIZARD], True),
        (ROUND_4_PAGES[EMBED + "?gh_jid=42"], True),  # the role's h1 in the iframe
        (f'- heading "Open roles" [level=1]\n- heading "{TITLE}" [level=3]', True),
        (f'- heading "Apply for {TITLE}" [level=2]', True),
        (f'- heading "{TITLE.upper()}, Paris" [level=2]', True),
        (CLOSED_EMBED, False),
        (CLOSED_WIZARD, False),
        (PAGES[BOARD], False),  # the title as a link, not a heading
        (f'- heading "Senior {TITLE}" [level=1]', False),
        (f'- heading "{TITLE} Manager" [level=2]', False),
        (f'- paragraph "{TITLE}"', False),
        (f'- button "{TITLE}" [ref=e1]', False),
        ("", False),
    ],
)
def test_the_posting_s_page_shows_its_role_in_a_heading(page: str, shows: bool) -> None:
    assert applier.shows_role(page, POSTING) is shows


@pytest.mark.parametrize(
    ("page", "listing"),
    [
        (CLOSED_EMBED, True),
        (CLOSED_WIZARD, True),  # two role links and no heading of its title: a list
        (TRAIL_PAGES[WIZARD] + '\n- link "Senior Applied Robotics Engineer" [ref=e23]', False),
        (TRAIL_PAGES[WIZARD], False),
    ],
)
def test_the_posting_s_own_address_is_a_list_only_without_its_role(
    round4: None, monkeypatch: pytest.MonkeyPatch, page: str, listing: bool
) -> None:
    monkeypatch.setitem(PAGES, WIZARD, page)
    one = session(Site())
    one.posting["url"] = WIZARD

    async def agent() -> None:
        await open_and_read(one, WIZARD)
        assert one.listing is listing
        assert one.role_refusal() == ""

    run(agent())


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
