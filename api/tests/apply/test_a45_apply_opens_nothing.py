"""A45: an Apply button that holds no link and seems to open nothing. browserd's Chromium lets a
page open its windows (test_a45_native.py); the agent is told to wait, look again, and else to
open the address the button holds, reading its attributes only where browser_evaluate is allowed."""

from app.apply import applier


def test_the_agent_is_told_what_to_do_when_an_apply_opens_nothing() -> None:
    prompt = " ".join(applier.PROMPT.split())
    assert "An Apply that seems to open nothing may open it a moment later" in prompt
    assert "list the tabs again and read the page again for a dialog or a frame" in prompt
    assert "open with browser_navigate the address the button holds" in prompt
    assert "(never in review_first) its href, onclick and data attributes" in prompt


def test_the_tools_it_names_are_the_agents() -> None:
    for name in ("browser_wait_for", "browser_tabs", "browser_navigate", "browser_evaluate"):
        assert name in applier.TOOLS
