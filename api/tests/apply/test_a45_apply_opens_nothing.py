"""A45: an Apply button that holds no link and seems to open nothing. browserd's Chromium lets a
page open its windows (test_a45_native.py); the agent is told to wait, look again, and else to
open a link's url the snapshot shows. Never a script on the button: browser_evaluate arms the
send on an apply lease, so a run that only read the button would end as a possible send."""

from app.apply import applier


def _opens_nothing_part(prompt: str) -> str:
    start = prompt.index("An Apply that seems to open nothing")
    return prompt[start : prompt.index("When the site asks you to sign in", start)]


def test_the_agent_is_told_what_to_do_when_an_apply_opens_nothing() -> None:
    prompt = " ".join(applier.PROMPT.split())
    assert "An Apply that seems to open nothing may open it a moment later" in prompt
    assert "list the tabs again and read the page again for a dialog or a frame" in prompt
    assert "the snapshot shows a link's url for it, open that url with browser_navigate" in prompt


def test_the_agent_is_not_told_to_run_a_script_on_the_button() -> None:
    part = _opens_nothing_part(" ".join(applier.PROMPT.split()))
    for word in ("browser_evaluate", "onclick", "href", "attribute", "script"):
        assert word not in part
    assert "onclick" not in applier.PROMPT


def test_the_tools_it_names_are_the_agents() -> None:
    for name in ("browser_wait_for", "browser_tabs", "browser_navigate"):
        assert name in applier.TOOLS
