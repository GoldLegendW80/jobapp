"""Jobs J51 (issue #1010): a posting's text saved from a feed, a company board or a page read in
the browser keeps its list items and headings as marks the posting's page reads ("• ", "## "),
and the checks that compare a saved text with its source find every word across a mark. Pure:
no database. Invented postings."""

import html
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.browser import finder, sources
from app.jobs import match, reader, service, text_marks, visible_pass
from app.jobs.boards import ats, lines
from app.jobs.boards.lines import relined
from app.jobs.feeds import arbeitnow, line, plain_text
from app.jobs.models import Job, JobEventKind

# (HTML, the text saved with its marks)
CONVERTED: list[tuple[str, str]] = [
    ("<ul><li>Python</li><li>SQL</li></ul>", "• Python\n• SQL"),
    ("<ol><li>Design</li><li>Ship</li></ol>", "• Design\n• Ship"),
    ("<h2>About us</h2><p>We build robots.</p>", "## About us\nWe build robots."),
    *[(f"<h{n}>Benefits</h{n}>", "## Benefits") for n in range(1, 7)],
    ("<li><p>Python</p></li>", "• Python"),
    ("<li><b>Python</b> and SQL</li>", "• Python and SQL"),
    ("<li> <span> </span> Python</li>", "• Python"),
    ("<li>&nbsp;Python</li>", "• Python"),
    ("<li>Lead<ul><li>Sub</li></ul>tail</li>", "• Lead\n• Sub\ntail"),
    ("<li>One<br>two</li>", "• One\ntwo"),
    ("<li><script>var x = 1;</script>Python</li>", "• Python"),
    ("<li><style>b {}</style>Python</li>", "• Python"),
    ("<li></li><p>After an empty item</p>", "After an empty item"),
    ("<h3></h3><p>After an empty heading</p>", "After an empty heading"),
    ("<li>   </li>\n<p>Text</p>", "Text"),
    ("<table><tr><td><li>Cell item</li></td></tr></table>", "• Cell item"),
    ("<h2>Role</h2><ul><li>Build</li></ul><h2>You</h2><li>Curious</li>",
     "## Role\n• Build\n## You\n• Curious"),
    # A mark of its kind already written by the posting: none added.
    ("<li>• Python</li>", "• Python"),
    ("<li>- Python</li>", "- Python"),
    ("<li>* Python</li>", "* Python"),
    ("<li>▪ Python</li>", "▪ Python"),
    ("<li>✓ Python</li>", "✓ Python"),
    ("<li>1. Python</li>", "1. Python"),
    ("<li>12) Python</li>", "12) Python"),
    ("<li><b>•</b> Python</li>", "• Python"),
    ("<h2>## Benefits</h2>", "## Benefits"),
    ("<h2># Benefits</h2>", "# Benefits"),
    # Near misses: not a mark of its kind, so the mark is written.
    ("<li>•Python</li>", "• •Python"),
    ("<li>1.5 years of Go</li>", "• 1.5 years of Go"),
    ("<li>2025 roadmap</li>", "• 2025 roadmap"),
    ("<li>-Python</li>", "• -Python"),
    ("<li>C# and .NET</li>", "• C# and .NET"),
    ("<h2>#1 robot maker</h2>", "## #1 robot maker"),
    ("<h2>C# team</h2>", "## C# team"),
    ("<li>Ünïcode Größe</li>", "• Ünïcode Größe"),
    ("<li>ロボットを開発する</li>", "• ロボットを開発する"),
    ("<li>تطوير الروبوتات</li>", "• تطوير الروبوتات"),
    # Indentation and line breaks before the first word: the mark shares its line.
    ("<ul>\n<li>\n  Python\n</li>\n</ul>", "• Python"),
    ("<h2>\n  Benefits\n</h2>", "## Benefits"),
    ("<li>\r\n\tPython</li>", "• Python"),
    ("<li>\n  • Python\n</li>", "• Python"),
    ("<h2>\n  ## Benefits\n</h2>", "## Benefits"),
    ("<li>\n  <ul>\n<li>Sub</li></ul></li>", "• Sub"),
    ("<li>\n  <b>\n Python</b></li>", "• Python"),
    ("<li>\n</li>\n<p>After</p>", "After"),
    # Text outside any list item or heading is as before.
    ("<p>Plain paragraph.</p><div>Block</div>", "Plain paragraph.\nBlock"),
    ("Plain text, no markup", "Plain text, no markup"),
    ("<dl><dt>Salary</dt><dd>50k</dd></dl>", "Salary\n50k"),
    ("", ""),
]  # fmt: skip


@pytest.mark.parametrize(("value", "expected"), CONVERTED)
def test_a_posting_s_text_writes_the_marks_of_its_list_items_and_headings(value, expected):
    assert plain_text(value, marks=True) == expected


