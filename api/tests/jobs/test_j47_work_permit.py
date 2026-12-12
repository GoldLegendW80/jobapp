"""Jobs J47: the right to work a posting requires, read against the profile (work_permit.py) and
quoted by the career and culture reading (`match.Permit`, `match.permit_in`). The rule as a
table, the quote's checks as a table, a submission that stores or drops a permit, and the gap
served first on the posting's page. Every company, person and text is invented."""

import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.jobs import match, reader, signals, work_permit
from app.jobs.models import Job
from app.jobs.notices import Person
from app.profile.models import Profile
from app.profile.schemas import WorkAuthorization
from tests.identity.api_helpers import Api
from tests.jobs.test_api import Signed, alice, seed
from tests.jobs.test_j38_match import NOW, add, bound, match_of, person, row

__all__ = ["alice"]


def _work(*entries: tuple[str, bool | None]) -> Person:
    return Person(
        work=tuple(
            WorkAuthorization(country=c, answer="As stated.", needs_sponsorship=n)
            for c, n in entries
        )
    )


US_NEEDS = _work(("France", False), ("United States", True))
US_OK = _work(("United States", False))
UK_OK = _work(("UK", False))
EU_OK = _work(("the EU", False))
GERMANY_NEEDS = _work(("Germany", True))
UNSTATED = _work(("United States", None))
NOBODY = Person()

US_ONLY = "US only. You must be authorized to work in the US. No visa sponsorship."
UK_OR_EU = "Must have the right to work in the UK or the EU."
FRANCE = "Vous devez disposer d'une autorisation de travail en France."
NO_VISA = "We do not sponsor visas."
PLAIN = "You build the data platform of our robot fleet with a team of six engineers."

# (posting text, place the reading quoted, location, person, the place in the way or None)
BARRIERS: list[tuple[str, str | None, str, Person, str | None]] = [
    # The production cases: a stated requirement, no sponsorship, a person who needs it.
    (US_ONLY, None, "New York", US_NEEDS, "United States"),
    (US_ONLY, None, "Remote", US_NEEDS, "United States"),
    (US_ONLY, None, "New York", UK_OK, "United States"),
    (US_ONLY, None, "New York", NOBODY, "United States"),
    (US_ONLY, None, "New York", UNSTATED, "United States"),
    (US_ONLY, None, "New York", US_OK, None),
    (
        "Candidates must be authorized to work in the United States without sponsorship.",
        None,
        "Austin, TX",
        US_NEEDS,
        "United States",
    ),
    ("Applicants must have the right to work in the UK.", None, "London", UK_OK, None),
    (
        "Applicants must have the right to work in the UK.",
        None,
        "London",
        US_NEEDS,
        "United Kingdom",
    ),
    ("Must be eligible to work in Canada.", None, "Toronto", UNSTATED, "Canada"),
    # Phrasings the signals miss come through the reading's quoted place.
    ("This role requires a UK work permit.", None, "London", US_NEEDS, None),
    (
        "This role requires a UK work permit.",
        "United Kingdom",
        "London",
        US_NEEDS,
        "United Kingdom",
    ),
    ("This role requires a UK work permit.", "United Kingdom", "London", UK_OK, None),
    ("Open to US residents only.", "United States", "Remote", US_NEEDS, "United States"),
    ("Open to US residents only.", "United States", "Remote", US_OK, None),
    # Sponsorship offered lifts it; offered and refused at once does not.
    ("We sponsor visas. Must be authorized to work in the US.", None, "Boston", US_NEEDS, None),
    ("We sponsor visas.", "United States", "Boston", US_NEEDS, None),
    (
        "We sponsor visas for our Berlin office. We do not sponsor visas for this role. Must be "
        "authorized to work in the US.",
        None,
        "Boston",
        US_NEEDS,
        "United States",
    ),
    # One sentence naming two places accepts either.
    (UK_OR_EU, None, "London", EU_OK, None),
    (UK_OR_EU, None, "London", UK_OK, None),
    (UK_OR_EU, "United Kingdom", "London", EU_OK, None),
    (UK_OR_EU, None, "London", US_NEEDS, "United Kingdom"),
    # A member state reads the EU's entry.
    (FRANCE, None, "Lyon", EU_OK, None),
    (FRANCE, None, "Lyon", US_NEEDS, None),
    (FRANCE, None, "Lyon", NOBODY, "France"),
    # "No visa" alone: in the way only where the profile says the person needs sponsorship.
    (NO_VISA, None, "Austin, US", US_NEEDS, "United States"),
    (NO_VISA, None, "Berlin", GERMANY_NEEDS, "Germany"),
    (NO_VISA, None, "Lyon", US_NEEDS, None),
    (NO_VISA, None, "Austin, US", NOBODY, None),
    (NO_VISA, None, "Remote", US_NEEDS, None),
    # A posting that states no requirement is unchanged.
    (PLAIN, None, "New York", US_NEEDS, None),
    (PLAIN, None, "New York", NOBODY, None),
    ("", None, "", NOBODY, None),
    ("We will sponsor your work permit for the US.", None, "Boston", US_NEEDS, None),
]


