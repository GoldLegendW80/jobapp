"""A traced step act before a sign in wall is not a send (apply A34, issue #951), on a real
Postgres and the fake sites of A19, A20 and A25: the assistant's run on Review first's lease
(Review first's, A20, and Full auto's on a form no adapter knows, A32) ends `failed` with its
report, not `submit_unknown`, only when each step act browserd traced came before an ask for a
sign in or an account at which the run had put nothing in any form, on the same site as each
step act's page, every step act's button named a step or a posting's view, and the agent
reported failed or closed with no send clicked (`applier.before_a_wall`). Every other end after
a traced step act stays maybe sent (A20's `sent_before_confirm`), never sent again by the app;
one row of A34's table in tasks/apply/todo.md per test. No browser, no model, no company."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, gate
from app.apply.models import ApplicationAnswer, Mode, State
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events
from tests.apply.test_a13_full_auto import turn_on
from tests.apply.test_a19_applier import POSTING
from tests.apply.test_a20_review_first import ticked
from tests.apply.test_a25_review_first import AskStep
from tests.apply.test_a25_waits import AskSite, go_apply, svc
from tests.apply.test_a32_full_auto_assistant import started, taken

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "browser"))
try:  # browserd's step phrases, which the api's reader of a step act's button copies
    from browserd import detect
except ImportError:  # the repository root is not mounted here
    detect = None  # type: ignore[assignment]

WALL = "This site's sign in page takes only its own accounts. Sign in there, please."
# The assistant's report of the production run of 2026-11-30, its site's words left out.
REPORT = (
    "I could not reach an application form. The View job button did nothing, and the Login "
    "page only accepts the site's own accounts. I filled nothing and sent nothing."
)
MAYBE_SENT = (State.submit_unknown, "sent_before_confirm")


class Wall(AskStep):
    """A20's review lease whose button e6, `label` on the posting page (View job), browserd
    traces (`step_submit`) and does nothing, with browserd's ask on the tab's host `host`.
    `back`: the person takes the browser over during the ask and gives it back, and the next
    call says so (`person_used`); `used`: what the ask's begin says of a take over since the
    run's last call."""

    def __init__(
        self,
        *,
        back: bool = True,
        used: bool | None = False,
        label: str = "View job",
        host: str = "jobs.example.org",
    ) -> None:
        super().__init__({1: self._give_back} if back else None)
        self.used_at_begin, self.used_next = used, False
        self.label, self.host = label, host

    def _give_back(self, _: AskSite) -> None:
        self.where, self.used_next = "back", True

    async def ask_begin(
        self, left_s: int, ask: str = "", code: bool = False
    ) -> tuple[str, bool | None]:
        await super().ask_begin(left_s, ask, code)
        return self.host, self.used_at_begin

    def text(self) -> str:
        if self.page != POSTING:
            return super().text()
        named = f' "{self.label}"' if self.label else ""
        return f'- link "Apply" [ref=e1]\n- button{named} [ref=e6]'

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if self.used_next and self.where == "back":
            self.used_next = False
            return {"ok": False, "error": "person_used"}
        return super().act(name, args, capability)


def agent(
    *,
    fill_first: bool = False,
    kind: str = "signin",
    step_after: bool = False,
    outcome: str = "failed",
    sent: str | None = "no",
) -> Any:
    """Opens the posting, clicks its View job (a traced step act that does nothing), asks the
    person, reads the page once they are back, then reports. `fill_first`: types a field before
    the step act; `step_after`: one more traced step act after the ask."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        if fill_first:
            await session.interact("browser_type", {"ref": "e8", "text": "One month"})
        await session.interact("browser_click", {"ref": "e6"})
        go.said = await session.ask_person(kind, WALL)  # type: ignore[attr-defined]
        if session.stopped:
            return applier.Ran(5, 1)
        await session.snapshot()
        if step_after:
            await session.interact("browser_click", {"ref": "e6"})
        session.finish(outcome, REPORT, session.url if outcome == "submitted" else "", sent=sent)
        return applier.Ran(5, 1)

    return go


def no_ask(*, sent: str = "no") -> Any:
    """A traced step act with nothing filled and no ask after it, then failed with `sent`."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        go.briefs.append(json.loads(message))  # type: ignore[attr-defined]
        await session.navigate(go.briefs[-1]["posting"]["url"])  # type: ignore[attr-defined]
        await session.interact("browser_click", {"ref": "e6"})
        await session.snapshot()
        session.finish("failed", REPORT, "", sent=sent)
        return applier.Ran(5, 1)

    go.briefs = []  # type: ignore[attr-defined]
    return go


