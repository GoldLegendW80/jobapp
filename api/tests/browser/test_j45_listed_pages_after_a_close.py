"""Jobs J45: the app's reading of the pages of the postings seen in a list (jobs J36) goes on
after a close for memory while the session's closes for memory stay under B33's bound
(`memory_closes_max`, the closes of the agent's run and of the reading counted together by
FinderSession._closed). browserd is test_j36's Board: its memory guard closes the newest tab as
`chromium.guard_memory` does, during the reading the app's own, and the next call opens it again
blank as `actions.Tab._reopen` does. Invented hosts only, never a real job website."""

import uuid

import pytest

from app.browser import finder
from tests.browser.test_j36_listed_pages import (
    BLANK,
    ELSEWHERE,
    SIGNIN,
    Board,
    Commits,
    job,
    listed,
    phase,
    posting,
)

WELDER = posting("Robot Welder")


def welders(*numbers: int) -> dict[str, str]:
    return {job(n): WELDER for n in numbers}


def tab_actions(board: Board) -> list[str]:
    return [a["action"] for n, a in board.calls if n == "browser_tabs"]


@pytest.mark.parametrize("moment", ["pause", "load"])
def test_a_close_before_the_page_landed_stores_nothing_and_the_reading_goes_on(
    monkeypatch, moment: str
) -> None:
    """Acceptance 1 and 3: the guard closes the app's tab in its pause (the navigate answers
    `tab_closed`) or while its page loads (the navigate fails, the next call names the close).
    The next postings are still opened, the reading ends `done`, its counts what the store did;
    the closed one stores nothing and is no failed reading; the close is counted once though two
    answers name it; no tab of the app's is left and the agent's is the one selected."""
    board = Board(welders(1, 2, 3, 4), guard={job(2): moment})
    done, commits, asked = phase(monkeypatch, board, [listed(n) for n in range(1, 5)])
    assert done == {
        "read": 3, "closed": 0, "unread": 0, "given_up": 0, "ended": "done", "left": 7,
    }  # fmt: skip
    assert [(p.job_id.int, p.outcome) for p in commits.saved] == [
        (1, "read"), (3, "read"), (4, "read"),
    ]  # fmt: skip
    assert board.opened() == [job(n) for n in range(1, 5)]
    session = asked["session"]
    assert session.tab_closed["memory"] == 1
    assert session.media_blocked is True
    assert session.stopped == ""  # the agent's stop stays the website's
    assert tab_actions(board) == ["new", "close", "select"] * 4
    assert (board.tabs, board.at) == ([""], 0)


@pytest.mark.parametrize("moment", ["after", "reopens"])
def test_a_page_read_before_the_close_is_stored_once_and_the_reading_goes_on(
    monkeypatch, moment: str
) -> None:
    """Acceptance 1 and 3: the page had landed and was read when the close came: named by the
    navigate that loaded it, or by the next posting's new tab once the guard closed the agent's
    tab, the only one left (a blank one opened first): the page is stored once, as any read
    page, and the reading goes on. After a close of the agent's tab, the tab opened again blank
    in its place is the one selected, and no tab of the app's is left."""
    guard, reopens = ({job(1): "after"}, set()) if moment == "after" else ({}, {job(1)})
    board = Board(welders(1, 2, 3), guard=guard, reopens=reopens)
    done, commits, asked = phase(monkeypatch, board, [listed(n) for n in range(1, 4)])
    assert [(p.job_id.int, p.outcome) for p in commits.saved] == [
        (1, "read"), (2, "read"), (3, "read"),
    ]  # fmt: skip
    assert (done["read"], done["unread"], done["ended"]) == (3, 0, "done")
    assert asked["session"].tab_closed["memory"] == 1
    assert tab_actions(board) == ["new", "close", "select"] * 3
    assert (board.tabs, board.at) == ([BLANK if moment == "after" else ""], 0)


@pytest.mark.parametrize(
    ("stopped", "closes", "total", "read"),
    [
        ("", 1, 3, (1, 3)),  # the agent's run met one close: the reading takes one, then ends
        ("token_budget", 1, 3, (1, 3)),
        ("browser_memory", 3, 4, (1,)),  # the agent's run reached the bound: the first one ends it
    ],
)
def test_the_bound_reached_during_the_reading_ends_it_memory(
    monkeypatch, stopped: str, closes: int, total: int, read: tuple[int, ...]
) -> None:
    """Acceptance 2: B33's bound (here 3) counts the agent's run's closes and the reading's;
    the close that reaches it ends the reading `memory`, the page it hit stores nothing, no
    later posting is opened, and the agent's stop stays the website's."""
    board = Board(welders(1, 2, 3, 4, 5), guard={job(2): "load", job(4): "pause"})
    done, commits, asked = phase(
        monkeypatch, board, [listed(n) for n in range(1, 6)], stopped=stopped, closes=closes,
        closes_max=3,
    )  # fmt: skip
    assert done["ended"] == "memory"
    assert [p.job_id.int for p in commits.saved] == list(read)
    assert (done["read"], done["unread"]) == (len(read), 0)
    assert board.opened() == [job(n) for n in range(1, read[-1] + 2)]
    session = asked["session"]
    assert session.tab_closed["memory"] == total
    assert session.stopped == stopped
    assert (board.tabs, board.at) == ([""], 0)


