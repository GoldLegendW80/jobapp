"""Jobs J49 (#1001), on a real Postgres: the stored fits are scored again once per scoring version
with nobody's click (rescore.py, `ask_version` and `_claimable`), a fit set by hand kept; the
Jobs list orders "Best fit" by the score it shows first, the blend when the posting is rated and
the fit otherwise, in SQL as in Python (`service.shown_score`), page after page; Discover's card
serves the blend. Every account is `e2e-*@example.org`; the postings are invented."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.jobs import reader, rescore, scoring, service
from app.jobs.models import Job, JobEvent, JobEventKind, JobRescore
from app.profile.models import Profile
from tests.identity.api_helpers import Api
from tests.jobs.conftest import NOW, new_user
from tests.jobs.j49_corpus import CORPUS, SKILLS
from tests.jobs.test_api import Signed, ok, seed, sign_in, walk

DENSE = CORPUS[10][2]
FEW = CORPUS[2][2]


class Clock:
    def __call__(self) -> Any:
        return NOW


def give_skills(factory: sessionmaker[Session], user: uuid.UUID) -> None:
    with factory() as db, db.begin():
        db.add(
            Profile(
                user_id=user,
                sections={"skills": SKILLS.model_dump(mode="json")},
                revision=1,
                updated_at=NOW,
            )
        )


def fits(factory: sessionmaker[Session], user: uuid.UUID) -> dict[str, tuple[int | None, bool]]:
    with factory() as db:
        rows = db.execute(
            sa.select(Job.slug, Job.fit, Job.fit_overridden).where(Job.user_id == user)
        ).all()
    return {slug: (fit, manual) for slug, fit, manual in rows}


@pytest.fixture
def fresh_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    """As after a worker start: the version not asked yet, the visible pass left out."""
    monkeypatch.setattr(rescore, "_version_asked", False)
    monkeypatch.setattr(rescore.visible_pass, "step", lambda sessions: 0)


def test_the_stored_fits_are_scored_again_once_per_version_by_hand_kept(
    factory: sessionmaker[Session], fresh_worker: None
) -> None:
    alice = new_user(factory, "e2e-j49-alice@example.org")
    bob = new_user(factory, "e2e-j49-bob@example.org")
    give_skills(factory, alice)
    give_skills(factory, bob)
    engine = scoring.score(FEW, SKILLS, prior=0).fit
    seed(
        factory,
        alice,
        [
            {"slug": "few", "fit": engine, "posting_text": FEW},
            {"slug": "dense", "fit": 100, "posting_text": DENSE},
            {"slug": "by-hand", "fit": 100, "fit_overridden": True, "posting_text": FEW},
        ],
    )
    seed(factory, bob, [{"slug": "few", "fit": engine, "posting_text": FEW}])
    # Bob changed his skills before J49: his row is done, with no version in its outcome.
    with factory() as db, db.begin():
        db.add(JobRescore(user_id=bob, wanted_revision=1, wanted_at=NOW, done_revision=1))

    assert rescore.tick(factory, Clock()) == 2
    shrunk = scoring.score(FEW, SKILLS).fit
    assert (engine, shrunk) == (100, 82)
    assert fits(factory, alice) == {
        "few": (82, False),
        "dense": (scoring.score(DENSE, SKILLS).fit, False),
        "by-hand": (100, True),
    }
    assert fits(factory, bob) == {"few": (82, False)}
    with factory() as db:
        for user in (alice, bob):
            row = db.get(JobRescore, user)
            assert row is not None
            assert row.outcome[rescore.VERSION_KEY] == scoring.SCORING_VERSION
            assert row.running_since is None
        assert db.get(JobRescore, bob).done_revision == 1  # type: ignore[union-attr]
        events = db.scalar(
            sa.select(sa.func.count())
            .select_from(JobEvent)
            .where(JobEvent.user_id == alice, JobEvent.kind == JobEventKind.fit)
        )
    assert events == 2  # few and dense moved; the fit set by hand has none

    # Idempotent: a later tick, or the next worker start, rescores nobody.
    assert rescore.tick(factory, Clock()) == 0
    rescore._version_asked = False
    assert rescore.tick(factory, Clock()) == 0


def test_a_profile_saved_after_the_version_rescore_still_asks_its_own(
    factory: sessionmaker[Session], fresh_worker: None
) -> None:
    alice = new_user(factory, "e2e-j49-saves@example.org")
    give_skills(factory, alice)
    seed(factory, alice, [{"slug": "few", "fit": 100, "posting_text": FEW}])
    assert rescore.tick(factory, Clock()) == 1
    with factory() as db, db.begin():
        rescore.on_sections(db, alice, frozenset({"skills"}), 3, NOW)
    assert rescore.tick(factory, Clock()) == 1
    with factory() as db:
        row = db.get(JobRescore, alice)
        assert row is not None
        assert (row.done_revision, row.outcome[rescore.VERSION_KEY]) == (3, 2)


def test_a_person_with_no_postings_gets_no_row(
    factory: sessionmaker[Session], fresh_worker: None
) -> None:
    alice = new_user(factory, "e2e-j49-empty@example.org")
    assert rescore.tick(factory, Clock()) == 0
    with factory() as db:
        assert db.get(JobRescore, alice) is None


def reading(career: Any, culture: Any) -> dict[str, Any]:
    return {
        "career": career,
        "culture": culture,
        "strengths": ["Close to your work"],
        "gaps": ["Far from home"],
        "rated_at": NOW.isoformat(),
        "text": reader._digest(""),
    }


MATCHES: list[tuple[str, int | None, Any]] = [
    ("rated-high", 70, reading(100, 100)),  # blend 88
    ("plain-90", 90, None),
    ("rated-low", 95, reading(20, 20)),  # blend 50
    ("plain-60", 60, None),
    ("string", 75, reading("90", 90)),
    ("boolean", 74, reading(True, 90)),
    ("half", 73, reading(70.5, 90)),
    ("over", 72, reading(101, 90)),
    ("negative", 71, reading(-1, 90)),
    ("whole-float", 40, reading(80.0, 80)),  # blend 64
    ("one-missing", 69, {"career": 90}),
    ("attempts-only", 68, {"attempts": 2, "tried": "0" * 64}),
    ("unscored", None, reading(90, 90)),
]


def test_the_sql_score_is_the_python_one_for_every_reading(
    factory: sessionmaker[Session],
) -> None:
    alice = new_user(factory, "e2e-j49-sql@example.org")
    seed(factory, alice, [{"slug": s, "fit": f, "match": m} for s, f, m in MATCHES])
    with factory() as db:
        rows = db.execute(
            sa.select(Job.slug, Job.fit, Job.match, service._shown_column()).where(
                Job.user_id == alice
            )
        ).all()
    got = {slug: (shown, service.shown_score(fit, stored)) for slug, fit, stored, shown in rows}
    assert all(sql == python for sql, python in got.values()), got
    assert {slug: sql for slug, (sql, _) in got.items()} == {
        "rated-high": 88,
        "plain-90": 90,
        "rated-low": 50,
        "plain-60": 60,
        "string": 75,
        "boolean": 74,
        "half": 73,
        "over": 72,
        "negative": 71,
        "whole-float": 64,
        "one-missing": 69,
        "attempts-only": 68,
        "unscored": None,
    }


@pytest.fixture
def carol(factory: sessionmaker[Session], api: Api) -> Signed:
    return sign_in(factory, api, "e2e-j49-carol@example.org")


def test_the_list_orders_best_fit_by_the_score_shown_first_page_after_page(
    api: Api, factory: sessionmaker[Session], carol: Signed
) -> None:
    seed(factory, carol.id, [{"slug": s, "fit": f, "match": m} for s, f, m in MATCHES])
    order = [
        "plain-90",
        "rated-high",
        "string",
        "boolean",
        "half",
        "over",
        "negative",
        "one-missing",
        "attempts-only",
        "whole-float",
        "plain-60",
        "rated-low",
        "unscored",
    ]
    assert [i["slug"] for i in ok(api, carol, sort="fit")["items"]] == order
    for limit in (1, 2, 5):
        assert walk(api, carol, limit, sort="fit") == order
    # The fit filter still reads the fit: rated-low (fit 95, shown 50) is within fit_min 90.
    assert [i["slug"] for i in ok(api, carol, sort="fit", fit_min=90)["items"]] == [
        "plain-90",
        "rated-low",
    ]


def test_discover_serves_the_blend_beside_the_fit(
    api: Api, factory: sessionmaker[Session], carol: Signed
) -> None:
    seed(
        factory,
        carol.id,
        [
            {"slug": "rated", "fit": 80, "posting_text": FEW, "match": reading(90, 60)},
            {"slug": "plain", "fit": 75, "posting_text": FEW},
        ],
    )
    body = api.get("/api/postings/deck", token=carol.token).json()
    served = {card["fit"]: card["blend"] for card in body["cards"]}
    assert served == {80: scoring.blend(80, 90, 60), 75: None}
