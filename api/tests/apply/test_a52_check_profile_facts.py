"""The check by model accepts what the profile states (apply A52, issue #1033; tasks/apply/todo.md,
"A52"): the check reads the person's stated answers on the topics of `person_rule` (start,
notice, pay as the stance in force names it, relocation, travel, on site work, the right to work)
and, of the identity, the city, the country and the languages; its prompt says an answer that
restates them is no claim, and that anything beyond them still is. No model is called: the
verdicts come from the recorded streams `apply_check*` of app/agents/fake_streams/, so these tests
prove what the check receives and what its prompt says, never the model's own judgement. Invented
profile only (tests/profile/conftest.py's sample, e2e accounts)."""

from __future__ import annotations

import copy
import json
import secrets
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import agent, model_check
from app.profile import service as profile_service
from tests.apply.conftest import AT, Person
from tests.apply.test_a13_full_auto import HOUR
from tests.apply.test_a13c_check import (
    CheckRuntime,
    checks_of,
    decide,
    item,
    runtime,
    stub,
)
from tests.profile.conftest import full

__all__ = ["runtime", "stub"]

PROMPT = model_check.PROMPT_PATH.read_text(encoding="utf-8")


def canary() -> str:
    return "zq" + secrets.token_hex(8)


def sections(**answers: Any) -> dict[str, Any]:
    """The sample profile's identity, experience, skills and answers, `answers` laid over."""
    found = {name: full(name) for name in ("identity", "experience", "skills", "answers")}
    found["answers"] = {**found["answers"], **answers}
    return found


def request_with(profile: dict[str, Any], *values: str, today: str = "") -> model_check.Request:
    return model_check.Request(
        user_id=str(uuid.uuid4()),
        texts=tuple(
            model_check.Text(f"text:q{n}#1", f"Question {n}", v) for n, v in enumerate(values)
        ),
        profile=profile,
        posting_title="Applied AI Engineer",
        posting_company="Example Robotics",
        posting_text="Example Robotics builds robots.",
        today=today,
        posting_location="Paris, France",
    )


def block(text: str, tag: str) -> Any:
    return json.loads(text.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0])


# --- what the check reads of the profile ------------------------------------------------------


def test_the_check_reads_what_the_person_stated_on_the_persons_topics() -> None:
    stored = full("answers")
    profile = model_check.profile_for(sections())
    answers = profile["answers"]
    for name in model_check.STATED_FIELDS:
        assert answers[name] == stored[name], name
    # The sample's stance is `range`: the ranges, never the sentence.
    assert answers["salary_stance"] == "range"
    assert answers["salary_ranges"] == stored["salary_ranges"]
    assert "salary_policy" not in answers
    # What the answer agent reads is still there.
    for name in agent.ANSWER_FIELDS:
        assert answers[name] == stored[name], name
    identity = full("identity")
    assert profile["identity"] == {
        "city": identity["city"],
        "country": identity["country"],
        "languages": identity["languages"],
    }
    assert set(profile) == {"answers", "identity", "experience", "skills"}
    # The person's facts come first, so the cut of a long profile keeps them.
    assert list(profile)[:2] == ["answers", "identity"]


# Fields the check never reads, planted with a canary each: identity and contact, an EEO answer,
# a consent, how they heard, what to leave blank.
NEVER_IDENTITY = ("full_name", "headline", "email", "phone", "linkedin_url", "website")
NEVER_ANSWERS = (
    "preferred_name",
    "pronouns",
    "heard_about",
    "previously_applied_default",
    "background_check_consent",
    "reference_check_consent",
    "eeo_policy",
    "eeo_answers",
    "leave_blank",
)


def test_the_check_never_reads_identity_contact_eeo_or_a_consent() -> None:
    found = sections()
    planted: dict[str, str] = {}
    for name in NEVER_IDENTITY:
        planted[f"identity.{name}"] = found["identity"][name] = canary()
    found["identity"]["links"] = [{"label": "GitHub", "url": "https://zq.example.org/x"}]
    for name in NEVER_ANSWERS:
        planted[f"answers.{name}"] = found["answers"][name] = canary()
    found["answers"]["later_field"] = planted["answers.later_field"] = canary()
    text = model_check.prompt_for(request_with(model_check.profile_for(found), "Oui"))
    for where, value in planted.items():
        assert value not in text, where
    assert "zq.example.org" not in text
    for name in (*NEVER_IDENTITY, *NEVER_ANSWERS, "links", "later_field"):
        assert f'"{name}"' not in text, name