@pytest.mark.parametrize(("value", "expected"), CONVERTED)
def test_without_marks_the_conversion_is_as_before_and_a_one_line_value_never_holds_one(
    value, expected
):
    plain = plain_text(value)
    assert text_marks.unmarked(plain.split()) == text_marks.unmarked(expected.split())
    assert all(not row.startswith("## ") for row in plain.split("\n") if "#" not in value)
    assert line(value) == " ".join(plain.split())


def test_the_marks_count_within_the_limit():
    assert plain_text("<li>Python</li><li>SQL</li>", 10, marks=True) == "• Python\n•"
    assert len(plain_text("<li>x</li>" * 10_000, 100, marks=True)) == 100


def test_a_company_board_s_text_holds_the_marks():
    assert ats._html("<h2>Your role</h2><ul><li>Build robots</li></ul>") == (
        "## Your role\n• Build robots"
    )


# --- Arbeitnow: the word checks compare marks aside ----------------------------------------------

LISTED = "<h2>Tasks</h2><ul><li>Build robots</li><li>Test arms</li></ul><p>Apply now.</p>"


def test_an_answer_escaped_twice_is_converted_with_its_marks():
    twice = html.escape(LISTED)
    assert arbeitnow.escaped_twice(twice)
    assert arbeitnow.text_of(twice) == "## Tasks\n• Build robots\n• Test arms\nApply now."


def test_an_answer_escaped_twice_whose_conversion_loses_a_word_still_fails_closed():
    hidden = html.escape("<ul><li>Build robots</li></ul><script>")
    assert arbeitnow.converted(html.unescape(hidden) + " Hidden words") is None


def test_a_mended_answer_and_the_pass_s_repair_keep_the_marks_alike():
    once = "<br />" + html.escape(LISTED * 8)
    text = arbeitnow.text_of(once)
    assert text.startswith("\n".join(["## Tasks", "• Build robots", "• Test arms"]))
    stored = plain_text(once)
    assert arbeitnow.failed_shape(stored)
    assert arbeitnow.repair(stored).text == text


# --- the short description stays plain ------------------------------------------------------------


def test_the_short_description_leaves_the_marks_of_the_lines_out():
    text = "## Your role\n• Build robots\nA line with a • inside\n• Test arms"
    assert (
        text_marks.head(text, 300) == "Your role\nBuild robots\nA line with a • inside\nTest arms"
    )
    assert text_marks.head(text, 15) == "Your role\nBuild"
    assert text_marks.head("No marks here", 300) == "No marks here"


def test_the_pass_s_repair_writes_a_plain_description_beside_its_marked_text():
    once = "<br />" + html.escape(LISTED * 8)
    row = SimpleNamespace(
        id=1, title="Robot builder", company=None, location=None, source=arbeitnow.NAME,
        posting_text=plain_text(once), description=None,
    )  # fmt: skip
    new = visible_pass.texts_of(row)
    assert new["posting_text"].startswith("## Tasks\n• Build robots")
    assert new["description"].startswith("Tasks\nBuild robots\nTest arms\nApply now.")


def test_a_relined_text_keeps_a_description_that_was_its_head_plain():
    stored = "## Role\n• Build robots"
    job = SimpleNamespace(posting_text=stored, description="Role\nBuild robots", legacy=None)
    values = lines._derived(job, stored + "\n• Test arms", None, None)
    assert values["description"] == "Role\nBuild robots\nTest arms"
    old = SimpleNamespace(posting_text="Role Build", description="Role Build", legacy=None)
    assert lines._derived(old, "Role\nBuild", None, None)["description"] == "Role\nBuild"
    edited = SimpleNamespace(posting_text=stored, description="Mine", legacy=None)
    assert "description" not in lines._derived(edited, stored, None, None)


def test_a_page_s_text_saved_by_the_service_keeps_the_marks_and_a_plain_description():
    job = Job(slug="example-robotics-engineer", company="Example Robotics", title="Engineer")
    event = (JobEventKind.edit, {"text_pasted": {}})
    service.page_text(
        MagicMock(), job, "## Role\n• Build robots", event, datetime(2026, 12, 1, tzinfo=UTC),
        rule=None, excluded="", skills=None, search=None, via="pasted",
    )  # fmt: skip
    assert job.posting_text == "## Role\n• Build robots"
    assert job.description == "Role\nBuild robots"


def test_a_stored_text_s_own_bullet_word_is_no_lost_word():
    assert arbeitnow.converted("<li>• Build robots</li>") == "• Build robots"
    assert arbeitnow.converted("<p>Build • robots</p>") == "Build • robots"


# --- J42: a board's posting stored on one line gets its lines across the marks -------------------

