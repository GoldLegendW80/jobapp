"""The first review of the board follow (PR 742): a form is never read as a listing, a feed's
employer address is checked and followed like an Apply link, and a board's own Apply redirect
never ends `failed`. Invented pages and the fake forms only; no real job site."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import boards, linkedin, service
from app.apply.models import Application, ApplicationEvent, Mode, State
from app.jobs.feeds import himalayas
from app.jobs.models import Job
from tests.apply.a4_support import Spec
from tests.apply.a8b_support import CustomForm, ScriptedFormAgent
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, fill, located, services, started
from tests.apply.test_a6_gate import stub
from tests.apply.test_board_links import LISTING, Board, kinds, listing, on_board, stubbed

__all__ = ["stub", "stubbed"]

EMPLOYER_PAGE = "https://careers.acme-robotics.fr/jobs/12/apply"
HELLOWORK = "https://www.hellowork.com/fr-fr/emplois/12345.html"


def employer_form() -> str:
    """An employer's form as a snapshot: a search box, names, an e-mail and a "Postuler"
    submit, no file field."""
    lines = [
        '- heading "Ingenieur IA" [level=1] [ref=e1]',
        '- textbox "Rechercher une offre" [ref=e2]',
        '- textbox "Prenom" [ref=e3]',
        '- textbox "Nom" [ref=e4]',
        '- textbox "Email" [ref=e5]',
        '- button "Postuler" [ref=e9]',
    ]
    return "\n".join(lines)


# --- 1. a form is never a listing ----------------------------------------------------------------


@pytest.mark.parametrize("url", [EMPLOYER_PAGE, HELLOWORK, LISTING])
def test_a_file_less_form_with_a_postuler_submit_is_no_listing(url: str) -> None:
    assert boards.listing_hop(employer_form(), url, None) is None


def test_an_inline_form_with_its_apply_link_is_still_a_form() -> None:
    page = employer_form() + '\n- link "Postuler" [ref=e10]:\n  - /url: /apply/out/1'
    assert boards.listing_hop(page, HELLOWORK, None) is None


def test_search_alert_and_cookie_boxes_are_no_form() -> None:
    page = "\n".join(
        [
            "- search [ref=e1]:",
            '  - textbox "Quoi" [ref=e2]',
            '  - textbox "Ou" [ref=e3]',
            '- textbox "Location" [ref=e4]',
            '- textbox "Recevoir les alertes emploi" [ref=e5]',
            '- checkbox "Accept cookies" [ref=e6]',
            '- link "Postuler" [ref=e7]:',
            "  - /url: https://careers.acme-robotics.fr/jobs/12/apply",
        ]
    )
    assert boards.listing_hop(page, HELLOWORK, None) == boards.Hop(EMPLOYER_PAGE)


def postuler_form() -> CustomForm:
    return CustomForm(
        [[Spec("Prenom", "text", True), Spec("Nom", "text", True), Spec("Email", "text", True)]],
        submit="Postuler",
    )


SCRIPT = [
    ("fill_field", "Prenom"),
    ("fill_field", "Nom"),
    ("fill_field", "Email"),
    ("designate_submit", "Postuler"),
]


@pytest.mark.parametrize("board_host", [False, True])
def test_a_postuler_form_is_filled_not_stopped_as_a_listing(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str, board_host: bool
) -> None:
    """The review's two cases: a file-less employer form whose submit is "Postuler", and the
    same form inline on a job board's host (HelloWork): both are filled and designated."""
    url = HELLOWORK if board_host else stub + "/forms/a8/custom/acme-robotics/postuler.html"
    db.execute(sa.update(Job).where(Job.id == person_a.posting_id).values(url=url))
    db.commit()
    app_id = started(db, person_a)
    form = postuler_form()
    agent = ScriptedFormAgent(SCRIPT)
    state = fill(services(factory, form, None, None, stub_base=stub, form_agent=agent), app_id)
    found = application(db, app_id)
    assert found.needs != boards.NO_LINK
    assert "board_link" not in kinds(db, app_id)
    assert state == "ready", (state, found.needs)
    assert form.submit_clicks == 0


# --- 2. a feed's employer address ----------------------------------------------------------------


OWN = "https://careers.example-cloud.example/apply/genai-engineer"


@pytest.mark.parametrize(
    "value",
    [
        "https://www.welcometothejungle.com/fr/companies/x/jobs/y",
        "https://www.indeed.fr/viewjob?jk=1",
        "https://www.arbeitnow.com/jobs/1",
        "https://www.linkedin.com/jobs/view/123",
        "https://lnkd.in/abc",
        "https://10.0.0.5/apply",
        "https://127.0.0.1/apply",
        "https://intranet.corp.internal/apply",
        "https://localhost/apply",
        "http://careers.example-cloud.example/apply",
        "https://careers.example-cloud.example:8443/apply",
        "https://user:pw@careers.example-cloud.example/apply",
        "https://himalayas.app/companies/x/jobs/y",
        "https://careers.example-cloud.example/login",
    ],
)
def test_a_feed_employer_address_is_checked_like_an_apply_link(value: str) -> None:
    assert himalayas.employer_url(value) is None
    assert not boards.employer_address(value)


def test_an_employer_own_address_is_kept() -> None:
    assert himalayas.employer_url(OWN) == OWN