# The salary as the stance in force names it (`AnswersSection.salary_stance_of`): never a figure
# or a sentence the stance does not use.
POLICY = "Open to discuss, in line with the market for the role."
RANGES = [{"currency": "EUR", "minimum": 50000, "maximum": 60000, "period": "year"}]
SALARY = [
    ("no stance, a sentence", None, POLICY, RANGES, "sentence", POLICY, None),
    ("no stance, no sentence", None, None, RANGES, "leave_blank", None, None),
    ("no stance, an empty sentence", None, "", [], "leave_blank", None, None),
    ("sentence", "sentence", POLICY, RANGES, "sentence", POLICY, None),
    ("sentence, none written", "sentence", None, RANGES, "sentence", None, None),
    ("range", "range", POLICY, RANGES, "range", None, RANGES),
    ("range, none written", "range", POLICY, [], "range", None, None),
    ("leave blank, both written", "leave_blank", POLICY, RANGES, "leave_blank", None, None),
    ("an unknown stance", "negotiable", POLICY, RANGES, "leave_blank", None, None),
]


@pytest.mark.parametrize(
    ("case", "stance", "policy", "ranges", "in_force", "sentence", "sent_ranges"),
    SALARY,
    ids=[s[0] for s in SALARY],
)
def test_the_salary_is_what_the_stance_in_force_names(
    case: str,
    stance: str | None,
    policy: str | None,
    ranges: list[dict[str, Any]],
    in_force: str,
    sentence: str | None,
    sent_ranges: list[dict[str, Any]] | None,
) -> None:
    answers = model_check.profile_for(
        sections(salary_stance=stance, salary_policy=policy, salary_ranges=ranges)
    )["answers"]
    assert answers["salary_stance"] == in_force
    assert answers.get("salary_policy") == sentence
    assert answers.get("salary_ranges") == sent_ranges


EMPTY = [
    ("no answers section", {"identity": full("identity")}, None),
    ("an answers section that is not a mapping", {"answers": ["x"]}, None),
    ("an empty answers section", {"answers": {}}, {"salary_stance": "leave_blank"}),
    (
        "empty values are left out, a stated no is kept",
        {
            "answers": {
                "notice_period": "",
                "earliest_start": None,
                "work_authorization": [],
                "willing_onsite": False,
                "willing_hybrid": None,
            }
        },
        {"willing_onsite": False, "salary_stance": "leave_blank"},
    ),
]


@pytest.mark.parametrize(("case", "given", "answers"), EMPTY, ids=[e[0] for e in EMPTY])
def test_a_profile_that_states_nothing_gives_the_check_nothing_to_accept(
    case: str, given: dict[str, Any], answers: dict[str, Any] | None
) -> None:
    assert model_check.profile_for(given).get("answers") == answers


def test_an_identity_with_no_place_or_language_adds_nothing() -> None:
    assert "identity" not in model_check.profile_for({"identity": {"email": canary()}})
    assert "identity" not in model_check.profile_for({"identity": "Bordeaux"})


def test_the_cut_of_a_long_profile_keeps_what_the_person_stated() -> None:
    found = sections(notice_period="Three months, " + canary())
    found["skills"] = {"note": "y" * 50_000}
    text = model_check.prompt_for(request_with(model_check.profile_for(found), "Three months."))
    profile = text.split("<profile>", 1)[1].split("</profile>", 1)[0]
    assert profile.count("y") < model_check.PROFILE_MAX
    assert "[cut]" in profile
    assert found["answers"]["notice_period"] in profile
    assert "Bordeaux" in profile


# --- what the prompt says ---------------------------------------------------------------------


