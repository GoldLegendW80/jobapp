"""Jobs J44 (#896): the posting reader leaves a posting seen only in a list (`list_url` set, its
text its card's line) out of its three selections, its counts and every run's binding, until its
own page is read or its text pasted; the rating's condition is the same rule."""

import uuid
from datetime import timedelta
from types import SimpleNamespace

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents.crypto import Keyring
from app.agents.models import AgentRun
from app.agents.runner import RunContext
from app.jobs import match, reader
from app.jobs.models import Job, JobEvent, JobEventKind
from tests.agents.run_helpers import save_credential
from tests.jobs import test_reader as reading
from tests.jobs.conftest import new_user
from tests.jobs.test_reader import backlog, run_context

__all__ = ["run_context"]  # the fixture of test_reader, used here by name

NOW = reading.NOW
LIST_URL = "https://aggregator.example-robotics.test/search?q=data"


def listed(factory: sessionmaker[Session], user: uuid.UUID, **over: object) -> uuid.UUID:
    one = uuid.uuid4().hex[:8]
    job_id = reading.add_posting(
        factory,
        user,
        text="Data engineer, Example Robotics, Berlin",
        url=f"https://jobs.example-robotics.test/jobs/{one}",
        title=f"Data engineer {one}",
    )
    change(factory, job_id, list_url=LIST_URL, **over)
    return job_id


def change(factory: sessionmaker[Session], job_id: uuid.UUID, **values: object) -> None:
    with factory() as db, db.begin():
        db.execute(sa.update(Job).where(Job.id == job_id).values(**values))


def page_read(factory: sessionmaker[Session], job_id: uuid.UUID) -> None:
    # What `service.page_text` leaves: the card's line replaced, the mention and the reading gone.
    change(
        factory,
        job_id,
        list_url=None,
        read_at=None,
        read_attempts=0,
        posting_text=reading.POSTING,
    )


def selected(factory: sessionmaker[Session], where: sa.ColumnElement[bool]) -> set[uuid.UUID]:
    with factory() as db:
        return set(db.scalars(sa.select(Job.id).where(where)))


def test_a_posting_seen_only_in_a_list_is_in_no_selection_and_no_binding(
    factory: sessionmaker[Session],
) -> None:
    user = new_user(factory, "e2e-j44-selections@example.org")
    card = listed(factory, user)
    stale = listed(factory, user, read_at=NOW)
    page = reading.add_posting(factory, user)
    for one in (card, stale, page):
        with factory() as db, db.begin():
            db.add(
                JobEvent(
                    job_id=one,
                    user_id=user,
                    at=NOW,
                    kind=JobEventKind.sweep,
                    data={"sweep_id": str(uuid.UUID(int=44))},
                )
            )
    change(factory, page, read_at=NOW)  # read before, no languages: `_stale`
    assert selected(factory, reader._readable()) == {page}
    assert selected(factory, reader._unread()) == set()
    assert selected(factory, reader._stale()) == {page}
    with factory() as db:
        assert reader.swept(db, user, uuid.UUID(int=44)) == []
        run = AgentRun(user_id=user, input={"job_ids": [str(card), str(stale)]})
        assert reader.bind_postings(db, run) is None
        both = AgentRun(user_id=user, input={"job_ids": [str(card), str(page)]})
        assert (reader.bind_postings(db, both) or {})["jobs"] == [str(page)]


def test_the_same_posting_after_its_page_is_read_is_in_them(
    factory: sessionmaker[Session],
) -> None:
    user = new_user(factory, "e2e-j44-page@example.org")
    card = listed(factory, user)
    sweep_id = uuid.uuid4()
    with factory() as db, db.begin():
        db.add(
            JobEvent(
                job_id=card,
                user_id=user,
                at=NOW,
                kind=JobEventKind.sweep,
                data={"sweep_id": str(sweep_id)},
            )
        )
    assert selected(factory, reader._unread()) == set()
    page_read(factory, card)
    assert selected(factory, reader._unread()) == {card}
    with factory() as db:
        assert reader.swept(db, user, sweep_id) == [card]
        run = AgentRun(user_id=user, input={"job_ids": [str(card)]})
        assert (reader.bind_postings(db, run) or {})["jobs"] == [str(card)]


def test_the_rating_reads_the_same_rule(factory: sessionmaker[Session]) -> None:
    user = new_user(factory, "e2e-j44-rating@example.org")
    card = listed(factory, user, fit=90)
    assert card not in selected(factory, match._ratable(50))
    page_read(factory, card)
    change(factory, card, fit=90)
    assert card in selected(factory, match._ratable(50))


def test_the_backlog_and_the_second_reading_leave_a_card_alone(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    _, keyring = run_context
    user = new_user(factory, "e2e-j44-backlog@example.org")
    save_credential(factory, keyring, user)
    listed(factory, user)
    listed(factory, user, read_at=NOW - timedelta(days=2))
    assert backlog(factory) == []
    page = reading.add_posting(factory, user)
    [run_id] = backlog(factory)
    with factory() as db:
        assert db.get(AgentRun, run_id).input["job_ids"] == [str(page)]  # type: ignore[union-attr]


def test_the_search_counts_no_posting_seen_only_in_a_list(
    factory: sessionmaker[Session],
) -> None:
    import asyncio

    user = new_user(factory, "e2e-j44-counts@example.org")
    card = listed(factory, user)
    sweep_id = uuid.uuid4()
    with factory() as db, db.begin():
        db.add(
            JobEvent(
                job_id=card,
                user_id=user,
                at=NOW,
                kind=JobEventKind.sweep,
                data={"sweep_id": str(sweep_id)},
            )
        )
    plan = SimpleNamespace(user_id=user, sweep_id=sweep_id, flow=None)
    context = SimpleNamespace(sessions=factory)

    def counted() -> dict[str, object]:
        stats = SimpleNamespace(reading={})
        asyncio.run(
            reader.SweepReader(lambda: context)(plan, stats, 10**12)  # type: ignore[arg-type]
        )
        return stats.reading

    assert counted() == {}
    page_read(factory, card)
    assert counted()["left"] == 1
