"""A33: an aggregator's Apply opens the employer's page in a new tab (browserd follows its
redirect there since A33, test_a33_native.py). Since A47 the app selects that tab itself
(test_a47_follow_tab.py); the agent is told so, and its tools let it list the tabs and go back."""

from app.apply import applier


def test_the_agent_is_told_an_apply_may_open_a_new_tab() -> None:
    prompt = " ".join(applier.PROMPT.split())
    assert "may open the employer's page in a new tab" in prompt
    assert "browser_tabs with action list shows the other tabs, and select goes back" in prompt


def test_the_agent_may_list_and_select_tabs() -> None:
    assert "browser_tabs" in applier.TOOLS
    assert "browser_tabs" in applier.ACTING
