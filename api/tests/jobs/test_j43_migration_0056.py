"""Migration 0056 (jobs J43): the attempts runs that ended done counted on postings they did not
save come back once, for an open posting never read, read again for its languages without a
result, or rated without a rating of its current text, never below 0 (a posting whose attempts
were reset since was given to more such runs than it counts); a posting no longer open, read,
rated or held by a run is left as it is; `CONCERNED` counts exactly the postings it changes, here
among 1,000 more; the downgrade gives nothing back again."""

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import command

from tests.jobs.test_migration import add_user, at_base, at_head
from tests.test_migrations import alembic_config

__all__ = ["at_base", "at_head"]

PATH = Path(__file__).resolve().parents[2] / "alembic/versions/0056_attempts_lost_to_the_batch.py"
TEXT = "Data engineer, Example Robotics, Lyon. You build the data platform of our robot fleet."
DIGEST = hashlib.sha256(TEXT.encode()).hexdigest()
OPENED = "SELECT id FROM jobs WHERE slug = :s"


def migration() -> Any:
    spec = importlib.util.spec_from_file_location("migration_0056", PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0056_gives_the_lost_attempts_back_once(at_head: sa.Engine) -> None:
    command.downgrade(alembic_config(), "0055")
    with at_head.begin() as conn:
        user = add_user(conn, "e2e-parts-0056@example.org")
        held = conn.execute(
            sa.text(
                "INSERT INTO agent_runs (user_id, agent, status) "
                "VALUES (:u, 'posting_reader', 'running') RETURNING id"
            ),
            {"u": user},
        ).scalar_one()

        def job(slug: str, status: str = "found", **cols: Any) -> str:
            values = {"read_attempts": 0, "read_at": None, "read_run_id": None, **cols}
            for key in ("languages", "match"):
                values[key] = json.dumps(cols[key]) if key in cols else None
            return str(
                conn.execute(
                    sa.text(
                        "INSERT INTO jobs (user_id, slug, company, title, status, posting_text, "
                        "read_attempts, read_at, read_run_id, languages, match) VALUES (:u, :s, "
                        "'Example Robotics', 'Data engineer', CAST(:status AS job_status), :t, "
                        ":read_attempts, :read_at, :read_run_id, CAST(:languages AS jsonb), "
                        "CAST(:match AS jsonb)) RETURNING id"
                    ),
                    {"u": user, "s": slug, "status": status, "t": TEXT, **values},
                ).scalar_one()
            )

        def ran(agent: str, status: str, ids: list[str], times: int, again: bool = False) -> None:
            given: dict[str, Any] = {"job_ids": ids, **({"languages_only": True} if again else {})}
            for _ in range(times):
                conn.execute(
                    sa.text(
                        "INSERT INTO agent_runs (user_id, agent, status, input) "
                        "VALUES (:u, :a, CAST(:st AS agent_run_status), CAST(:i AS jsonb))"
                    ),
                    {"u": user, "a": agent, "st": status, "i": json.dumps(given)},
                )

        read_at = "2026-11-20T09:00:00+00:00"
        rated = {"career": 70, "culture": 60, "strengths": ["A"], "gaps": ["B"], "text": DIGEST}
        ids = {
            "unread": job("unread", read_attempts=3),
            # Its attempts were reset since (the card's page read): 3 runs, 1 attempt.
            "reset": job("reset", read_attempts=1),
            "partly": job("partly", read_attempts=3),
            "closed": job("closed", "skipped", read_attempts=3),
            "held": job("held", read_attempts=3, read_run_id=held),
            "read": job("read", read_attempts=1, read_at=read_at, languages={"asked": []}),
            "again": job("again", read_attempts=5, read_at=read_at),
            "unrated": job("unrated", match={"attempts": 3, "tried": DIGEST}),
            # Its rating's attempts started again at 0 on a new text: 3 runs, 1 attempt.
            "rerated": job("rerated", match={"attempts": 1, "tried": DIGEST}),
            "rated": job("rated", match={**rated, "attempts": 1, "tried": DIGEST}),
            "old_text": job("old-text", match={"attempts": 3, "tried": "0" * 64}),
            "rating_held": job("rating-held", match={"attempts": 3, "tried": DIGEST, "run": "x"}),
        }
        reader_ids = [ids[name] for name in ("unread", "reset", "closed", "held", "read")]
        ran("posting_reader", "done", reader_ids, 3)
        ran("posting_reader", "done", [ids["partly"]], 2)
        ran("posting_reader", "failed", [ids["partly"]], 1)
        ran("posting_reader", "done", [ids["again"]], 1)
        ran("posting_reader", "done", [ids["again"]], 4, again=True)
        rating_names = ("unrated", "rerated", "rated", "old_text", "rating_held")
        rating_ids = [ids[name] for name in rating_names]
        ran("jobs_match", "done", rating_ids, 3)
        # 1,000 more open postings never read, each given to three runs that ended done.
        conn.execute(
            sa.text(
                "INSERT INTO jobs (user_id, slug, company, title, status, posting_text, "
                "read_attempts) SELECT :u, 'bulk-' || n, 'Example Robotics', 'Data engineer', "
                "'found', :t, 3 FROM generate_series(1, 1000) AS n"
            ),
            {"u": user, "t": TEXT},
        )
        for _ in range(3):
            conn.execute(
                sa.text(
                    "INSERT INTO agent_runs (user_id, agent, status, input) "
                    "SELECT :u, 'posting_reader', 'done', "
                    "jsonb_build_object('job_ids', jsonb_agg(id::text)) FROM ("
                    "SELECT id, (row_number() OVER (ORDER BY slug) - 1) / 10 AS batch "
                    "FROM jobs WHERE slug LIKE 'bulk-%') AS bulk GROUP BY batch"
                ),
                {"u": user},
            )
        assert conn.execute(sa.text(migration().CONCERNED)).scalar_one() == 6 + 1_000

    command.upgrade(alembic_config(), "0056")
    read = sa.text("SELECT read_attempts, match ->> 'attempts' FROM jobs WHERE id = :j")
    with at_head.begin() as conn:
        after = {name: tuple(conn.execute(read, {"j": one}).one()) for name, one in ids.items()}
        bulk = conn.execute(
            sa.text("SELECT max(read_attempts) FROM jobs WHERE slug LIKE 'bulk-%'")
        ).scalar_one()
    assert after == {
        "unread": (0, None),
        "reset": (0, None),
        "partly": (1, None),  # the failed run's attempt is its own
        "closed": (3, None),
        "held": (3, None),
        "read": (1, None),
        "again": (1, None),  # its first reading's attempt stays
        "unrated": (0, "0"),
        "rerated": (0, "0"),
        "rated": (0, "1"),
        "old_text": (0, "3"),
        "rating_held": (0, "3"),
    }
    assert bulk == 0
    command.downgrade(alembic_config(), "0055")
    with at_head.begin() as conn:
        assert conn.execute(read, {"j": ids["unread"]}).one() == (0, None)