@pytest.mark.parametrize(("text", "quoted", "location", "who", "expected"), BARRIERS)
def test_a_posting_stands_in_the_way_only_where_the_profile_does_not_say_yes(
    text: str, quoted: str | None, location: str, who: Person, expected: str | None
) -> None:
    found = work_permit.barrier(signals.read(text), quoted, location, who)
    assert (found.place if found else None) == expected


def test_the_gap_says_why_in_one_plain_line() -> None:
    needs = work_permit.barrier(signals.read(US_ONLY), None, "Remote", US_NEEDS)
    silent = work_permit.barrier(signals.read(US_ONLY), None, "Remote", NOBODY)
    implied = work_permit.barrier(signals.read(NO_VISA), None, "Austin, US", US_NEEDS)
    assert needs is not None
    assert silent is not None
    assert implied is not None
    assert needs.line == (
        "Asks for the right to work in the United States and offers no sponsorship, which you need"
    )
    assert silent.line == (
        "Asks for the right to work in the United States, which your profile does not say you have"
    )
    assert implied.line == "Sponsors no visa, and you need sponsorship in the United States"
    for line in (needs.line, silent.line, implied.line):
        assert not {"\n", "\u2013", "\u2014"} & set(line)
        assert " - " not in line
        assert len(line) <= match.WORDS_MAX


# --- the reading's quote ---------------------------------------------------------------------

POSTING = (
    "Data engineer, Example Robotics, London. This role requires a UK work permit; we cannot "
    "help with it. Remote (US only) for the support team. Vous devez avoir un permis de travail "
    "au Royaume-Uni. Must hold the right to work in the UK or the EU. No visa sponsorship."
)

QUOTES: list[tuple[str, str, bool]] = [
    ("United Kingdom", "This role requires a UK work permit", True),
    ("United Kingdom", "this role REQUIRES a uk work permit", True),
    ("United Kingdom", "requires a UK work-permit;", True),
    ("United Kingdom", "requires   a  UK   work permit", True),
    ("United Kingdom", "un permis de travail au Royaume Uni", True),
    ("United Kingdom", "Vous devez avoir un permis de travail au Royaume-Uni.", True),
    ("United States", "Remote (US only)", True),
    ("United States", "US only", True),
    # Not the posting's words.
    ("United Kingdom", "requires a British work permit", False),
    ("United Kingdom", "This role requires a UK work visa", False),
    ("United Kingdom", "requires UK a work permit", False),
    ("United Kingdom", "requires a UK work permits", False),
    ("United Kingdom", "requires a UK wo", False),
    # Another place, no place, two places.
    ("United States", "This role requires a UK work permit", False),
    ("United Kingdom", "No visa sponsorship", False),
    ("United Kingdom", "we cannot help with it", False),
    ("United Kingdom", "the right to work in the UK or the EU", False),
    # A place out of the list, or not as the list writes it.
    ("Mars", "This role requires a UK work permit", False),
    ("UK", "This role requires a UK work permit", False),
    ("united kingdom", "This role requires a UK work permit", False),
    # Not one line of plain text.
    ("United Kingdom", "This role requires\na UK work permit", False),
    ("United Kingdom", "requires a UK\twork permit", False),
    ("United Kingdom", "This role requires a <b>UK</b> work permit", False),
    ("United Kingdom", "This role requires a UK work permit", False),
    ("United Kingdom", "This role requires a UK‮ work permit", False),
    ("United Kingdom", " ", False),
]


@pytest.mark.parametrize(("place", "quote", "accepted"), QUOTES)
def test_a_permit_is_kept_only_with_the_posting_s_own_words_naming_its_place(
    place: str, quote: str, accepted: bool
) -> None:
    assert match.permit_in(match.Permit(place=place, quote=quote), POSTING) is accepted


def test_the_tool_lists_the_places_and_asks_for_permit_on_every_row() -> None:
    items = match.SUBMIT_SCHEMA["properties"]["ratings"]["items"]
    assert "permit" in items["required"]
    allowed = items["properties"]["permit"]["anyOf"][1]["properties"]["place"]["enum"]
    assert {"United States", "United Kingdom", "European Union", "France"} <= set(allowed)


def test_the_prompt_asks_for_the_permit_and_keeps_it_out_of_the_scores() -> None:
    prompt = match.PROMPT_PATH.read_text(encoding="utf-8")
    assert (
        "permit: where the posting requires the candidate's own right to work, or null." in prompt
    )
    assert "Never infer a requirement from the company's country" in prompt
    assert "do not lower career or culture for it" in prompt