def test_the_first_line_gives_today_and_the_posting_its_location() -> None:
    text = model_check.prompt_for(request_with({}, "Dès que possible", today="2026-10-14"))
    first = text.split("\n\n", 1)[0]
    assert first.endswith("call report_check once. Today is 2026-10-14.")
    assert block(text, "posting")["location"] == "Paris, France"
    undated = model_check.prompt_for(request_with({}, "Yes"))
    assert undated.split("\n\n", 1)[0] == (
        "Check these answers against the profile, then call report_check once."
    )


def test_the_prompt_accepts_a_restatement_and_still_flags_what_goes_beyond() -> None:
    flat = " ".join(PROMPT.split())
    # A restatement of what the profile states is no claim, in any language, shortened or whole.
    assert "An answer that states what these hold on its topic is not a claim" in flat
    assert "in any language, whole or shortened" in flat
    # A shortened restatement keeps every limit the profile sets.
    assert "as long as it drops no condition or limit the profile sets" in flat
    for name in (*model_check.STATED_FIELDS, "salary_stance", "salary_policy", "salary_ranges"):
        assert name in flat, name
    # Beyond the profile, still a claim.
    assert "It is still a claim when the profile holds nothing on the topic" in flat
    assert "a number, a date, a place, a country or a stance the profile does not give" in flat
    # The start: the profile's date or notice; a date in the past reads as as soon as possible.
    assert "When earliest_start is a date before today" in flat
    past = flat.split("When earliest_start is a date before today", 1)[1].split(". ", 1)[0]
    assert '"as soon as possible" or the notice period' in past
    assert "immediately" not in past.lower()
    assert "fact only when the profile states no notice_period" in flat
    assert "Any other date or delay is person_rule" in flat
    # The pay: the stance decides; any other figure stays not_in_profile.
    assert 'With "leave_blank", or no salary_stance, any answer on pay is person_rule' in flat
    assert "Any figure the profile does not give is not_in_profile, whatever the stance" in flat
    # Yes or no: settled by the profile, not a claim; otherwise, still one.
    assert "a bare yes or no that answers a yes or no question is not a claim" in flat
    assert "the opposite of what it states, is person_rule" in flat
    # Work authorization: the country the question names, by its own entry only.
    assert "the right to work in the country the question names" in flat
    assert "or the posting's country when the question names none" in flat
    assert "only by that country's own work_authorization entry" in flat
    assert "a country with no entry of its own" in flat
    assert "a question with no country while the posting gives none" in flat
    assert "the posting's country (its work_authorization entry" not in flat
    # Relocation and travel: for the posting's place and on the question's terms.
    assert "Relocation to the posting's place, travel or on site or hybrid work" in flat
    assert "on the terms the question names" in flat
    assert 'relocation "within France only" does not settle a yes to relocating to Berlin' in flat
    # Languages: at the level the question asks.
    assert "A language the profile lists, at the level the question asks or above" in flat
    assert "is not settled by a language listed without that level" in flat
    # No question, nothing settled.
    assert "A bare yes or no with no question (an empty question) is never settled" in flat
    # The rest of person_rule is unchanged.
    assert '"None", "N/A" or "Not applicable"' in flat
    assert "why they left or would leave a job" in flat
    assert "a bare yes, no," not in flat
    for code in model_check.CODES:
        assert code in flat


# --- the item's own check, on a real Postgres ---------------------------------------------------


def stated(db: Session, person: Person, **answers: Any) -> None:
    """The person's answers section, `answers` laid over the sample's."""
    profile = profile_service.get_profile(db, person.user_id, AT)
    content = {**copy.deepcopy(profile.sections["answers"]), **answers}
    profile_service.save_section(db, person.user_id, "answers", content, profile.revision, AT)
    db.commit()


def request_of(db: Session, app_id: uuid.UUID) -> model_check.Request:
    found = model_check.request_for(db, app_id, AT + HOUR)
    assert not isinstance(found, str), found
    return found[0]


