"""Jobs J43: the posting reader and the career and culture rating read their batch in parts
(app/jobs/reader.py `in_parts`, `pick`; match.py `batch`, `fitted`). A batch of 10 postings at the
longest text shown, holding every character JSON escapes and characters outside the basic plane,
and for the rating a profile at its bounds: each part within reader.PART_MAX as JavaScript counts
it, each posting in exactly one part and whole, the last part says so, a part that does not exist
answers an error. The reading of the languages only; seeded random batches; the scripted runs
(`fake_streams/*_parts.json`) read every part; each read tool keeps the split of the run's first
read, when the texts change and when two calls are in flight; the turn bounds and the run's token
limit.
Postings and profiles are invented."""

import asyncio
import dataclasses
import json
import random
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.agents import runner
from app.agents import tools as app_tools
from app.agents.crypto import Keyring
from app.agents.models import AgentEvent, AgentRun, RunStatus
from app.agents.runner import RunContext, frozen
from app.jobs import (
    match,
    match_tools,  # noqa: F401, registers read_rating_batch
    reader,
    reader_tools,  # noqa: F401, registers read_postings
)
from app.jobs.models import ContractType, Job, JobStatus
from app.profile.models import Profile
from tests.agents.conftest import new_key
from tests.agents.run_helpers import context, execute, save_credential
from tests.conftest import make_settings
from tests.jobs import sweep_helpers as helpers
from tests.jobs.conftest import new_user

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
# Each character here is two UTF-16 code units in an answer: escaped by JSON, or outside the
# basic plane.
HARD = '"\\\n\t\U0001f600\U0001d518'
WORST = (HARD * 3_000)[: reader.TEXT_SHOWN_MAX + 500]
LINE = ('"\\\U0001f600' * 400)[:1_200]


def as_is(value: Any) -> Any:
    return value


def person(factory: sessionmaker[Session], name: str) -> uuid.UUID:
    return new_user(factory, f"e2e-parts-{name}-{secrets.token_hex(3)}@example.org")


def add(factory: sessionmaker[Session], user: uuid.UUID, **over: Any) -> uuid.UUID:
    token = secrets.token_hex(4)
    fields: dict[str, Any] = {
        "slug": f"example-robotics-{token}",
        "company": "Employer not stated",
        "title": f"Data engineer {token}",
        "location": "Lyon",
        "url": f"https://jobs.example-robotics.test/{token}",
        "source": "jobs.example-robotics.test",
        "contract_type": ContractType.CDI,
        "status": JobStatus.found,
        "fit": 72,
        "posting_text": WORST,
        "found_on": date(2026, 11, 20),
        "outside_criteria": [],
    }
    fields.update(over)
    with factory() as db, db.begin():
        job = Job(user_id=user, **fields)
        db.add(job)
        db.flush()
        return job.id


def bound(
    factory: sessionmaker[Session], user: uuid.UUID, ids: list[uuid.UUID], **extra: Any
) -> Any:
    with factory() as db:
        run = AgentRun(user_id=user, input={"job_ids": [str(one) for one in ids], **extra})
        binding = reader.bind_postings(db, run)
    assert binding is not None
    return frozen(dict(binding))


def check(answers: list[str], tool: str, size: int, profile: bool = False) -> list[dict[str, Any]]:
    """Every part within the bound, says which part is left, the profile in part 1 only, at least
    one posting in every other part, each posting in exactly one part in index order, and a part
    that does not exist answers an error."""
    seen: list[dict[str, Any]] = []
    for at, answer in enumerate(answers, start=1):
        assert reader.units(answer) <= reader.PART_MAX
        body = json.loads(answer)
        left = at < len(answers)
        template = reader.PART_LEFT if left else reader.PART_LAST
        assert body["part"] == template.format(part=at, parts=len(answers), next=at + 1, tool=tool)
        assert ("profile" in body) is (profile and at == 1)
        assert body["postings"] or (profile and at == 1)
        seen += body["postings"]
    assert [posting["index"] for posting in seen] == list(range(size))
    assert reader.pick(answers, {}, tool) == (answers[0], False)
    assert reader.pick(answers, {"part": len(answers)}, tool) == (answers[-1], False)
    for asked in (0, -1, len(answers) + 1, True, "2", 2.5, None):
        text, error = reader.pick(answers, {"part": asked}, tool)
        assert error
        assert text == reader.NO_PART.format(parts=len(answers), tool=tool)
    return seen