BOARD = "## Your role\n• Build robots\n• Test arms\nApply now."


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("Your role Build robots Test arms Apply now.", BOARD),
        ("Build robots Test arms Apply now.", "• Build robots\n• Test arms\nApply now."),
        ("Your role Build robots", "## Your role\n• Build robots"),
        ("Build robots Test arms", "• Build robots\n• Test arms"),
        ("Test arms Apply now.", "• Test arms\nApply now."),
        ("robots Test arms", "robots\n• Test arms"),
        # Glued, changed or missing words stay as stored.
        ("Build robots Test legs", None),
        # A bullet the stored text held itself, where the board's text has a mark.
        ("Build robots • Test arms", "• Build robots\n• Test arms"),
        ("Your role", None),
        ("", None),
    ],
)
def test_relined_ignores_the_marks_and_keeps_them_in_the_run(stored, expected):
    assert relined(stored, BOARD, "Robot Engineer") == expected


def test_relined_still_finds_a_text_whose_bullets_the_posting_wrote_itself():
    board = "• Build robots\n• Test arms"
    assert relined("• Build robots • Test arms", board, "Robot Engineer") == board


def test_relined_keeps_the_head_the_store_put_first():
    stored = "Robot Engineer\n\nYour role Build robots"
    assert (
        relined(stored, BOARD, "Robot Engineer") == "Robot Engineer\n\n## Your role\n• Build robots"
    )


# --- the posting reader's and J47's quotes, across a mark ----------------------------------------

POSTING = "## Requirements\n• This role requires a UK work permit\n• Python and SQL\nApply now."


@pytest.mark.parametrize(
    "quote",
    [
        "This role requires a UK work permit",
        "• This role requires a UK work permit",
        "Requirements This role requires a UK work permit",
        "UK work permit Python and SQL",
        "## Requirements",
    ],
)
def test_the_reader_finds_a_quote_across_a_mark(quote):
    assert reader.quoted(quote, reader._words(POSTING))


def test_the_reader_does_not_find_words_the_text_lacks():
    assert not reader.quoted("requires a US work permit", reader._words(POSTING))


def test_the_permit_quote_is_found_across_a_mark():
    assert match.permit_in(
        match.Permit(place="United Kingdom", quote="This role requires a UK work permit"), POSTING
    )
    assert match.permit_in(
        match.Permit(place="United Kingdom", quote="• This role requires a UK work permit"),
        POSTING,
    )


def test_the_reader_s_cut_keeps_its_first_line_s_mark():
    duties = " ".join(["Build and test the arms of our welding robots in the Lyon workshop."] * 5)
    text = f"Intro line.\n## Requirements\n• {duties}\n• Python and SQL\nApply now."
    folded, origin = reader.fold_map(text)
    piece = reader.cut(text, folded, origin, "Build and test", "Python and SQL")
    assert piece == f"• {duties}\n• Python and SQL"
    piece = reader.cut(text, folded, origin, "Requirements Build and", "Python and SQL")
    assert piece == f"## Requirements\n• {duties}\n• Python and SQL"
    piece = reader.cut(text, folded, origin, "and test the", "Python and SQL")
    assert piece == f"{duties[6:]}\n• Python and SQL"


# --- a page read in the browser (finder._detail) -------------------------------------------------


def _detail(body: str) -> str:
    snapshot = f'- main:\n  - heading "Robot Engineer" [level=1]\n{body}'
    return finder._detail(sources.parse_snapshot(snapshot))[0]


def test_a_page_s_list_items_and_headings_are_marked():
    body = "\n".join(
        [
            '  - heading "Your role" [level=2]',
            "  - paragraph: We build robots.",
            "  - list:",
            "    - listitem: Build robots",
            "    - listitem:",
            "      - text: Test arms",
            "    - listitem:",
            "      - paragraph: Write Python",
            "      - list:",
            "        - listitem: Nested duty",
            "    - listitem: • Already bulleted",
            "    - listitem: 1. Already numbered",
            "  - paragraph: Apply now.",
        ]
    )
    assert _detail(body).split("\n") == [
        "## Robot Engineer",
        "## Your role",
        "We build robots.",
        "• Build robots",
        "• Test arms",
        "• Write Python",
        "• Nested duty",
        "• Already bulleted",
        "1. Already numbered",
        "Apply now.",
    ]


def test_an_item_with_no_words_marks_nothing_outside_it():
    body = "\n".join(
        [
            "  - list:",
            "    - listitem",
            "  - paragraph: A paragraph after the list.",
            "  - heading [level=2]",
            "  - paragraph: Another paragraph.",
        ]
    )
    assert _detail(body).split("\n") == [
        "## Robot Engineer",
        "A paragraph after the list.",
        "Another paragraph.",
    ]