def from_feed(db: Session, person: Person, apply_url: str) -> None:
    db.execute(
        sa.update(Job)
        .where(Job.id == person.posting_id)
        .values(url="https://himalayas.app/companies/x/jobs/y", apply_url=apply_url)
    )
    db.commit()


def begun(db: Session, person: Person, mode: Mode) -> Application:
    located(db, person)
    started_ = service.start(db, person.user_id, person.posting_id, mode, False, now=AT)
    return started_.application


def handed(db: Session, app_id: uuid.UUID) -> list[Any]:
    return list(
        db.scalars(
            sa.select(ApplicationEvent.data).where(
                ApplicationEvent.application_id == app_id,
                ApplicationEvent.kind == "sent_to_review",
            )
        )
    )


@pytest.mark.parametrize("mode", [Mode.direct, Mode.full_auto])
def test_another_site_from_a_feed_is_review_first(
    db: Session, person_a: Person, mode: Mode
) -> None:
    other = "https://careers.other-company.example/jobs/12"
    from_feed(db, person_a, other)
    found = begun(db, person_a, mode)
    assert (found.form_url, found.mode) == (other, Mode.review)
    assert handed(db, found.id) == [{"code": linkedin.NOT_OWN_COMPANY}]


def test_the_company_own_form_from_a_feed_keeps_one_click(
    db: Session, person_a: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = "https://careers.example-robotics.example/jobs/12"
    from_feed(db, person_a, own)
    seen: list[tuple[str, str]] = []

    def own_company(company: str, url: str) -> bool:
        seen.append((company, url))
        return True

    monkeypatch.setattr(linkedin, "own_company", own_company)
    found = begun(db, person_a, Mode.direct)
    assert (found.form_url, found.mode) == (own, Mode.direct)
    assert [url for _, url in seen] == [own]
    assert handed(db, found.id) == []


def test_a_stored_address_that_fails_the_checks_is_never_opened(
    db: Session, person_a: Person
) -> None:
    from_feed(db, person_a, "https://www.linkedin.com/jobs/view/123")
    found = begun(db, person_a, Mode.direct)
    assert found.form_url == "https://himalayas.app/companies/x/jobs/y"


# --- 3. a board's own Apply redirect -------------------------------------------------------------


OUT = "https://www.arbeitnow.com/apply/out/123"


class Redirecting(Board):
    """The board's `/apply/out/123` redirects off the lease's hosts: browserd stops it and says
    where it went (`blocked`), or says nothing."""

    def __init__(self, pages: dict[str, str], target: str | None) -> None:
        super().__init__(pages)
        self.target = target

    async def navigate(self, url: str) -> dict[str, Any]:
        if url == OUT:
            self._log("navigate", url=url)
            refusal: dict[str, Any] = {"ok": False, "error": "host_not_allowed", "url": LISTING}
            if self.target is not None:
                refusal["blocked"] = self.target
            return refusal
        return await super().navigate(url)


def test_a_board_redirect_is_followed_to_where_it_went(
    db: Session, factory: sessionmaker[Session], person_a: Person, stubbed: str
) -> None:
    form = on_board(db, person_a)
    app_id = started(db, person_a)
    board = Redirecting({LISTING: listing(("Apply now", "/apply/out/123"))}, form)
    assert fill(services(factory, board, stub_base=stubbed), app_id) == "queued"
    assert application(db, app_id).form_url == OUT
    assert fill(services(factory, board, stub_base=stubbed), app_id) == "queued"
    found = application(db, app_id)
    assert (found.state, found.form_url, found.ats) == (State.queued, form, "ashby")
    assert kinds(db, app_id).count("board_link") == 2
    assert [c for c in board.calls if c[0] == "click"] == []


@pytest.mark.parametrize("target", [None, "https://127.0.0.1/apply", "https://www.linkedin.com/x"])
def test_a_board_redirect_that_cannot_be_followed_is_a_stop_with_actions(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stubbed: str,
    target: str | None,
) -> None:
    on_board(db, person_a)
    app_id = started(db, person_a, Mode.direct)
    board = Redirecting({LISTING: listing(("Apply now", "/apply/out/123"))}, target)
    assert fill(services(factory, board, stub_base=stubbed), app_id) == "queued"
    assert fill(services(factory, board, stub_base=stubbed), app_id) == "needs_person"
    found = application(db, app_id)
    assert (found.state, found.needs, found.form_url) == (State.needs_person, boards.NO_LINK, OUT)
    assert found.state is not State.failed


def test_a_redirect_off_the_list_elsewhere_still_fails_as_before(
    db: Session, factory: sessionmaker[Session], person_a: Person, stubbed: str
) -> None:
    """Only a board's link is resolved this way; an employer address that leaves its host is
    the failure it always was (its retries, then the person)."""
    url = "https://careers.acme-robotics.fr/jobs/12/apply"
    db.execute(sa.update(Job).where(Job.id == person_a.posting_id).values(url=url))
    db.commit()
    app_id = started(db, person_a)

    class Away(Redirecting):
        async def navigate(self, address: str) -> dict[str, Any]:
            return {"ok": False, "error": "host_not_allowed", "blocked": "https://x.example/"}

    state = fill(services(factory, Away({}, None), stub_base=stubbed), app_id)
    assert state in ("queued", "failed")
    assert "board_link" not in kinds(db, app_id)