def test_the_website_keeps_the_result_of_its_agents_run(monkeypatch) -> None:
    """Acceptance 2, through the website's whole run (interactive._search): its agent met two
    closes of the three of the bound and reported nothing; the reading's first close reaches
    the bound and ends it `memory`; the website still ends with its agent's result, never
    `browser_memory`, and its stats count every close."""
    board = Board(welders(1, 2, 3), guard={job(2): "load"})

    async def agent(session: finder.FinderSession) -> finder.Ran:
        session.tab_closed["memory"] = 2
        return finder.Ran()

    done, commits, asked = phase(
        monkeypatch, board, [listed(n) for n in range(1, 4)], closes_max=3, agent=agent
    )
    assert asked["code"] == "nothing_reported"
    assert (done["ended"], done["read"]) == ("memory", 1)
    assert [p.job_id.int for p in commits.saved] == [1]
    assert asked["session"].stopped == ""
    assert asked["site"].tab_closed["memory"] == 3


def test_a_close_between_held_pages_neither_stores_nor_breaks_their_run(monkeypatch) -> None:
    """Planner default: a close before the page landed is no answer of the website: the pages
    held before it stay held, stored once a later page answers otherwise, and a wall on each
    side of it is still the second wall in a row."""
    board = Board(
        {job(1): "", job(2): WELDER, job(3): WELDER, job(4): SIGNIN, job(5): WELDER,
         job(6): SIGNIN, job(7): WELDER},
        guard={job(2): "load", job(5): "pause"},
    )  # fmt: skip
    done, commits, _ = phase(monkeypatch, board, [listed(n) for n in range(1, 8)])
    assert [(p.job_id.int, p.outcome) for p in commits.saved] == [(1, "unread"), (3, "read")]
    assert done["ended"] == "walled"
    assert board.opened() == [job(n) for n in range(1, 7)]


def test_a_close_that_leaves_the_app_no_tab_to_give_back_ends_it_browser_lost(
    monkeypatch,
) -> None:
    """The agent's tab is the blank one opened again after the guard closed it; the guard then
    closes the app's tab in its pause, so browserd opens again that blank tab, the agent's, and
    the app's close of its own tab names an index no longer open: the tab is not given back,
    the reading ends `browser_lost`, nothing of that page is kept, and no tab of the app's is
    left."""
    board = Board(welders(1, 2, 3), guard={job(1): "after", job(2): "pause"})
    done, commits, asked = phase(monkeypatch, board, [listed(n) for n in range(1, 4)])
    assert (done["ended"], done["read"]) == ("browser_lost", 1)
    assert [p.job_id.int for p in commits.saved] == [1]
    assert board.opened() == [job(1), job(2)]
    assert asked["session"].tab_closed["memory"] == 2
    assert asked["session"].stopped == ""
    assert (board.tabs, board.at) == ([BLANK], 0)


def test_closes_under_the_bound_leave_the_time_bound_to_end_it(monkeypatch) -> None:
    """Acceptance 1: after a close, the reading ends by what ends it then: its time bound."""
    held = [listed(n) for n in range(1, 30)]
    board = Board(welders(*range(1, 30)), guard={job(2): "load"})
    done, commits, _ = phase(monkeypatch, board, held, bound_s=400.0, step_s=10.0)
    assert done["ended"] == "time_bound"
    assert job(3) in board.opened()
    assert 2 <= len(commits.saved) < len(held)
    assert 2 not in [p.job_id.int for p in commits.saved]


def test_a_failed_reading_after_a_close_still_counts(monkeypatch) -> None:
    """Acceptance 1, its counts right: a page that answered otherwise after a close is a
    failed reading as before, its last try counted."""
    board = Board({job(1): WELDER, job(2): WELDER, job(3): ELSEWHERE}, guard={job(1): "pause"})
    commits = Commits(last_try={uuid.UUID(int=3)})
    done, commits, _ = phase(monkeypatch, board, [listed(n) for n in (1, 2, 3)], commits=commits)
    assert [(p.job_id.int, p.outcome) for p in commits.saved] == [(2, "read"), (3, "unread")]
    assert (done["read"], done["unread"], done["given_up"], done["ended"]) == (1, 1, 1, "done")
