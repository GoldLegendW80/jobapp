"""The marks a posting's text writes for a list item and a section heading when it is saved
(jobs J51, issue #1010; SPEC-jobs.md, "List and heading marks"), as the posting's page reads them
(`postingBlocks`, jobs J50): a list item's first line starts with LIST_MARK, a heading's with
HEADING_MARK. Pure: no database, no clock.
"""

import re

LIST_MARK = "• "
HEADING_MARK = "## "
MARKS = (LIST_MARK, HEADING_MARK)
MARK_WORDS = frozenset(mark.strip() for mark in MARKS)
# A list item or a heading whose own words open with a mark of its kind already: the page reads
# it as such, a second mark would show. The list marks are those the page reads (J50).
_OWN_MARK = {
    LIST_MARK: re.compile(r"\s*(?:[-*+•◦▪▫●○■□‣\u2043\u2013\u2014·➢➤►▶✓✔]|\d{1,3}[.)])(?:\s|$)"),
    HEADING_MARK: re.compile(r"\s*#{1,6}(?:\s|$)"),
}


def marked(words: str, mark: str) -> bool:
    """Whether `words`, the start of a list item or a heading, open with a mark of `mark`'s kind."""
    return _OWN_MARK[mark].match(words) is not None


def with_mark(line: str, mark: str) -> str:
    """`line` with `mark` first, unless it opens with a mark of that kind already."""
    return line if marked(line, mark) else f"{mark}{line}"


def unmarked(words: list[str]) -> list[str]:
    """`words` without the marks (`MARK_WORDS`): what a check compares when one side is a saved
    text and the other the markup or the text it came from."""
    return [word for word in words if word not in MARK_WORDS]


_LINE_MARK = re.compile("^(?:" + "|".join(re.escape(mark) for mark in MARKS) + ")", re.MULTILINE)


def head(text: str, limit: int) -> str:
    """The first `limit` characters of `text` with the marks of its lines left out: a posting's
    short description stays plain."""
    return _LINE_MARK.sub("", text)[:limit]


def line_start(text: str, at: int) -> int:
    """`at`, or the start of its line when only a mark comes before it there: where a piece cut
    out of `text` from `at` starts so that its first line keeps its mark."""
    start = text.rfind("\n", 0, at) + 1
    return start if text[start:at] in MARKS else at