def test_the_readers_longest_batch_is_read_in_parts_within_the_bound(
    factory: sessionmaker[Session],
) -> None:
    user = person(factory, "reader")
    lines = {key: LINE for key in ("title", "company", "location", "source")}
    ids = [add(factory, user, url=f"{n}{LINE}", **lines) for n in range(reader.BATCH_MAX)]
    answers = reader.postings(factory, user, bound(factory, user, ids), as_is)
    text = reader.shown(WORST, as_is)[0]
    assert len(text) == reader.TEXT_SHOWN_MAX
    assert reader.units(json.dumps(text, ensure_ascii=False)) > 2 * reader.TEXT_SHOWN_MAX
    # Two postings at the longest never share a part: each is alone, its text never cut further.
    assert len(answers) == reader.BATCH_MAX
    for posting in check(answers, reader.READ, reader.BATCH_MAX):
        assert posting["untrusted_posting_text"] == text
        assert posting["posting_text_truncated"] is True
        assert posting["title"] == posting["source"] == LINE[: reader.LINE_SHOWN_MAX]
        assert len(posting["url"]) == reader.LINE_SHOWN_MAX


def test_the_reading_of_the_languages_only_is_read_in_parts_too(
    factory: sessionmaker[Session],
) -> None:
    user = person(factory, "again")
    ids = [add(factory, user, read_at=NOW) for _ in range(3)]
    binding = bound(factory, user, ids, languages_only=True)
    answers = reader.postings(factory, user, binding, as_is)
    assert len(answers) == 3
    check(answers, reader.READ, 3)
    assert all(json.loads(one)["read_only"] == ["languages", "written_in"] for one in answers)


def bounded_profile() -> dict[str, Any]:
    roles = [f"role {n} " + "x" * 190 for n in range(300)]
    return {
        "search": {
            **helpers.search(),
            "title_include": {"terms": roles, "advanced_regex": False},
            "industries": {"terms": roles[:30], "advanced_regex": False},
            "interactive_instructions": "Small teams first, then calm ones. " * 57,
        },
        "facts": {"blocks": [{"title": "Workplace", "body": (HARD * 8_000)[:40_000]}]},
    }


def test_the_ratings_longest_batch_and_a_profile_at_its_bounds_within_the_bound(
    factory: sessionmaker[Session],
) -> None:
    user = person(factory, "rating")
    sections = bounded_profile()
    with factory() as db, db.begin():
        db.add(Profile(user_id=user, sections=sections, revision=1))
    lines = {key: LINE for key in ("title", "company", "location")}
    ids = [add(factory, user, read_at=NOW, **lines) for _ in range(match.BATCH_MAX)]
    with factory() as db:
        binding = match.bind_ratings(db, AgentRun(user_id=user, input={"job_ids": ids}))
    answers = match.batch(factory, user, frozen(dict(binding or {})), as_is)
    # The profile alone in part 1, then each posting alone.
    assert len(answers) == match.BATCH_MAX + 1
    check(answers, match.READ, match.BATCH_MAX, profile=True)
    profile = json.loads(answers[0])["profile"]
    assert 0 < len(profile["wants"]["roles"]) < 300
    assert (
        sections["search"]["title_include"]["terms"][: len(profile["wants"]["roles"])]
        == (profile["wants"]["roles"])
    )
    # The facts are cut from their end to fit, never emptied.
    facts = sections["facts"]["blocks"][0]["body"]
    assert 0 < len(profile["facts"]) < match.FACTS_SHOWN_MAX
    assert f"Workplace\n{facts}".startswith(profile["facts"])


def test_a_fact_base_of_ordinary_size_is_still_shown_whole_with_postings_beside_it() -> None:
    sections = {
        "facts": {"blocks": [{"title": "Workplace", "body": "I want a calm team. " * 1_500}]}
    }
    view = match.profile_view(sections)
    assert len(view["facts"]) == match.FACTS_SHOWN_MAX
    assert match.fitted(view) == view
    small = {"index": 0, "untrusted_posting_text": "A posting of ordinary size. " * 200}
    [answer] = reader.in_parts([small], match.READ, first={"profile": view})
    assert json.loads(answer)["postings"] == [small]


ALPHABET = ["a", " ", "é", '"', "\\", "\n", "\t", "\x01", "\x00", "\U0001f600", " ", "漢"]


def noise(rng: random.Random, most: int) -> str:
    """Runs of one character each, up to `most` characters in all."""
    out: list[str] = []
    left = rng.randint(0, most)
    while left > 0:
        run = min(left, rng.randint(1, 2_000))
        out.append(rng.choice(ALPHABET) * run)
        left -= run
    return "".join(out)


