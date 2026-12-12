"""A posting's title that is data, not words (jobs J48, #987): the JSON text of an object or a
list (`{"title":"GTM AI Engineer","company":...}`) a script of the website search returned and a
card stored whole as its title. The finder refuses to store one (app/browser/finder.py) and the
visible pass (visible_pass.py) gives a stored one its own "title" back. Imports no agent."""

import json
import re

# An object or a list opening on a key, a string or another container: no title starts so
# ("[Stage] Data Engineer" and "{Tech} Lead" do not), whether the rest parses or was cut.
SHAPED = re.compile(r"""\A\s*[\[{]\s*["'{\[]""")
# The "title" member first in an object, its string read even when the text after it was cut.
FIRST_TITLE = re.compile(r'\A\s*\{\s*"title"\s*:\s*("(?:[^"\\]|\\.)*")')


def shaped(text: str) -> bool:
    """Whether a title is the text of a JSON object or list, whole or cut."""
    return SHAPED.match(text) is not None


def _parsed(text: str) -> object:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def title_of(text: str) -> str | None:
    """The title a data shaped text gives: its object's "title" string, spacing folded, when it
    is a non empty string; else None (a list, no "title", another type, an empty one)."""
    if not shaped(text):
        return None
    value, first = _parsed(text), FIRST_TITLE.match(text)
    found = value.get("title") if isinstance(value, dict) else None
    if value is None and first:
        found = _parsed(first.group(1))
    if not isinstance(found, str):
        return None
    title = " ".join(found.split())
    return title if title and not shaped(title) else None