# --- a submission ----------------------------------------------------------------------------

UK_TEXT = (
    "Data engineer, Example Robotics, London. You build the data platform of our robot fleet. "
    "This role requires a UK work permit. Hybrid, two days a week on site."
)


def test_a_quoted_permit_is_stored_and_a_wrong_one_drops_its_row(
    factory: sessionmaker[Session],
) -> None:
    user = person(factory, None, "permit")
    ids = [add(factory, user, posting_text=UK_TEXT) for _ in range(3)]
    binding = bound(factory, user, *ids)
    good = {"place": "United Kingdom", "quote": "requires a UK work permit"}
    rows = [
        row(0, permit=good),
        row(1, permit={"place": "United States", "quote": "requires a UK work permit"}),
        row(2, permit={**good, "why": "stated"}),
        {k: v for k, v in row(2).items() if k != "permit"},
    ]
    done = match.submit(factory, user, binding, {"ratings": rows}, NOW)
    assert done.stored == [0], done.dropped
    assert done.dropped == {match.PERMIT: ["posting 1"], match.INVALID: ["posting 2", "posting 2"]}
    assert (match_of(factory, ids[0]) or {})["permit"] == good
    assert (match_of(factory, ids[1]), match_of(factory, ids[2])) == (None, None)
    again = match.submit(factory, user, binding, {"ratings": [row(1), row(2)]}, NOW, frozenset({0}))
    assert again.stored == [1, 2]
    assert (match_of(factory, ids[1]) or {})["permit"] is None


def test_a_reading_stored_before_the_permit_reads_as_none() -> None:
    old = {
        "career": 70,
        "culture": 60,
        "strengths": ["A"],
        "gaps": ["B"],
        "rated_at": NOW.isoformat(),
        "text": "0" * 64,
    }
    read = match.reading(old)
    assert read is not None
    assert read.permit is None
    assert match.reading({**old, "permit": {"place": "United Kingdom"}}) is None


# --- served on the posting's page ------------------------------------------------------------


def _reading(text: str, permit: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "career": 80,
        "culture": 60,
        "strengths": ["Moves you to a lead role"],
        "gaps": ["Pays under your salary range"],
        "rated_at": NOW.isoformat(),
        "text": reader._digest(text),
        "permit": permit,
    }


def _give(factory: sessionmaker[Session], user: uuid.UUID, *entries: dict[str, Any]) -> None:
    with factory() as db, db.begin():
        db.add(
            Profile(
                user_id=user,
                sections={"answers": {"work_authorization": list(entries)}},
                revision=1,
            )
        )


def test_the_page_names_the_right_to_work_first_among_the_gaps(
    api: Api, factory: sessionmaker[Session], alice: Signed
) -> None:
    _give(
        factory,
        alice.id,
        {"country": "France", "answer": "Yes.", "needs_sponsorship": False},
        {"country": "United States", "answer": "No.", "needs_sponsorship": True},
    )
    uk = {"place": "United Kingdom", "quote": "requires a UK work permit"}
    rows: list[dict[str, Any]] = [
        {"slug": "us", "location": "New York", "posting_text": US_ONLY, "fit": 90},
        {"slug": "uk", "location": "London", "posting_text": UK_TEXT},
        {"slug": "stale", "location": "London", "posting_text": UK_TEXT + " New."},
        {"slug": "plain", "location": "New York", "posting_text": PLAIN},
        {"slug": "fr", "location": "Lyon", "posting_text": FRANCE},
    ]
    readings = [_reading(US_ONLY), _reading(UK_TEXT, uk), _reading(UK_TEXT, uk)]
    readings += [_reading(PLAIN), _reading(FRANCE)]
    for values, read in zip(rows, readings, strict=True):
        values["match"] = read
    stated, quoted, stale, plain, french = seed(factory, alice.id, rows)

    def gaps(job: Job) -> list[str]:
        return api.get(f"/api/jobs/{job.id}", token=alice.token).json()["match"]["gaps"]

    assert gaps(stated) == [
        "Asks for the right to work in the United States and offers no sponsorship, which you need",
        "Pays under your salary range",
    ]
    assert gaps(quoted) == [
        "Asks for the right to work in the United Kingdom, which your profile does not say you "
        "have",
        "Pays under your salary range",
    ]
    # A reading of an older text: its quoted place is not read; nothing else says so.
    assert gaps(stale) == ["Pays under your salary range"]
    assert gaps(plain) == ["Pays under your salary range"]
    assert gaps(french) == ["Pays under your salary range"]
    with factory() as db:
        fit = db.scalar(sa.select(Job.fit).where(Job.id == stated.id))
    assert fit == 90  # the fit is not changed