@pytest.mark.parametrize("seed", range(30))
def test_random_batches_never_pass_the_bound(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 (test data, not a secret)
    jobs = [
        Job(
            title=noise(rng, 1_500),
            company=noise(rng, 1_500),
            location=noise(rng, 1_500),
            source=noise(rng, 1_500),
            url=noise(rng, 1_500),
            posting_text=noise(rng, 20_000),
            found_on=date(2026, 11, 20),
            contract_type=ContractType.CDI,
        )
        for _ in range(rng.randint(1, reader.BATCH_MAX))
    ]
    hand = set(reader.READER_FIELDS)
    read = [reader.entry(index, job, hand, as_is) for index, job in enumerate(jobs)]
    check(reader.in_parts(read, reader.READ), reader.READ, len(jobs))
    sections = {
        "search": {**helpers.search(), "interactive_instructions": noise(rng, 2_000)},
        "facts": {"blocks": [{"title": noise(rng, 50), "body": noise(rng, 45_000)}]},
    }
    profile = match.fitted(match.profile_view(sections))
    rated = [match.entry(index, job, as_is) for index, job in enumerate(jobs)]
    answers = reader.in_parts(rated, match.READ, first={"profile": profile})
    check(answers, match.READ, len(jobs), profile=True)


# --- the scripted runs read every part --------------------------------------------------------


@pytest.fixture
def run_context(
    factory: sessionmaker[Session], migrated_url: str, tmp_path: Path
) -> tuple[RunContext, Keyring]:
    key = new_key()
    settings = make_settings(migrated_url, credentials_key=key, agents_scratch_dir=str(tmp_path))
    keyring = Keyring.from_text(key)
    rc = dataclasses.replace(context(settings, factory, keyring), clock=lambda: NOW)
    return rc, keyring


# Two never share a part: each posting is a part of its own.
ALONE = "Example Robotics, Lyon.\n" + '"' * 14_000


def reads(factory: sessionmaker[Session], run_id: uuid.UUID, prefix: str) -> list[dict[str, Any]]:
    """The run's tool results of its read calls, as its private events keep them."""
    with factory() as db:
        events = db.scalars(
            sa.select(AgentEvent.data)
            .where(AgentEvent.run_id == run_id, AgentEvent.kind == "tool_result")
            .order_by(AgentEvent.seq)
        ).all()
    return [data for data in events if str(data.get("id", "")).startswith(prefix)]


def test_a_scripted_reading_reads_every_part_and_saves_each_posting(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    user = person(factory, "scripted-reader")
    save_credential(factory, keyring, user)
    ids = [add(factory, user, posting_text=ALONE) for _ in range(3)]
    with factory() as db:
        made = reader.begin(db, user, ids, NOW, "posting_reader_parts")
        db.commit()
    assert not isinstance(made, str)
    run_id, held = made
    assert held == 3
    assert len(reader.postings(factory, user, bound(factory, user, ids), as_is)) == 3
    assert execute(rc, run_id) is RunStatus.done
    with factory() as db:
        saved = db.execute(sa.select(Job.company, Job.read_at).where(Job.id.in_(ids))).all()
    assert saved == [("Example Robotics", NOW)] * 3
    results = reads(factory, run_id, "toolu_reader_parts_read_")
    assert len(results) == 3
    assert all(not one["is_error"] and 0 < one["size"] <= reader.PART_MAX for one in results)


def test_a_scripted_rating_reads_every_part_and_rates_each_posting(
    factory: sessionmaker[Session], run_context: tuple[RunContext, Keyring]
) -> None:
    rc, keyring = run_context
    user = person(factory, "scripted-rating")
    save_credential(factory, keyring, user)
    helpers.set_profile(factory, user, helpers.search())
    languages = {"written_in": "English", "asked": []}
    ids = [
        add(factory, user, posting_text=ALONE, read_at=NOW, languages=languages) for _ in range(3)
    ]
    with factory() as db:
        made = match.begin(db, user, ids, NOW, 50, script="jobs_match_parts")
        db.commit()
    assert not isinstance(made, str)
    run_id, held = made
    assert held == 3
    assert execute(rc, run_id) is RunStatus.done
    with factory() as db:
        stored = dict(db.execute(sa.select(Job.id, Job.match).where(Job.id.in_(ids))).all())
    assert [stored[job_id]["career"] for job_id in ids] == [70, 71, 72]
    results = reads(factory, run_id, "toolu_match_parts_read_")
    assert len(results) == 3
    assert all(not one["is_error"] and 0 < one["size"] <= reader.PART_MAX for one in results)


# --- the split of the run's first read is kept for the run ------------------------------------

# Three postings of this text fit one part.
SHORT = "Example Robotics, Lyon. " * 20
TOOLS = [pytest.param(reader.READ, id="reader"), pytest.param(match.READ, id="rating")]


@dataclasses.dataclass(frozen=True)
class ReadTool:
    read: app_tools.Handler
    ids: list[uuid.UUID]
    split_again: Callable[[], list[str]]


def read_tool(factory: sessionmaker[Session], tool: str) -> ReadTool:
    """The read tool of a fresh run, as the run builds it, over three postings that each fill a
    part alone."""
    user = person(factory, f"kept-{secrets.token_hex(2)}")
    if tool == reader.READ:
        ids = [add(factory, user, posting_text=ALONE) for _ in range(3)]
        binding = bound(factory, user, ids)
        make = reader.postings
    else:
        helpers.set_profile(factory, user, helpers.search())
        ids = [add(factory, user, posting_text=ALONE, read_at=NOW) for _ in range(3)]
        with factory() as db:
            rated = match.bind_ratings(db, AgentRun(user_id=user, input={"job_ids": ids}))
        binding = frozen(dict(rated or {}))
        make = match.batch
    built = app_tools.build(factory, user, (tool,), binding=binding)
    return ReadTool(
        built.by_name[app_tools.full_name(tool)].handler,
        ids,
        lambda: make(factory, user, binding, as_is),
    )


def part_read(answer: dict[str, Any]) -> tuple[str, list[int]]:
    assert not answer.get("is_error")
    body = json.loads(answer["content"][0]["text"])
    return body["part"], [posting["index"] for posting in body["postings"]]


@pytest.mark.parametrize("tool", TOOLS)
def test_the_split_of_the_first_read_is_kept_when_the_texts_change(
    factory: sessionmaker[Session], tool: str
) -> None:
    made = read_tool(factory, tool)
    first = asyncio.run(made.read({}))
    with factory() as db, db.begin():
        db.execute(sa.update(Job).where(Job.id.in_(made.ids)).values(posting_text=SHORT))
    assert len(made.split_again()) == 1
    later = [asyncio.run(made.read({"part": part})) for part in (2, 3)]
    parts = [part_read(answer) for answer in (first, *later)]
    assert [indexes for _, indexes in parts] == [[0], [1], [2]]
    assert all(line.startswith(f"Part {at} of 3") for at, (line, _) in enumerate(parts, start=1))


@pytest.mark.parametrize("tool", TOOLS)
def test_two_reads_in_flight_make_one_split(factory: sessionmaker[Session], tool: str) -> None:
    made = read_tool(factory, tool)

    async def both() -> list[dict[str, Any]]:
        return await asyncio.gather(made.read({}), made.read({"part": 2}))

    first, second = asyncio.run(both())
    assert [part_read(first)[1], part_read(second)[1]] == [[0], [1]]
    past = asyncio.run(made.read({"part": 4}))
    assert past.get("is_error") is True
    assert past["content"][0]["text"] == reader.NO_PART.format(parts=3, tool=tool)


# --- the bounds -------------------------------------------------------------------------------


def test_the_turn_bounds_fit_the_longest_batch_and_no_part_meets_the_token_rule(
    tmp_path: Path,
) -> None:
    # Each posting alone in its part (the rating's profile in one more), a save or submission
    # and one retry of each, and the last answer.
    assert reader.MAX_TURNS >= reader.BATCH_MAX + 2 * reader.BATCH_MAX + 1
    assert match.MAX_TURNS >= match.BATCH_MAX + 1 + 2 * match.BATCH_MAX + 1
    assert reader.POSTING_READER.max_turns == reader.MAX_TURNS
    assert match.JOBS_MATCH.max_turns == match.MAX_TURNS
    assert reader.PART_MAX < runner.MCP_OUTPUT_CHARS
    kind = runner.CredentialKind.anthropic_api_key
    env = runner.build_env(kind, "k" * 40, tmp_path)
    # A token holds at least one UTF-8 byte and a code unit at most three.
    assert int(env["MAX_MCP_OUTPUT_TOKENS"]) >= 3 * runner.MCP_OUTPUT_CHARS > 3 * reader.PART_MAX
