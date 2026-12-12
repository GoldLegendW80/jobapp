"""Jobs J48 (#987): the website search stored three postings of the audit of 2026-12-07 with a
title that was the JSON text of a script's card (`{"title":"GTM AI Engineer","company":...}`).
A script that stringified its cards (`JSON.stringify(cards)`, one string per card, JSON lines)
gave a card whose one string was that text, and `_held` kept it whole as the title. Now a JSON
text in a script's result is read as JSON (`finder._unwrapped`), no data shaped text is ever a
stored title (`_held`, `title_on`), and a reported title given as an object's JSON text stands
for its "title" string, which the card or the page must show. The stored rows: the visible
pass, api/tests/jobs/test_j48_data_titles.py."""

import asyncio
import json

import pytest

from app.browser import finder
from tests.browser.posting_pages import posting
from tests.browser.test_j31_listing import JOB, SCRIPT_URL, cards, listed

CARD = {"title": "GTM AI Engineer", "company": "Example Robotics", "url": "/jobs/7002"}
OTHER = {"title": "Robot Welder", "company": "Invented Labs", "url": "/jobs/7003"}


def compact(value: object) -> str:
    """As JavaScript's JSON.stringify writes it."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


# What browserd answers for a script's result (its value as JSON), by what the script returned.
SHAPES = {
    "objects": json.dumps([CARD, OTHER]),
    "stringified list": json.dumps(compact([CARD, OTHER])),
    "stringified and indented": json.dumps(json.dumps([CARD, OTHER], indent=2)),
    "one string per card": json.dumps([compact(CARD), compact(OTHER)]),
    "JSON lines": json.dumps(f"{compact(CARD)}\n{compact(OTHER)}"),
    "JSON lines, not encoded": f"{compact(CARD)}\n{compact(OTHER)}",
    "stringified one card": json.dumps(compact(CARD)),
    "stringified twice": json.dumps(json.dumps(compact([CARD, OTHER]))),
    "inside an object": json.dumps({"page": "Jobs", "cards": compact([CARD, OTHER])}),
    "a field stringified": json.dumps([{"card": compact(CARD)}, {"card": compact(OTHER)}]),
}


def kept(raw: str, *reported: dict) -> tuple[dict, list[str]]:
    one, batches = listed()
    asyncio.run(one._keep_script(SCRIPT_URL, raw, False, "() => readCards()"))
    answer = cards(one, *reported)
    return answer, [f.title for batch in batches for f in batch.findings]


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize(
    "reported",
    [
        "GTM AI Engineer",
        compact(CARD),  # the agent gave the card's text as its title
        json.dumps({"title": "GTM AI Engineer"}),
        "  gtm ai   engineer ",
    ],
)
def test_a_stringified_card_is_stored_with_its_title(shape: str, reported: str) -> None:
    answer, titles = kept(SHAPES[shape], {"title": reported, "url": JOB + "7002"})
    assert answer["kept"] == 1, answer
    assert titles == ["GTM AI Engineer"]


@pytest.mark.parametrize("shape", sorted(set(SHAPES) - {"stringified one card"}))
def test_each_stringified_card_keeps_its_own_title(shape: str) -> None:
    answer, titles = kept(
        SHAPES[shape],
        {"title": "GTM AI Engineer", "url": JOB + "7002"},
        {"title": "Robot Welder", "url": JOB + "7003"},
    )
    assert answer["kept"] == 2, answer
    assert titles == ["GTM AI Engineer", "Robot Welder"]


@pytest.mark.parametrize(
    "raw",
    [
        # A cut last line stays a line: its one address makes a card whose text is data.
        json.dumps(f"{compact(OTHER)}\n{compact(CARD)[:-5]}"),
        # Single quotes are no JSON: the card's one string is that text.
        json.dumps(["{'title': 'GTM AI Engineer', 'url': '/jobs/7002'}"]),
        # A text nested deeper than DECODED_MAX levels is read as text.
        json.dumps(json.dumps(json.dumps(json.dumps(compact([CARD]))))),
    ],
)
def test_a_card_whose_text_is_data_is_never_stored(raw: str) -> None:
    answer, titles = kept(raw, {"title": "GTM AI Engineer", "url": JOB + "7002"})
    assert answer["kept"] == 0
    assert answer["refused"][0]["reason"] == "card_not_seen"
    assert titles == []


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps([{"title": "[Stage] GTM AI Engineer", "url": "/jobs/7002"}]),
        json.dumps("[Stage] GTM AI Engineer | https://jobs.example.test/jobs/7002"),
        json.dumps({"title": "{Tech} GTM AI Engineer", "url": "/jobs/7002"}),
    ],
)
def test_a_title_opening_on_a_bracket_is_still_a_title(raw: str) -> None:
    answer, titles = kept(raw, {"title": "GTM AI Engineer", "url": JOB + "7002"})
    assert answer["kept"] == 1, answer
    assert titles[0].startswith(("[Stage] GTM AI Engineer", "{Tech} GTM AI Engineer"))


def test_the_existing_text_results_read_as_before() -> None:
    """A text result that is no JSON gives a card per line naming one address (J31)."""
    raw = "Robot Arm | https://jobs.example.test/jobs/1\nWelder | /jobs/2"
    found = finder._script_cards(SCRIPT_URL, raw, "() => text()")
    assert [(link, text) for link, text, _ in found] == [(JOB + "1", "Robot Arm |")]
    assert finder._unwrapped(raw) == raw


def test_unwrapping_is_bounded_and_leaves_plain_strings() -> None:
    value = ["Robot Arm", "[Stage] Welder", compact({"t": "Data"}), {"a": "{x}"}]
    assert finder._unwrapped(value) == ["Robot Arm", "[Stage] Welder", {"t": "Data"}, {"a": "{x}"}]
    within = compact(["x"])
    for _ in range(finder.DECODED_MAX - 1):
        within = json.dumps(within)
    assert finder._unwrapped(within) == ["x"]
    beyond = json.dumps(within)
    assert finder._unwrapped(beyond) == compact(["x"])  # past DECODED_MAX levels: a text


def page_session(snapshot: str):
    one, batches = listed((JOB + "7002", snapshot))
    return one, batches


def report(one: finder.FinderSession, title: str) -> dict:
    answer, _ = asyncio.run(
        one.report_verified([{"title": title, "url": JOB + "7002", "text": "Read."}])
    )
    return json.loads(answer)


@pytest.mark.parametrize(
    "title", ["GTM AI Engineer", compact(CARD), json.dumps({"title": "GTM AI Engineer"})]
)
def test_a_reported_object_text_stands_for_its_title_on_the_page(title: str) -> None:
    one, batches = page_session(posting("GTM AI Engineer", "- paragraph: Build agents."))
    assert report(one, title)["kept"] == 1
    assert batches[0].findings[0].title == "GTM AI Engineer"


def test_a_page_line_that_is_data_is_no_title() -> None:
    """A page whose only line holding the title is a JSON object (a fetched JSON answer)."""
    line = compact(CARD).replace('"', '\\"')
    one, batches = page_session(f'- paragraph: "{line}"\n- paragraph: Build agents.')
    answer = report(one, "GTM AI Engineer")
    assert answer["kept"] == 0
    assert answer["refused"][0]["reason"] == "title_not_on_page"
    assert batches == []


def test_a_reported_list_text_is_never_the_stored_title() -> None:
    """A list's JSON text names no one title: it is read as given, and what is stored is the
    page's own heading (B21's `primary_heading`, a meaningful word shared), never that text."""
    one, batches = page_session(posting("GTM AI Engineer", "- paragraph: Build agents."))
    report(one, compact([CARD]))
    assert [f.title for batch in batches for f in batch.findings] == ["GTM AI Engineer"]