def assistant_item(db: Session, factory: sessionmaker[Session], person: Person) -> uuid.UUID:
    """A Full auto Like on a form no adapter knows, handed to the assistant (A32)."""
    turn_on(db, person)
    app_id = started(db, person)
    taken(factory, app_id)
    return app_id


def item(db: Session, factory: sessionmaker[Session], person: Person, mode: Mode) -> uuid.UUID:
    return assistant_item(db, factory, person) if mode is Mode.full_auto else ticked(db, person)


def ended(db: Session, app_id: uuid.UUID) -> tuple[State, str | None]:
    found = application(db, app_id)
    return found.state, found.error_code


def trail(db: Session, app_id: uuid.UUID) -> list[tuple[str, dict[str, Any]]]:
    read = ("agent_step_submit", "agent_asked", "agent_goes_on", "person_used", "agent_done")
    return [(e.kind, e.data or {}) for e in events(db, app_id) if e.kind in read]


# --- not a send: the run's report ends it -------------------------------------------------------


@pytest.mark.parametrize("mode", [Mode.full_auto, Mode.review])
def test_the_production_run_ends_failed_with_its_report(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode
) -> None:
    """Row 1: the run of 2026-11-30, as its events read: a traced step act, a sign in asked with
    nothing filled, the person's take over given back, then the agent's failed with `sent` no."""
    app_id = item(db, factory, person_a, mode)
    site = Wall()
    assert go_apply(svc(factory, site, agent()), app_id) == State.failed.value
    assert ended(db, app_id) == (State.failed, "agent_failed")
    assert trail(db, app_id) == [
        (applier.STEP_SENT, {}),
        ("agent_asked", {"kind": "signin", "filled": 0}),
        ("agent_goes_on", {"how": "browser"}),
        ("person_used", {}),
        ("agent_done", {"outcome": "failed", "code": None, "sent": "no"}),
    ]
    report = db.get(ApplicationAnswer, (app_id, applier.REPORT_KEY))
    assert report is not None
    assert report.value["summary"] == REPORT
    assert site.gate_clicks == []
    assert site.submissions == []
    # The person's Apply after it is a new application, whose run reads no earlier send.
    again = ticked(db, person_a)
    assert again != app_id
    script = no_ask()
    go_apply(svc(factory, Wall(), script), again)
    assert "earlier_send" not in script.briefs[0]


@pytest.mark.parametrize("back", [True, False])
def test_an_account_asked_ends_failed_whether_or_not_the_person_came(
    db: Session, factory: sessionmaker[Session], person_a: Person, back: bool
) -> None:
    """Row 2: an account page in place of the sign in, the person's answer typed in the app or
    their take over."""
    app_id = ticked(db, person_a)

    def answered(_: AskSite) -> None:
        with factory() as s:
            applier.answer_question(s, person_a.user_id, app_id, "I have none.", False, AT)
            s.commit()

    site = Wall(back=back)
    if not back:
        site.hooks = {1: answered}
    assert go_apply(svc(factory, site, agent(kind="account")), app_id) == State.failed.value
    assert ended(db, app_id) == (State.failed, "agent_failed")


