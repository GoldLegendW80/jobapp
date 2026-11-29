"""Agents A14: Activity tells a run that did its work with a problem (`partial`) from one that
failed, and says why from what its rows store."""

import logging
import re
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import activity_words, runs
from app.agents.models import AgentRun, RunStatus
from app.apply.applier import REPORT_KEY
from app.apply.models import AnswerSource, ApplicationAnswer, State
from app.documents import store
from app.documents.models import DocumentPanel, Kind
from app.jobs import sweep
from app.jobs.models import Job, Sweep, SweepStatus, SweepTrigger
from tests.agents.conftest import ALICE
from tests.agents.run_helpers import add_job
from tests.agents.test_activity import T0, _fail, _run, _user
from tests.apply.a11_support import application
from tests.identity.api_helpers import Api

LINKEDIN = (
    "www.linkedin.com: LinkedIn asked the app to slow down, so its search stopped for this "
    "time. Postings saved before are kept."
)


def _ending(api: Api, token: str, key: object) -> tuple[str, str | None]:
    run = api.get(f"/api/activity/runs/{key}", token=token).json()
    return run["status"], run["reason"]


def _search(
    factory: sessionmaker[Session],
    me: uuid.UUID,
    minute: int,
    sources: list[dict[str, object]],
    failed: str | None = None,
) -> uuid.UUID:
    at = T0 + timedelta(minutes=minute)
    with factory() as db:
        row = sweep.start(db, me, SweepTrigger.manual, at)
        row.stats = {**row.stats, "new": 47, "sources": sources}
        db.commit()
        found = row.id
    _run(factory, me, "browser_discovery", minute, flow=runs.WorkflowRef("job_search", found))
    if failed:
        sweep.fail_sweep(factory, found, failed, at + timedelta(minutes=5))
    else:
        with factory() as db:
            db.execute(
                sa.update(Sweep)
                .where(Sweep.id == found)
                .values(status=SweepStatus.done, finished_at=at + timedelta(minutes=5))
            )
            db.commit()
    return found


def _linkedin(outcome: str, reason: str | None) -> dict[str, object]:
    return {
        "source_id": "linkedin",
        "kind": "linkedin",
        "mode": "api",
        "host": "www.linkedin.com",
        "phase": "done",
        "outcome": outcome,
        "reason": reason,
        "found": 47 if outcome == "partial" else 0,
    }


def _documents(
    factory: sessionmaker[Session],
    me: uuid.UUID,
    minute: int,
    letter: RunStatus,
    panel: tuple[str, list[str]] | None,
) -> uuid.UUID:
    key = uuid.uuid4()
    flow = runs.WorkflowRef("posting_documents", key, "write")
    posting = add_job(factory, me, "Example Robotics", f"Platform engineer {minute}")
    cv = _run(factory, me, "documents_cv", minute, flow=flow)
    letter_run = _run(factory, me, "documents_letter", minute + 1, flow=flow, status=letter)
    if letter is RunStatus.failed:
        _fail(factory, letter_run, "Anthropic is busy.")
    if panel is not None:
        # The panel's rebuild joins the writer's run and failed.
        _run(factory, me, "documents_cv", minute + 2, flow=flow, status=RunStatus.failed)
        with factory() as db:
            document = store.get_or_create(db, me, posting, Kind.cv, at=T0).id
            db.add(
                DocumentPanel(
                    user_id=me,
                    document_id=document,
                    kind="cv",
                    status=panel[0],
                    failed=panel[1],
                    source_run_id=cv,
                    reviewed_version=1,
                    started_at=T0 + timedelta(minutes=minute + 1),
                    finished_at=T0 + timedelta(minutes=minute + 3),
                )
            )
            db.commit()
    return key


def _application(
    factory: sessionmaker[Session],
    me: uuid.UUID,
    minute: int,
    state: State,
    code: str | None = None,
    report: str | None = None,
) -> uuid.UUID:
    posting = add_job(factory, me, "Example Robotics", f"Data engineer {minute}")
    with factory() as db:
        clicked = T0 if state in (State.submitted, State.submit_unknown) else None
        found = application(db, me, posting, state=state, at=clicked)
        found.error_code = code
        if report is not None:
            db.add(
                ApplicationAnswer(
                    application_id=found.id,
                    user_id=me,
                    field_key=REPORT_KEY,
                    label="What the assistant did",
                    kind="agent_report",
                    source=AnswerSource.agent,
                    value={"summary": report, "confirmation_url": "", "chosen": []},
                )
            )
        db.commit()
        key = found.id
    flow = runs.WorkflowRef("application", key, "apply")
    _run(factory, me, "apply_agent", minute, flow=flow)
    return key


