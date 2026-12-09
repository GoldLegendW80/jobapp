"""A35's browserd half, without a browser: whether the apply agent's lease sent anything since its
first act with the capability (tools/sends.py, `actions.run`'s `sent`), the hop guard that fails
closed on a request it cannot read (`Tab._hop`), and the plain name rule of a step's button on
the review lease (`detect.plain_name` in `_review_target`). The same rows on real Chromium are in
test_a35_native.py."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "browser"))

from browserd import detect
from browserd.tools import actions, sends

from tests.browser.test_a33_guard import EMPLOYER, NoFrameError, Request, tab


class Unread:
    """A request Playwright cannot read: each property raises."""

    def __getattr__(self, name: str) -> Any:
        raise NoFrameError(name)


class UnreadUrl(Request):
    @property
    def url(self) -> str:
        raise NoFrameError("url")

    @url.setter
    def url(self, value: str) -> None:
        pass


def test_a_hop_that_cannot_be_read_is_stopped() -> None:
    found = tab("apply_agent")
    found._hop(Unread())
    assert (found.state.blocked, found.state.stopped_kind) == (
        ["unreadable"],
        "redirect:unreadable",
    )
    listed = tab("apply_fill", ("pages",))
    listed._hop(UnreadUrl(EMPLOYER, redirected=True))
    assert listed.state.blocked == ["unreadable"]


def test_a_hop_that_is_read_is_judged_as_before() -> None:
    found = tab("apply_agent")
    found._hop(Request(EMPLOYER, redirected=True))
    found._hop(Request(EMPLOYER))
    assert found.state.blocked == []


class Method:
    def __init__(self, method: Any) -> None:
        self._method = method

    @property
    def method(self) -> Any:
        if isinstance(self._method, Exception):
            raise self._method
        return self._method


@pytest.mark.parametrize(
    ("method", "sent"),
    [
        ("GET", False), ("get", False), ("HEAD", False), ("OPTIONS", False),
        ("POST", True), ("post", True), ("PUT", True), ("PATCH", True), ("DELETE", True),
        ("PROPFIND", True), ("", True), (None, True), (b"GET", True), (NoFrameError("m"), True),
    ],
)  # fmt: skip
def test_a_request_sends_unless_it_is_a_get_head_or_options(method: Any, sent: bool) -> None:
    assert sends.sends(Method(method)) is sent


@pytest.mark.parametrize(
    ("params", "form"),
    [
        ({"reason": "formSubmissionGet"}, True), ({"reason": "formSubmissionPost"}, True),
        ({"reason": "anchorClick"}, False), ({"reason": "scriptInitiated"}, False),
        ({"reason": "other"}, False), ({"reason": "reload"}, False), ({}, True),
        ({"reason": None}, True), (None, True), ("formSubmissionGet", True),
    ],
)  # fmt: skip
def test_a_form_navigation_or_one_that_cannot_be_read_is_a_send(params: Any, form: bool) -> None:
    assert sends.form_asked(params) is form


class Session:
    def __init__(self, fails: bool = False) -> None:
        self.handlers: dict[str, Any] = {}
        self.fails, self.detached = fails, False

    def on(self, event: str, handler: Any) -> None:
        self.handlers[event] = handler

    async def send(self, method: str) -> None:
        if self.fails:
            raise NoFrameError(method)

    async def detach(self) -> None:
        self.detached = True


class Page:
    def __init__(self, closed: bool = False, frames: int = 0) -> None:
        self.closed = closed
        self.main_frame = SimpleNamespace(page=self)
        self.frames = [self.main_frame, *(SimpleNamespace(page=self) for _ in range(frames))]

    def is_closed(self) -> bool:
        return self.closed


class Context:
    """A browser context: its listeners, and a CDP session per tab or cross site frame."""

    def __init__(self, pages: list[Page], refuses: frozenset[int] = frozenset()) -> None:
        self.pages, self.refuses = pages, refuses
        self.listeners: dict[str, Any] = {}
        self.sessions: dict[int, Session] = {}

    def on(self, event: str, handler: Any) -> None:
        self.listeners[event] = handler

    def remove_listener(self, event: str, handler: Any) -> None:
        if self.listeners.get(event) == handler:
            del self.listeners[event]

    async def new_cdp_session(self, target: Any) -> Session:
        if id(target) in self.refuses:
            raise NoFrameError("This frame does not have a separate CDP session")
        self.sessions[id(target)] = Session()
        return self.sessions[id(target)]


def watched(context: Context) -> sends.Watch:
    watch = sends.Watch(context, "e2e-a35")
    asyncio.run(watch.start())
    return watch


def test_the_watch_reads_every_tab_and_each_cross_site_frame() -> None:
    page = Page(frames=2)
    same_process = page.frames[1]
    context = Context([page], refuses=frozenset({id(same_process)}))
    watch = watched(context)
    assert set(context.listeners) == {"request", "page"}
    assert set(context.sessions) == {id(page), id(page.frames[2])}
    assert not watch.sent
    context.listeners["request"](Method("GET"))
    for session in context.sessions.values():
        session.handlers["Page.frameRequestedNavigation"]({"reason": "anchorClick"})
    assert not watch.sent


@pytest.mark.parametrize("where", ["request", "form", "form_in_frame"])
def test_a_post_or_a_form_anywhere_in_the_context_is_a_send(where: str) -> None:
    page = Page(frames=1)
    context = Context([page])
    watch = watched(context)
    if where == "request":
        context.listeners["request"](Method("POST"))
    else:
        target = page if where == "form" else page.frames[1]
        navigation = context.sessions[id(target)].handlers["Page.frameRequestedNavigation"]
        navigation({"reason": "formSubmissionGet", "frameId": "f"})
    assert watch.sent


def test_a_tab_the_watch_cannot_read_is_a_send_but_a_closed_one() -> None:
    open_page, closed = Page(), Page(closed=True)
    context = Context([open_page, closed], refuses=frozenset({id(closed)}))
    assert not watched(context).sent
    context = Context([open_page], refuses=frozenset({id(open_page)}))
    assert watched(context).sent

    class Broken(Context):
        def on(self, event: str, handler: Any) -> None:
            raise NoFrameError(event)

    assert watched(Broken([open_page])).sent


def test_a_new_tab_is_watched_and_one_that_cannot_be_is_a_send() -> None:
    context = Context([Page()])

    async def opened(page: Page) -> sends.Watch:
        watch = sends.Watch(context, "e2e-a35")
        await watch.start()
        context.listeners["page"](page)
        assert len(watch.attaching) == 1
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return watch

    page = Page()
    watch = asyncio.run(opened(page))
    assert id(page) in context.sessions
    assert not watch.sent
    assert watch.attaching == set()
    refused = Page()
    context.refuses = frozenset({id(refused)})
    assert asyncio.run(opened(refused)).sent


def test_the_lease_s_end_closes_the_watch() -> None:
    context = Context([Page()])
    state = actions.State()

    async def end() -> None:
        state.watch = sends.Watch(context, "e2e-a35")
        await state.watch.start()
        state.end()
        await asyncio.sleep(0)

    asyncio.run(end())
    assert state.watch is None
    assert context.listeners == {}
    assert all(session.detached for session in context.sessions.values())


class Lease:
    """`actions.run` on the agent's lease with a fake click: `posts` makes the click send."""

    def __init__(self, purpose: str = "apply_agent") -> None:
        self.context = Context([Page()])
        self.found = tab(purpose)
        self.found.home = self.home  # type: ignore[method-assign]
        self.found.settle = self.settle  # type: ignore[method-assign]

    async def home(self) -> Context:
        return self.context

    async def settle(self, result: dict[str, Any]) -> dict[str, Any]:
        return result

    def tab(self, gate: bool) -> actions.Tab:
        found = actions.Tab(
            request=self.found.request, state=self.found.state, browser=None,
            pacer=SimpleNamespace(), gate=gate, lease_tag="e2e-a35",
        )  # fmt: skip
        found.home = self.home  # type: ignore[method-assign]
        found.settle = self.settle  # type: ignore[method-assign]
        return found

    def call(self, name: str, gate: bool, posts: bool = False) -> dict[str, Any]:
        async def act(found: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
            if gate:
                found.submitted = True
            if posts:
                self.context.listeners["request"](Method("POST"))
            return {"ok": True, "url": "https://jobs.example.org/apply"}

        found = self.tab(gate)
        tools = {**actions.TOOLS, name: act}
        original, actions.TOOLS = actions.TOOLS, tools
        try:
            return asyncio.run(actions.run(found, name, {}))
        finally:
            actions.TOOLS = original


def test_an_act_with_the_capability_says_whether_the_lease_sent_anything() -> None:
    lease = Lease()
    before = lease.call("browser_click", gate=False)
    assert "sent" not in before
    opened = lease.call("browser_click", gate=True)
    assert (opened["submit_clicked"], opened["sent"]) == (True, False)
    assert lease.call("browser_tabs", gate=False)["sent"] is False
    posted = lease.call("browser_click", gate=True, posts=True)
    assert (posted["submit_clicked"], posted["sent"]) == (True, True)
    # Never reset: every later answer says the lease sent something.
    assert lease.call("browser_tabs", gate=False)["sent"] is True


def test_a_chromium_started_again_is_a_send() -> None:
    lease = Lease()
    assert lease.call("browser_click", gate=True)["sent"] is False
    lease.context = Context([Page()])
    assert lease.call("browser_tabs", gate=False)["sent"] is True
    assert lease.call("browser_click", gate=True)["sent"] is True


def test_another_lease_is_never_watched() -> None:
    for purpose in ("apply_fill", "sweep", "apply_submit"):
        lease = Lease(purpose)
        assert "sent" not in lease.call("browser_click", gate=True)
        assert lease.found.state.watch is None


# The review lease's step button: a name with a word of another script, a symbol or a hidden mark
# is not a step, whatever the fold makes of it (the third review of #954).
def facts(name: str, typed: bool = True) -> dict[str, Any]:
    # A39: on a middle step's page (a later step in its indicator), so the names alone decide.
    wizard = {"later_step": True, "fields": 1, "required_boxes": 0, "send_after": False,
              "cut": False}  # fmt: skip
    return {"tag": "button", "type": "submit" if typed else "", "typed": typed, "role": "",
            "names": [name], "wizard": wizard}  # fmt: skip


@pytest.mark.parametrize(
    "name",
    ["Next", "Continue", "Suivant", "Nächster Schritt", "Ｎｅｘｔ", "Con​tinue", "Next →",
     "Valider et continuer", "Continué"],
)  # fmt: skip
def test_a_plain_step_phrase_is_a_step(name: str) -> None:
    assert detect.review_step(facts(name))


@pytest.mark.parametrize(
    "name",
    ["Continue 提交", "Next 送信", "Continue (지원하기)", "Continuer إرسال", "Next ✉",
     "Continue 📨", "Continue", "Next", "Next \U00010d50\U00010d51",
     "Nextᷤͤᷠͩ", "Next⃝", "Next⃤", "Nextͣ",
     "Next\U000e0073\U000e0065\U000e006e\U000e0064", "́Next", "Cоntinue"],
)  # fmt: skip
def test_a_step_phrase_with_another_character_is_not(name: str) -> None:
    assert not detect.review_step(facts(name))


@pytest.mark.parametrize("name", ["提交", "送信する", "Upload ✉", "إرسال"])
def test_a_default_button_named_in_another_script_is_not_a_step(name: str) -> None:
    assert not detect.review_step(facts(name, typed=False))
    assert detect.review_step(facts("Upload", typed=False))


def control(tag: str, kind: str, in_form: bool, **more: Any) -> dict[str, Any]:
    return {"tag": tag, "type": kind, "in_form": in_form, "role": "", "names": ["Apply"], **more}


@pytest.mark.parametrize(
    ("facts", "action", "form"),
    [
        (control("button", "submit", True), "click", True),
        (control("input", "submit", True), "click", True),
        (control("input", "image", True), "click", True),
        (control("input", "text", True), "key", True),
        (control("div", "", False, holds_submit=True), "click", True),
        (control("div", "", False, custom_submit=True), "click", True),
        (control("div", "", False, selector_hit=True), "click", True),
        (control("div", "", False, selector_error=True), "click", True),
        ({**control("div", "", False), "point": control("button", "submit", True)}, "click", True),
        ({**control("div", "", False), "point": None}, "click", True),
        (None, "click", True),
        (control("button", "submit", False), "click", False),
        (control("button", "button", True), "click", False),
        (control("input", "text", True), "click", False),
        (control("input", "button", True), "key", False),
        (control("a", "", True), "click", False),
        (control("input", "text", False), "key", False),
    ],
)  # fmt: skip
def test_an_act_that_submits_a_form_by_itself(facts: Any, action: str, form: bool) -> None:
    assert detect.submits_a_form(facts, action) is form


def test_a_form_submitted_with_the_capability_is_a_send_whatever_followed() -> None:
    lease = Lease()
    found = lease.tab(gate=True)

    async def act(tab: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
        assert tab.judge(control("button", "submit", True), "click", "browser_click") is None
        return {"ok": True, "url": "https://jobs.example.org/apply"}

    original, actions.TOOLS = actions.TOOLS, {**actions.TOOLS, "browser_click": act}
    try:
        clicked = asyncio.run(actions.run(found, "browser_click", {}))
    finally:
        actions.TOOLS = original
    assert (clicked["submit_clicked"], clicked["sent"]) == (True, True)


class Scripted:
    """A tab whose script runs and sends nothing the watch can see."""

    url = "https://jobs.example.org/apply"

    async def evaluate(self, script: str, source: str) -> str:
        return "null"

    async def title(self) -> str:
        return "Apply"


def test_a_script_run_with_the_capability_is_a_send_whatever_followed() -> None:
    lease = Lease()
    assert lease.call("browser_click", gate=True)["sent"] is False

    def evaluated(gate: bool) -> dict[str, Any]:
        found = lease.tab(gate)

        async def page(*args: Any, **kwargs: Any) -> Scripted:
            return Scripted()

        async def dwell() -> None:
            return None

        found.page = page  # type: ignore[method-assign]
        found.pacer = SimpleNamespace(dwell=dwell)
        return asyncio.run(actions.run(found, "browser_evaluate", {"function": "() => 1"}))

    refused = evaluated(gate=False)
    assert (refused["ok"], refused["sent"]) == (False, False)
    ran = evaluated(gate=True)
    assert (ran["ok"], ran["result"], ran["sent"]) == (True, "null", True)