def test_a_closed_posting_after_the_wall_ends_posting_closed(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 3."""
    app_id = ticked(db, person_a)
    script = agent(outcome="posting_closed")
    assert go_apply(svc(factory, Wall(), script), app_id) == State.posting_closed.value
    assert ended(db, app_id) == (State.posting_closed, "posting_closed")


# --- maybe sent: every other end after a traced step act ----------------------------------------


@pytest.mark.parametrize("mode", [Mode.full_auto, Mode.review])
def test_a_step_act_after_a_field_was_filled_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode
) -> None:
    """Row 4: the ask's `filled` is 1, so the step act may have sent what was typed."""
    app_id = item(db, factory, person_a, mode)
    assert go_apply(svc(factory, Wall(), agent(fill_first=True)), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT
    asked = [data for kind, data in trail(db, app_id) if kind == "agent_asked"]
    assert asked == [{"kind": "signin", "filled": 1}]


@pytest.mark.parametrize("mode", [Mode.full_auto, Mode.review])
def test_a_step_act_with_no_wall_after_it_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode
) -> None:
    """Row 5: nothing filled, but nothing shows the site did not know the person (a one click
    apply with a saved profile sends on such a click)."""
    app_id = item(db, factory, person_a, mode)
    assert go_apply(svc(factory, Wall(), no_ask()), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


def test_a_step_act_after_the_wall_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 6: the person may have signed in during the take over, and the site then knows them."""
    app_id = ticked(db, person_a)
    assert go_apply(svc(factory, Wall(), agent(step_after=True)), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


@pytest.mark.parametrize("kind", ["code", "captcha", "confirmation_link", "other"])
def test_an_ask_that_is_no_wall_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, kind: str
) -> None:
    """Row 7: a code, a captcha, a link or another ask does not show who the site knows."""
    app_id = ticked(db, person_a)
    assert go_apply(svc(factory, Wall(), agent(kind=kind)), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


@pytest.mark.parametrize("used", [True, None])
def test_the_persons_take_over_before_the_ask_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, used: bool | None
) -> None:
    """Row 8: the ask's begin says the person used the browser before it (or cannot say), so
    the ask's `filled` is 1."""
    app_id = ticked(db, person_a)
    assert go_apply(svc(factory, Wall(used=used), agent()), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


@pytest.mark.parametrize(("outcome", "sent"), [("failed", "yes"), ("failed", "unsure"),
                                               ("submitted", None)])  # fmt: skip
def test_the_agents_word_of_a_send_after_the_wall_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, outcome: str, sent: str | None
) -> None:
    """Row 9."""
    app_id = ticked(db, person_a)
    script = agent(outcome=outcome, sent=sent)
    assert go_apply(svc(factory, Wall(), script), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


def test_nobody_in_time_at_the_wall_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 10: no report of the agent."""
    app_id = ticked(db, person_a)
    script = agent()
    assert go_apply(svc(factory, Wall(back=False), script), app_id) == "submit_unknown"
    assert script.said == (f"{applier.ENDS[applier.PERSON_LATE]} {applier.REPORT_STILL}", True)
    assert ended(db, app_id) == MAYBE_SENT


def test_a_cancel_during_the_wall_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 11: the person's Cancel during the wait, before any report."""
    app_id = ticked(db, person_a)

    def stop(_: AskSite) -> None:
        with factory() as s:
            gate.cancel(s, person_a.user_id, app_id, AT, reject=False)
            s.commit()

    site = Wall(back=False)
    site.hooks = {1: stop}
    assert go_apply(svc(factory, site, agent()), app_id) == "superseded"
    assert ended(db, app_id) == (State.submit_unknown, gate.CANCELLED_BY_PERSON)


def test_the_rule_needs_the_runs_own_step_act() -> None:
    """Row 12: a step act the session did not trace itself (an event only) is never cleared."""
    session = applier.ApplySession(None, None, None, None, review=True)  # type: ignore[arg-type]
    session.walled, session.sent = True, "no"
    assert not applier.before_a_wall(session, "failed")
    session.step_sent = True
    assert applier.before_a_wall(session, "failed")
    assert applier.before_a_wall(session, "posting_closed")
    assert not applier.before_a_wall(session, None)
    assert not applier.before_a_wall(session, "submitted")


# --- the site and the button of each step act (rounds 1 and 2 of the review) -----------------


@pytest.mark.parametrize("mode", [Mode.full_auto, Mode.review])
@pytest.mark.parametrize(
    "host", ["login.example.net", "jobs.example.org.example.net", "example.com", ""]
)
def test_a_wall_on_another_site_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: Mode, host: str
) -> None:
    """Row 13: a board that knows the person may send their saved profile on the step act, then
    lead to another site's sign in (an employer's), which says nothing of the board. A wall whose
    host browserd did not note reads the same."""
    app_id = item(db, factory, person_a, mode)
    assert go_apply(svc(factory, Wall(host=host), agent()), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


# A step act's button whose name is no step's own nor a posting's view: it may send a saved
# profile, in any language, so the run stays maybe sent (round 2: an allow list, not send words).
NAMED_OTHERWISE = [
    "Candidature simplifiée", "Candidature express", "Quick application", "I'm interested",
    "Easy Apply", "Bewerbung starten", "Solliciteer direct", "Candidatura rápida",
    "Je suis intéressé", "Postuler en un clic", "Enviar", "Invia", "Inoltra", "Verstuur",
    "Verzenden", "Indienen", "Inscribirme en esta oferta", "Reageer direct", "OK", "Start",
    "Aceptar", "続ける", "", "Continue 提交", "Next ✉", "Next \U0001fae9",
]  # fmt: skip


@pytest.mark.parametrize("label", NAMED_OTHERWISE)
def test_a_step_act_on_a_button_named_otherwise_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, label: str
) -> None:
    """Row 14: a button whose name is not a step phrase nor a posting view name may send a
    saved profile, whatever the site asks next; a button whose name the snapshot does not show
    reads the same."""
    app_id = ticked(db, person_a)
    assert go_apply(svc(factory, Wall(label=label), agent()), app_id) == "submit_unknown"
    assert ended(db, app_id) == MAYBE_SENT


@pytest.mark.parametrize(
    ("label", "host", "mode"),
    [("View job", "jobs.example.org", Mode.full_auto),
     ("View job", "jobs.example.org", Mode.review),
     ("Voir l'offre", "login.example.org", Mode.review),
     ("Continue", "accounts.example.org", Mode.full_auto), ("Next", "example.org", Mode.review),
     ("Suivant", "Jobs.Example.Org", Mode.review),
     ("Bekijk vacature", "jobs.example.org", Mode.full_auto)],
)  # fmt: skip
def test_the_production_case_on_the_same_site_ends_failed(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    label: str,
    host: str,
    mode: Mode,
) -> None:
    """Row 15: a step act of a step's own words or a posting's view, then the same site's sign
    in (its registrable domain) with nothing filled, then the agent's failed with `sent` no."""
    app_id = item(db, factory, person_a, mode)
    site = Wall(label=label, host=host)
    assert go_apply(svc(factory, site, agent()), app_id) == State.failed.value
    assert ended(db, app_id) == (State.failed, "agent_failed")
    assert site.submissions == []


# Row 14's names table: a name the rule clears is a whole step phrase of browserd or a posting's
# view name, folded (case, accents, format characters and full width letters) and spaced as
# browserd reads it; a look alike letter of another script is not plain (A35).
NAMES_A_STEP = [
    "Next", "Next step", "Continue", "Save and continue", "Save & continue",
    "Continue to next step", "Go to next step", "Review", "Review application",
    "Review my application", "Suivant", "Étape suivante", "Continuer", "Valider et continuer",
    "Enregistrer et continuer", "Weiter", "Nächster Schritt", "Naechster Schritt",
    "Speichern und weiter", "Siguiente", "Continuar", "Avanti", "Continua", "Volgende", "Verder",
    "NEXT", "  next  ", "Next →", "Suivant >", "Con\u200btinue", "Ｎｅｘｔ", "Ne\u0301xt",
    "View job", "View the job", "See the job", "Show job", "Voir l'offre", "Voir l’offre",
    "Voir l'annonce", "Stelle ansehen", "Ver oferta", "Vedi offerta", "Bekijk vacature",
]  # fmt: skip
# Everything else: an application or a send in any language, a step glued to a send, a posting
# button the list does not name, another language's step, glued words, empty, huge.
NAMES_OTHERWISE = [
    *NAMED_OTHERWISE, "I’m Interested", "EasyApply", "Apply now", "Postuler", "Candidater",
    "Jetzt bewerben", "Solicitar", "Aplicar ahora", "Candidati ora", "Mi interessa",
    "Interessiert", "Ik ben geïnteresseerd", "One-click apply", "Express",
    "Simplified application", "Send my profile", "Envoyer mon CV", "Share my profile",
    "Partager mon profil", "Submit", "Soumettre", "Envía tu candidatura", "Versturen",
    "Nu reageren", "Iscriviti", "Next and submit", "Continue to apply", "Continue application",
    "Review and submit", "Next: Submit", "Continuer ma candidature", "Weiter zur Bewerbung",
    "View job and apply", "View jobs", "ViewJob", "Nextstep", "Upload", "Add another", "Yes",
    "No", "Show more", "See the offer", "Details", "Read more", "Mehr erfahren", "Back",
    "Retour", "C\u200bandidature", "Ｃａｎｄｉｄａｔｕｒｅ", "C\u0430ndidature", "CANDIDATURE",
    "candidature-simplifiee", "Quick-Apply", "Próximo", "Dalej", "Продолжить", "   ",
    "Continue 提交", "Next 送信", "Suivant 応募する", "Continue (지원하기)", "Continuer إرسال",
    "Siguiente שלח", "Review 申请", "Next ł", "Next ✉", "Continue 📨",
    "Continue\uf1d8", "Next\ue000", "Next \U00010d50\U00010d51", "C\u043entinue",
    "Next\u1de4\u0364\u1de0\u0369", "Next\u20dd", "Next\U000e0073\U000e0065\U000e006e\U000e0064",
    "Next" + " " * 2000, "Next " * 300,
]  # fmt: skip


@pytest.mark.parametrize("name", NAMES_A_STEP)
def test_these_names_are_a_step(name: str) -> None:
    assert applier.names_a_step(name)


@pytest.mark.parametrize("name", NAMES_OTHERWISE)
def test_these_names_are_not(name: str) -> None:
    assert not applier.names_a_step(name)


def test_the_step_phrases_are_browserd_s() -> None:
    """The api's copy of browserd's STEP_PHRASES (detect.py), and each phrase of the allow list
    reads as itself."""
    if detect is None:
        pytest.skip("the repository root is not mounted here")
    assert applier.STEP_PHRASES == detect.STEP_PHRASES
    for phrase in (*applier.STEP_PHRASES, *applier.VIEW_NAMES):
        assert applier.names_a_step(phrase), phrase


def test_the_site_is_the_registrable_domain_of_every_step_act() -> None:
    """The wall's host against the hosts of the step acts' pages: a private suffix splits two
    sites, and a host with no registrable domain or none read is never the same site."""
    same = applier.on_step_sites
    assert same({"jobs.example.org"}, "login.example.org")
    assert same({"jobs.example.org", "example.org"}, "accounts.example.org")
    assert not same({"jobs.example.org", "board.example.net"}, "login.example.org")
    assert not same({"one.github.io"}, "two.github.io")
    assert not same({""}, "")
    assert not same({"jobs.example.org"}, "")
    assert not same({""}, "jobs.example.org")
    assert not same(set(), "jobs.example.org")
    assert not same({"localhost"}, "localhost")


def test_a_run_over_a_step_act_known_from_the_events_is_refused(
    db: Session, person_a: Person
) -> None:
    """Row 12, the guard that `before_a_wall`'s docstring names: `prepare` refuses a run whose
    application holds a step act after its last Try again (`_clicked_before`), so the rule never
    reads a step act its session did not trace."""
    from app.apply import run as apply_run

    app_id = ticked(db, person_a)
    assert isinstance(applier.prepare(db, app_id, AT), applier.Brief)
    db.rollback()
    apply_run._event(db, application(db, app_id), applier.STEP_SENT, AT)
    db.commit()
    assert applier.prepare(db, app_id, AT) == "already_run"
