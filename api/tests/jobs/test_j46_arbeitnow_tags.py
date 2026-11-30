"""Jobs J46 (issue #927): an Arbeitnow answer that is its HTML escaped once, with a real tag
somewhere in it, was stored with every tag as a word. J39 decides the double escape on the answer
("an escaped tag of the list and no real tag"), so one real tag (a `<br />`, a link) sent the
whole answer the plain way: one conversion, the escaped tags written out as words, a heading's
opening tag cut ("Growth at Example Media</h1>"). The feed now also repairs what its own
conversion left as the failed shape, under J39's rule: markup removed, never a word, else the
text is kept as converted. The pass over stored texts repairs the same shape. Invented postings
only, no request to any site."""

import html
import uuid

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.jobs import visible_pass
from app.jobs.feeds import arbeitnow, plain_text
from app.jobs.visible_text import visible
from tests.jobs.test_j39_pass import add, person, row_of, walk  # noqa: F401

HEAD = "Growth at Example Media</h1>"


def document(extra: str = "") -> str:
    """An invented employer description whose opening `<h1>` was cut, as an HTML document."""
    lines = [
        HEAD,
        "<p>Are you looking to master the latest AI tools for the planning of campaigns?</p>",
        "<p>You will join an exceptional team of six and ship every week.</p>",
        "<h2><strong>Why Example Media</strong></h2>",
        "<ul>",
        "<li><strong>Unlimited AI tokens</strong> We are ready to invest in your tools.</li>",
        "<li><strong>Remote days</strong> Work from home two days a week.</li>",
        "<li>We do not sponsor visas.</li>",
        "<li>Salary of 60k &amp; a yearly bonus.</li>",
        "</ul>",
        "<h2><strong>How to apply</strong></h2>",
        f"<p>Send us a short note.{extra}</p>",
    ]
    return "\n".join(lines)


WORDS = visible(plain_text(document())).split()

# What the employer's answer holds: its HTML escaped once, one real tag written in the middle.
MIXED = [
    pytest.param(" <br />", id="a real line break"),
    pytest.param(' <a href="https://example.org/apply">Apply here</a>', id="a real link"),
    pytest.param(" <b>Soon</b>", id="a real inline tag"),
]


def answer(extra: str) -> str:
    return html.escape(document()) + extra


def lossy_answer() -> str:
    """The same shape naming a `<Kubernetes>` written escaped: a second conversion drops it."""
    return html.escape(document(" <Kubernetes>")) + " <br />"


@pytest.mark.parametrize("extra", MIXED)
def test_an_answer_escaped_once_with_a_real_tag_is_stored_with_no_tag_and_every_word(
    extra: str,
) -> None:
    description = answer(extra)
    assert not arbeitnow.escaped_twice(description)
    text = arbeitnow.text_of(description)
    assert "<" not in text
    assert "&lt;" not in text
    assert text.startswith("Growth at Example Media\nAre you looking")
    assert "We do not sponsor visas.\n" in text
    assert "Send us a short note." in text.split("\n")
    expected = WORDS + visible(plain_text(extra)).split()
    assert text.split() == expected


def test_the_shapes_of_j39_pass_as_before() -> None:
    clean = arbeitnow.text_of(html.escape(document()))
    assert clean == arbeitnow.text_of(document())
    assert "<" not in clean
    prose = "<p>Lists use &lt;li&gt; items.</p><p>Avoid inline &lt;script&gt; tags.</p>"
    assert arbeitnow.text_of(prose) == "Lists use <li> items.\nAvoid inline <script> tags."


def test_a_conversion_that_would_lose_a_word_is_kept_as_converted() -> None:
    # A real `<Word>` in the escaped answer: the second conversion would drop it, so it stays.
    description = lossy_answer()
    text = arbeitnow.text_of(description)
    assert text == plain_text(description)
    assert "<p>" in text
    assert "<Kubernetes>" in text


def test_a_short_text_naming_a_tag_with_a_real_tag_is_left_as_converted() -> None:
    description = "<p>Lists use &lt;li&gt; items.</p><br>Avoid inline &lt;script&gt; tags."
    assert arbeitnow.text_of(description) == plain_text(description)


def stored_before() -> str:
    """What the feed stored before J46 for the first of these answers: tags as words."""
    return plain_text(answer(" <br />"))


def test_the_stored_shape_is_the_failed_shape_the_pass_repairs() -> None:
    stored = stored_before()
    assert stored.startswith(HEAD)
    assert arbeitnow.failed_shape(stored)
    repaired = arbeitnow.repair(stored).text
    assert repaired == arbeitnow.text_of(answer(" <br />"))
    assert "<" not in str(repaired)


def test_the_pass_repairs_a_stored_text_of_this_shape_and_leaves_one_it_cannot_make_whole(
    factory: sessionmaker[Session],
    person: uuid.UUID,  # noqa: F811
) -> None:
    whole = add(factory, person, stored_before(), source="arbeitnow")
    kept = add(factory, person, plain_text(lossy_answer()), source="arbeitnow")
    before = row_of(factory, kept)
    state = visible_pass.State()
    assert walk(factory, state) == 1
    assert "<" not in row_of(factory, whole)["posting_text"]
    assert row_of(factory, kept) == before
    assert state.left == {kept: "loses_words"}
