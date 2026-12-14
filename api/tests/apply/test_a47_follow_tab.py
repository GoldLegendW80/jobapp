"""A47 in the apply agent's session: a tab a posting's Apply opened is followed, and the agent is
told so in the act's answer.

Production, 2026-12-14 (issue #1013): the posting's Apply opened the form in a new tab, the click's
answer and the snapshot after it showed the posting again, and the agent waited for the person.
browserd now selects the new tab itself (`tab_opened`, test_a47_follow_tab in tests/browser); the
session puts one sentence in the view the agent reads ("The click opened a new tab, now
selected: <title>, <url>"), reads the new tab's page, and what it fills there is listed with that
page's labels. A send in the new tab is seen as any other (browserd's `sent`).

No database: the session alone, on a fake lease. Invented hosts only.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.apply import applier
from tests.apply.test_a19_applier import Stop

POSTING = "https://jobs.a47-board.test/offres/a47-0042"
FORM = "https://careers.a47-robotics.test/apply?offer=a47-0042"
TITLE = "Candidature: Ingénieur robotique, Example Robotics"
TEXT = {
    POSTING: '- heading "Ingénieur robotique" [level=1]\n- button "Postuler" [ref=e1]',
    FORM: '- textbox "Prénom" [ref=e2]\n- button "Envoyer ma candidature" [ref=e3]',
}


class Lease:
    """browserd as A47 runs it: Postuler opens the form in a new tab and selects it."""

    def __init__(self, *, late: bool = False, title: str = TITLE) -> None:
        self.tabs, self.current = [POSTING], 0
        self.late, self.title = late, title
        self.pending = False  # a tab the page opened that browserd has not followed yet
        self.calls: list[tuple[str, bool]] = []
        self.sent = False
        self.client = self
        self.lease_id, self._token = "lease-a47", "t"

    async def _held(self) -> None:
        return None

    async def _tool(
        self, lease_id: str, token: str, name: str, args: dict[str, Any], capability: Any
    ) -> dict[str, Any]:
        return self.act(name, args, capability)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.act(name, args or {}, None)

    def _follow(self) -> dict[str, Any]:
        self.tabs.append(FORM)
        self.current, self.pending = len(self.tabs) - 1, False
        return {"tab_opened": {"url": FORM, "title": self.title}}

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        self.calls.append((name, capability is not None))
        url = self.tabs[self.current]
        if name == "browser_snapshot":
            opened = self._follow() if self.pending else {}
            url = self.tabs[self.current]
            return {"ok": True, "url": url, "title": "x", "snapshot": TEXT[url], **opened}
        if name == "browser_wait_for":
            return {"ok": True, **(self._follow() if self.pending else {})}
        if name == "browser_navigate":
            self.tabs[self.current] = args["url"]
            return {"ok": True, "url": args["url"]}
        if name == "browser_tabs":
            if args.get("action") == "select":
                self.current = args["index"]
            listed = [
                {"index": i, "url": u, "current": i == self.current}
                for i, u in enumerate(self.tabs)
            ]
            return {"ok": True, "tabs": listed, "sent": self.sent}
        if name == "browser_click" and args["ref"] in ("e1", "e3") and capability is None:
            return {"ok": False, "error": "submit_permit", "message": "Refused."}
        if name == "browser_click" and args["ref"] == "e1":
            if self.late:
                self.pending = True
                return {"ok": True, "url": url, "sent": False}
            return {"ok": True, "url": url, "sent": False, **self._follow()}
        if name == "browser_click" and args["ref"] == "e3":
            self.sent = True
            return {"ok": True, "url": url, "submit_clicked": True, "sent": True}
        return {"ok": True, "url": url}


def session(lease: Lease, review: bool = False) -> applier.ApplySession:
    async def arm() -> bool:
        return True

    return applier.ApplySession(
        tools=lease,
        capability="cap",
        stop=Stop(),
        arm=arm,
        review=review,
        draw=lambda low, high: 0.0,
    )


def opened_by_the_click(lease: Lease) -> tuple[applier.ApplySession, dict[str, Any]]:
    made = session(lease)
    asyncio.run(made.navigate(POSTING))
    asyncio.run(made.snapshot())
    text, error = asyncio.run(made.interact("browser_click", {"ref": "e1"}))
    assert error is False
    return made, json.loads(text)


def test_the_click_that_opened_a_tab_says_so_and_shows_the_new_tab() -> None:
    lease = Lease()
    made, view = opened_by_the_click(lease)
    assert view["tab"] == (
        f"The click opened a new tab, now selected: {TITLE}, {FORM}. {applier.TAB_OPENED_BACK}"
    )
    assert view["url"] == FORM
    assert view["snapshot"] == TEXT[FORM]
    assert (made.url, made.page) == (FORM, TEXT[FORM])


def test_what_is_filled_in_the_new_tab_is_listed_with_its_labels() -> None:
    lease = Lease()
    made, _ = opened_by_the_click(lease)
    text, error = asyncio.run(made.interact("browser_type", {"ref": "e2", "text": "Camille"}))
    assert error is False
    assert "tab" not in json.loads(text)  # said once, with the act that opened it
    assert [(f["label"], f["value"]) for f in made.filled] == [("Prénom", "Camille")]


def test_a_tab_opened_after_the_answer_is_said_by_the_read_that_followed_it() -> None:
    lease = Lease(late=True)
    made, view = opened_by_the_click(lease)
    assert "tab" in view  # the session's own snapshot after the act followed it
    assert view["tab"].startswith("The page opened a new tab, now selected:")
    assert made.url == FORM

    later = Lease(late=True)
    waiting = session(later)
    asyncio.run(waiting.navigate(POSTING))
    later.pending = True
    text, error = asyncio.run(waiting.wait_for(None, 2.0))
    assert error is False
    assert text.startswith("The page opened a new tab, now selected:")
    assert text.endswith("Read the page again with browser_snapshot.")


def test_the_new_tabs_title_is_page_text_cut_to_one_line() -> None:
    lease = Lease(title="Apply\nnow " + "x" * 2000)
    _, view = opened_by_the_click(lease)
    said = view["tab"]
    assert "\n" not in said
    assert len(said) < 1000


def test_going_back_to_the_first_tab_still_works() -> None:
    lease = Lease()
    made, _ = opened_by_the_click(lease)
    text, error = asyncio.run(made.interact("browser_tabs", {"action": "select", "index": 0}))
    assert error is False
    assert json.loads(text)["url"] == POSTING
    assert made.url == POSTING


def test_a_send_in_the_new_tab_is_seen() -> None:
    lease = Lease()
    made, _ = opened_by_the_click(lease)
    assert made.sent_seen is False  # opening the tab sent nothing
    asyncio.run(made.interact("browser_type", {"ref": "e2", "text": "Camille"}))
    asyncio.run(made.interact("browser_click", {"ref": "e3"}))
    assert made.sent_seen is True
    assert ("browser_click", True) in lease.calls


def test_the_prompt_says_the_app_selects_the_new_tab() -> None:
    prompt = " ".join(applier.PROMPT.split())
    assert "An Apply or a link may open the employer's page in a new tab: the app then selects" in (
        prompt
    )
    assert "your next acts go to that tab" in prompt
    assert "browser_tabs with action list shows the other tabs, and select goes back" in prompt
    assert "while yours stays where it was" not in prompt