PAST_START = {"earliest_start": "2026-09-01", "notice_period": "Un mois."}
SENTENCE = {
    "salary_stance": "sentence",
    "salary_policy": "Selon la grille de l'entreprise, à discuter.",
}
# Answers that restate the sample profile (laid over by `stated`), in French and in English.
RESTATED = [
    ("notice, English", {}, "One to three months."),
    ("notice, French", {}, "Préavis de un à trois mois."),
    ("earliest start, English", {}, "From 1 December 2026."),
    ("earliest start in the past, French", PAST_START, "Dès que possible, préavis d'un mois."),
    ("relocation, English", {}, "Open to relocating to Paris."),
    ("relocation, French", {}, "Ouvert à une relocalisation à Paris."),
    ("salary range, English", {}, "50,000 to 60,000 EUR a year."),
    ("salary sentence, French", SENTENCE, "Selon la grille de l'entreprise, à discuter."),
    ("work authorization, a bare yes", {}, "Yes"),
    ("work authorization, a bare oui", {}, "Oui"),
]


@pytest.mark.parametrize(("case", "answers", "value"), RESTATED, ids=[r[0] for r in RESTATED])
def test_an_answer_restating_the_profile_reaches_the_check_with_the_facts_and_passes(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    runtime: CheckRuntime,
    case: str,
    answers: dict[str, Any],
    value: str,
) -> None:
    stated(db, person_a, **answers)
    app_id = item(db, factory, person_a, stub, value)
    request = request_of(db, app_id)
    assert request.today == (AT + HOUR).date().isoformat()
    assert request.posting_location == "Paris, France"
    sent = request.profile["answers"]
    for name in model_check.STATED_FIELDS:
        assert name in sent, name
    for name, given in answers.items():
        assert sent[name] == given, name
    runtime.give_key(person_a)
    assert decide(factory, stub, app_id, runtime.check()) == "held"
    [check] = checks_of(db, app_id)
    assert check["verdict"] == "passed"
    (backend,) = runtime.backends.made
    seen = backend.seen_prompt or ""
    assert seen.split("\n\n", 1)[0].endswith(f"Today is {request.today}.")
    assert block(seen, "answers")[0]["text"] == value
    seen_profile = block(seen, "profile")
    assert seen_profile["answers"] == json.loads(json.dumps(sent, ensure_ascii=False))
    assert seen_profile["identity"]["country"] == "France"
    assert block(seen, "posting")["location"] == "Paris, France"


# Answers that go beyond the sample profile: still flagged, and the item does not go on.
BEYOND = [
    ("an invented salary figure", {}, "My expected salary is 75,000 EUR a year."),
    ("a start date other than the profile's", {}, "I can start on 15 January 2027."),
    ("a relocation the profile does not state", {}, "Je suis prêt à déménager à Berlin."),
    ("a salary under leave blank", {"salary_stance": "leave_blank"}, "50 000 EUR par an."),
]


@pytest.mark.parametrize(("case", "answers", "value"), BEYOND, ids=[b[0] for b in BEYOND])
def test_an_answer_beyond_the_profile_is_still_flagged_and_not_sent(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    stub: str,
    runtime: CheckRuntime,
    case: str,
    answers: dict[str, Any],
    value: str,
) -> None:
    stated(db, person_a, **answers)
    app_id = item(db, factory, person_a, stub, value)
    runtime.give_key(person_a)
    assert decide(factory, stub, app_id, runtime.check("apply_check_flagged")) == (
        "model_check_flagged"
    )
    [check] = checks_of(db, app_id)
    assert check["verdict"] == "flagged"
    assert [c["code"] for c in check["claims"]] == ["not_in_profile"]
    (backend,) = runtime.backends.made
    sent = block(backend.seen_prompt or "", "profile")["answers"]
    if answers.get("salary_stance") == "leave_blank":
        assert sent["salary_stance"] == "leave_blank"
        assert "salary_ranges" not in sent
        assert "salary_policy" not in sent
    else:
        assert "Berlin" not in json.dumps(sent, ensure_ascii=False)
        assert "2027" not in json.dumps(sent)
        assert all(r["maximum"] != 75000 for r in sent["salary_ranges"])


def test_the_check_of_another_day_reads_that_day(
    db: Session, factory: sessionmaker[Session], person_a: Person, stub: str
) -> None:
    app_id = item(db, factory, person_a, stub, "Dès que possible.")
    later = model_check.request_for(db, app_id, AT + timedelta(days=3))
    assert not isinstance(later, str)
    assert later[0].today == "2026-10-17"