def _reading(
    factory: sessionmaker[Session],
    me: uuid.UUID,
    minute: int,
    agent: str,
    given: int,
    done: int,
    status: RunStatus = RunStatus.done,
) -> uuid.UUID:
    postings = [
        add_job(factory, me, "Example Robotics", f"Role {minute} {n}") for n in range(given)
    ]
    data = {"job_ids": [str(posting) for posting in postings]}
    run_id = _run(factory, me, agent, minute, data, status=status)
    at = T0 + timedelta(minutes=minute, seconds=10)
    with factory() as db:
        for posting in postings[:done]:
            values = (
                {"match": {"career": 3, "culture": 4, "rated_at": at.isoformat(), "text": "x"}}
                if agent == "jobs_match"
                else {"read_at": at}
            )
            db.execute(sa.update(Job).where(Job.id == posting).values(**values))
        # A posting read again long after the run is not the run's.
        if done < given:
            later = {"read_at": T0 + timedelta(days=2)}
            db.execute(sa.update(Job).where(Job.id == postings[-1]).values(**later))
        db.commit()
    return run_id


def test_each_case_has_its_status_and_its_reason(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    me = _user(factory, ALICE)
    done, failed = RunStatus.done, RunStatus.failed

    def search(minute: int, outcome: str, code: str, end: str | None = None) -> uuid.UUID:
        return _search(factory, me, minute, [_linkedin(outcome, code)], end)

    def documents(minute: int, letter: RunStatus, panel: tuple[str, list[str]] | None) -> object:
        return _documents(factory, me, minute, letter, panel)

    def applied(minute: int, state: State, code: str | None = None) -> uuid.UUID:
        return _application(factory, me, minute, state, code)

    def read(minute: int, agent: str, given: int, saved: int, ended: RunStatus = done) -> object:
        return _reading(factory, me, minute, agent, given, saved, ended)

    cases = {
        "search, one website partial": search(0, "partial", "linkedin_rate_limited"),
        "search, its sweep failed": search(10, "failed", "network", sweep.NO_SOURCE_WORKED),
        "search, a website code not known": search(20, "partial", "something_new"),
        "documents, the panel failed": documents(30, done, ("failed", ["rebuild"])),
        "documents, the screen after failed": documents(40, done, ("done", ["screen_after"])),
        "documents, the letter failed": documents(50, failed, None),
        "documents, written and reviewed": documents(60, done, ("done", [])),
        "application, may have been sent": applied(70, State.submit_unknown, "no_confirmation"),
        "application, posting closed": applied(80, State.posting_closed, "posting_closed"),
        "application, blocked": applied(90, State.blocked, "documents_not_written"),
        "application, sent": applied(100, State.submitted),
        "reader, 3 of 10": read(110, "posting_reader", 10, 3),
        "reader, none of 10": read(120, "posting_reader", 10, 0),
        "reader, all of 2": read(130, "posting_reader", 2, 2),
        "reader, all of 1 then failed": read(140, "posting_reader", 1, 1, failed),
        "rating, 1 of 2": read(150, "jobs_match", 2, 1),
        "rating, none of 1": read(160, "jobs_match", 1, 0),
    }
    table = {name: _ending(api, alice, key) for name, key in cases.items()}
    assert table == {
        "search, one website partial": ("partial", LINKEDIN),
        "search, its sweep failed": ("failure", f"Sweep: {sweep.NO_SOURCE_WORKED}"),
        "search, a website code not known": (
            "partial",
            f"www.linkedin.com: {activity_words.SOURCE_PARTIAL}",
        ),
        "documents, the panel failed": (
            "partial",
            "Hiring panel of the cv: The rewrite did not finish. The version written is kept.",
        ),
        "documents, the screen after failed": (
            "partial",
            "Hiring panel of the cv: The screen could not read the new version. The version "
            "written is kept.",
        ),
        "documents, the letter failed": ("failure", "Letter writer: Anthropic is busy."),
        "documents, written and reviewed": ("success", None),
        "application, may have been sent": (
            "partial",
            "Application: We could not confirm this application. Look for a confirmation mail "
            "or on the site.",
        ),
        "application, posting closed": (
            "skipped",
            "Application: The site says this posting is closed. Nothing was sent.",
        ),
        "application, blocked": (
            "failure",
            "Application: Your CV or letter could not be written, so nothing was sent. The "
            "posting's documents say why: write them again there, then apply.",
        ),
        "application, sent": ("success", None),
        "reader, 3 of 10": ("partial", "Posting reader: 3 of 10 postings saved."),
        "reader, none of 10": ("failure", "Posting reader: 0 of 10 postings saved."),
        "reader, all of 2": ("success", None),
        "reader, all of 1 then failed": ("partial", "Posting reader: 1 of 1 posting saved."),
        "rating, 1 of 2": ("partial", "Career and culture reader: 1 of 2 postings rated."),
        "rating, none of 1": ("failure", "Career and culture reader: 0 of 1 posting rated."),
    }

    # The list says the same statuses; a run done with a problem or skipped is not under way,
    # and it ends like any other for the toast.
    listed = {
        item["id"]: item["status"]
        for item in api.get("/api/activity/runs?limit=100", token=alice).json()["items"]
    }
    assert {name: listed[str(key)] for name, key in cases.items()} == {
        name: status for name, (status, _) in table.items()
    }
    count = api.get("/api/activity/count", token=alice).json()
    assert count["under_way"] == 0
    assert str(cases["reader, none of 10"]) in {one["id"] for one in count["ended"]}


def test_a_step_that_did_not_succeed_says_why_on_the_runs_page(
    factory: sessionmaker[Session], api: Api, alice: str
) -> None:
    me = _user(factory, ALICE)
    found = _search(factory, me, 0, [_linkedin("partial", "linkedin_rate_limited")])
    reader = _reading(factory, me, 20, "posting_reader", 4, 1)
    with factory() as db:
        db.execute(
            sa.update(AgentRun)
            .where(AgentRun.id == reader)
            .values(workflow="job_search", workflow_run_id=found)
        )
        db.commit()
    detail = api.get(f"/api/activity/runs/{found}", token=alice).json()
    said = {s["name"]: (s["status"], s["note"], s["reason"]) for s in detail["steps"]}
    assert said["www.linkedin.com"] == ("partial", "47 found", LINKEDIN.split(": ", 1)[1])
    assert said["Posting reader"] == ("partial", "1 of 4 postings saved.", "1 of 4 postings saved.")
    assert said["Sweep"][2] is None
    assert said["Website search"] == ("success", None, None)
    assert detail["status"] == "partial"
    assert detail["reason"] == LINKEDIN


def test_a_failed_application_says_its_cause_to_its_owner_only(
    factory: sessionmaker[Session],
    api: Api,
    alice: str,
    bob: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An account wall in the agent's report: its first sentence, which here holds an address,
    reaches the person's own run page and nothing else."""
    me = _user(factory, ALICE)
    marker = secrets.token_hex(8)
    report = (
        f"The site asks every applicant to create an account first, write to "
        f"e2e-{marker}@example.org. The phone line +33 6 {marker[:2]} was not called."
    )
    caplog.set_level(logging.DEBUG)
    key = _application(factory, me, 0, State.failed, "agent_failed", report)
    first = report.split(". ", 1)[0] + "."
    assert _ending(api, alice, key) == (
        "failure",
        f"Application: The last attempt failed. Nothing was sent. {first}",
    )
    assert api.get(f"/api/activity/runs/{key}", token=bob).status_code == 404
    listed = api.get("/api/activity/runs", token=alice).text
    counted = api.get("/api/activity/count", token=alice).text
    assert marker not in listed + counted
    assert marker not in caplog.text
    for record in caplog.records:
        assert marker not in repr(record.__dict__)


def test_a_reason_is_bounded_and_folds_the_reports_lines() -> None:
    long = "An account wall " + "very " * 100 + "long. Then more."
    said = activity_words.application("failed", "form_changed", long)
    assert said is not None
    assert said.startswith(
        "The last attempt failed: the form changed while it was being filled. Nothing was sent. "
        "An account wall very"
    )
    assert "Then more" not in said
    assert activity_words.first_sentence("  Line one\nstill one. Two.") == "Line one still one."
    assert activity_words.first_sentence("No end mark") == "No end mark"
    assert activity_words.first_sentence("   ") is None
    assert activity_words.application("submitted", None, "Sent.") is None
    assert activity_words.panel(["merge", "unknown_code"]) == (
        "The list of mistakes could not be made. The panel did not finish its review. "
        "The version written is kept."
    )


def test_no_sentence_a_person_reads_uses_a_dash_as_a_separator() -> None:
    texts = [
        *activity_words.SOURCE_PROBLEMS.values(),
        *activity_words.PANEL_FAILED.values(),
        activity_words.SOURCE_PARTIAL,
        activity_words.SOURCE_FAILED,
        activity_words.PANEL_UNKNOWN,
        activity_words.PANEL_KEPT,
    ]
    for state in ("failed", "blocked", "submit_unknown", "refused_by_site", "posting_closed"):
        said = activity_words.application(state, None)
        assert said is not None
        texts.append(said)
    for text in texts:
        assert not re.search("\u2014|\u2013| - ", text), text


def test_every_website_code_the_search_summary_words_has_its_sentence_here() -> None:
    """The web's SOURCE_PROBLEMS and this file name the same codes with the same sentences."""
    labels = Path(__file__).resolve().parents[3] / "web/src/features/jobs/helpers/labels.ts"
    if not labels.exists():
        pytest.skip("the web sources are not beside the api here")
    block = labels.read_text().split("export const SOURCE_PROBLEMS", 1)[1].split("\n};", 1)[0]
    entries = re.findall(r"^  (\w+):((?:.|\n)*?),\n(?=  (?://|\w+:)|$)", block + "\n", re.M)
    web = {key: " ".join(re.findall(r'"((?:[^"\\]|\\.)*)"', body)) for key, body in entries}
    assert set(web) == set(activity_words.SOURCE_PROBLEMS)
    for key, text in web.items():
        ours = activity_words.SOURCE_PROBLEMS[key]
        assert ours.lower() == text.lower(), key
