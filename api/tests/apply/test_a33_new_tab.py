"""A33: an aggregator's Apply opens the employer's page in a new tab, and the apply agent's own
tab stays on the posting (browserd follows it there since A33, test_a33_native.py). The agent is
told so, and its tools let it list the tabs and move to that one."""

from app.apply import applier


def test_the_agent_is_told_an_apply_may_open_a_new_tab() -> None:
    prompt = " ".join(applier.PROMPT.split())
    assert "may open the employer's page in a new tab" in prompt
    assert "browser_tabs with action list shows it, and select moves you there" in prompt


def test_the_agent_may_list_and_select_tabs() -> None:
    assert "browser_tabs" in applier.TOOLS
    assert "browser_tabs" in applier.ACTING
