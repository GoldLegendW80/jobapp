"""What each tool does to the lease's page (browser B5), with Playwright MCP's tool names and
argument names. Every tool answers a result, `{"ok": true, ...}` or `{"ok": false, "error":
<code>, "message": <one sentence>}`; a refusal is a result, never an exception, so an agent reads
why. Arguments are checked before the page is touched; the page is then reached through
`Tab.page()` and every action ends with `Tab.settle()`: a tab on a host outside the lease's list
is closed, and the tab acted on is taken back (the navigation that left the list is reported).

Every tool runs through `run`: the tab's URL and its main frame's are checked against the list
each time the tool reaches the page (before it acts or reads), and again before a successful result
leaves, so no content of a page off the list is answered. A server side redirect (3xx) is not seen
by the route guard (Playwright calls a route handler for the first URL of a chain only): the
redirected request is caught by the context's request listener, which stops the load
(`window.stop()`) and records it, and settle() takes the tab back. That request has left by then
(declared open point: browserd cannot hold it through Playwright; its egress proxy, proxy.py,
could refuse a host off the lease's list, while B6's host rule drops private ranges only), but its
page is never read nor acted on.

A discovery (browser B20, tools/discovery.py) is a sweep lease's website search: a normal browser
context (anonymous: a new one, JavaScript on, service workers allowed; signed in, B17: the
person's own persisted context), any public http or https address, at most three tabs, every
Playwright CLI command. Its line (tools/line.py) holds every path: `Tab.judge` reads each
click, Enter, key and typing through `line.control`, and a route on the context
(`Tab._line_route`) refuses a document POST that is no search and a POST whose address applies,
submits, writes to someone, pays, signs out or changes the account; every page of the context
bypasses service workers (CDP `Network.setBypassServiceWorker`), so the page's requests reach
the route while a worker may still register. While the person holds the input (Take over, an
ask's too: live.Live.person_holds, read for each request), the request floor does not apply: the
agent's calls wait, and the person signs in or solves a check. browserd's egress proxy keeps
every request to a public address. A discovery's tab that was closed (the memory guard, a crash,
anything else) is opened again blank in its own context by its next call, which answers
`tab_closed` with the reason code knows (B29, `Tab._reopen`).

One click Apply's agent (A19, owner 2026-11-05: "do it exactly like Mac") holds a lease of
purpose AGENT_PURPOSE: the person's own persisted context, any public http or https address (no
host list; the egress proxy refuses a private one), at most three tabs, every Playwright CLI
command and the file upload of the documents placed on the lease. Its tools may click a submit
element, press Enter in a form or run a script only when the call carries the lease's
capability, which the api sends only while the emergency stop is off (`detect.agent_verdict`);
a result that acted on a submit element says so (`submit_clicked`), and from that first act on
every answer says whether the lease sent anything since (`sent`, A35, tools/sends.py). They type
into any field but
a credential input (hard rule 7: a password or one time code box, a sign in form's box, A29).
The line of a discovery is not applied to it.

Refs are those of the last `browser_snapshot` (Playwright's `aria-ref=eN` selector). A ref the
page no longer has (a re-render) answers `stale_ref`: nothing is clicked elsewhere.
"""

import asyncio
import base64
import contextlib
import logging
import re
import secrets
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from browserd import chromium, detect, pages
from browserd.config import NAVIGATION_S
from browserd.tools import (
    ask_person,
    codes,
    discovery,
    fetch,
    line,
    pacing,
    policy,
    request_signin,
    sends,
)

log = logging.getLogger("browserd")

AGENT_PURPOSE = "apply_agent"
# A20: Review first's apply agent (the review box ticked): the agent's rules of AGENT_PURPOSE,
# but its own tools never act on a submit element (a wizard's step button aside,
# detect.review_step); with the capability only the gate's browser_click passes (routes).
REVIEW_PURPOSE = "apply_review"
# The agent lease's tools that may carry the capability (routes.call_tool): those that act.
AGENT_ACTS = frozenset({
    "browser_click", "browser_type", "browser_press_key", "browser_select_option",
    "browser_check", "browser_file_upload", "browser_evaluate", "browser_type_code",
})  # fmt: skip
# A50: the agent's acts that may fill the page (a key but those that move or close), so its
# apply buttons no longer pass as opening a form (`State.form_acted`).
FILLING = AGENT_ACTS - {"browser_click"}
KEYS_THAT_WRITE_NOTHING = frozenset({
    "Escape", "Tab", "PageDown", "PageUp", "Home", "End", "ArrowDown", "ArrowUp", "ArrowLeft",
    "ArrowRight",
})  # fmt: skip
# A47: a tab a page opened during the apply agent's turn becomes the agent's tab (`follow`): after
# an act of these that the page answered, or before a read; the agent's own tab choice drops it.
FOLLOWED_AFTER = AGENT_ACTS - {"browser_type_code"}  # its answer is the app's fixed words (A25)
FOLLOWED_BEFORE = frozenset({"browser_snapshot", "browser_wait_for"})
OPENED_DROPPED = frozenset(
    {"browser_tabs", "browser_navigate", "browser_navigate_back", "browser_navigate_forward"}
)
ACTION_S = 5.0  # an element's actionability (scroll, hover, click, fill), a failure result past it
SHOT_MAX = 8 * 1024 * 1024
ABOUT_BLANK = "about:blank"
# The calls that may begin a discovery (`Tab.begin_discovery`): a website's start page, or the
# first read of "Anywhere on the web" (jobs J21), which has none.
FIRST_CALLS = frozenset({"browser_navigate", "web_fetch"})
FRAME_DEPTH = 10  # frames followed to the focused element, refused past it
# A C0 or C1 control character, or DEL: typed key by key, a return presses Enter (and submits the
# form), a tab moves the focus. Refused, but for a newline into a multi line field (inserted).
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# The element keys go to: document.activeElement, followed down through open shadow roots, read
# through the prototypes, as an image named `activeElement` takes the document's (named access).
DEEP_FOCUS_JS = """() => {
  const read = (n, type, key) => Object.getOwnPropertyDescriptor(type.prototype, key).get.call(n);
  let e = read(document, Document, "activeElement");
  for (let i = 0, root; e && (root = read(e, Element, "shadowRoot")) && i < 50; i++) {
    const inner = read(root, ShadowRoot, "activeElement");
    if (!inner) break;
    e = inner;
  }
  return e;
}"""
# Its tag in upper case (an XHTML page's are lower case), read through the prototypes (an
# `<object id="body">` takes the document's `body`): BODY is the document's own focus alone.
FOCUS_TAG_JS = """e => {
  const read = (n, type, key) => Object.getOwnPropertyDescriptor(type.prototype, key).get.call(n);
  const doc = key => read(document, Document, key);
  if (!e || e === doc("body") || e === doc("documentElement")) return "BODY";
  const tag = String(read(e, Element, "tagName")).toUpperCase();
  return tag === "BODY" ? "OTHER BODY" : tag;
}"""


HOST_LOGGED = re.compile(r"[a-z0-9.-]{1,253}")
KIND_LOGGED = re.compile(r"[^A-Za-z]")  # a resource type as a log line names it: letters only


def host_of(url: object) -> str:
    """The host of an address as a log line may name it (B19): lower case letters, digits, dots
    and hyphens only, else `unreadable`; never its path, query or user part."""
    try:
        host = urlsplit(url).hostname if isinstance(url, str) else None
    except ValueError:
        host = None
    return host if host and HOST_LOGGED.fullmatch(host) else "unreadable"


def main_navigation(request: Any) -> bool:
    """The request navigates a tab's main frame. A new tab's first request (measured: a link's
    `target=_blank` and a `window.open` with noopener) comes before its frame exists and
    Playwright raises on `request.frame`: it is a tab's main frame all the same (A33)."""
    if not request.is_navigation_request():
        return False
    try:
        frame = request.frame
    except Exception:
        return True
    return frame.parent_frame is None


ROUTE_LOGGED = 40  # a discovery's refused requests logged per lease, at most


def _logged(value: object, size: int = 20) -> str:
    text = value if isinstance(value, str) else ""
    return re.sub(r"\W", "", text)[:size] or "-"


def described(facts: object) -> str:
    """One element's facts as a refusal's warning names them: its tag, role and type, never a
    name (a name is page text: a person's name, a message preview)."""
    if not isinstance(facts, dict):
        return "facts=unreadable"
    return (
        f"tag={_logged(facts.get('tag'))} role={_logged(facts.get('role'))} "
        f"type={_logged(facts.get('type'))}"
    )


def failure(code: str, message: str, rule: str | None = None) -> dict[str, Any]:
    """A failed call's answer. A refusal names its `rule` (browser B25), the one its warning
    logs, so the api can tell the agent and count it."""
    answer: dict[str, Any] = {"ok": False, "error": code, "message": message}
    if rule:
        answer["rule"] = rule
    return answer


MESSAGES = {
    "submit": "Refused: this element submits the form, which only the person's approval does.",
    "danger": "Refused: this element deletes, withdraws or pays, which no tool does.",
    "card_field": "Refused: a payment card field is never filled nor clicked.",
    "credential": (
        "Refused: a password, a one time code or a sign in form's box is the person's, and so "
        "is a box this page does not let the tool read."
    ),
    "submit_permit": "Refused: this may submit the form, and the app's emergency stop is on.",
    "bad_selector": "Refused: a submit selector of this lease is not valid, so nothing is clicked.",
    "unreadable": "Refused: the element could not be read, so nothing is clicked.",
    "stale_ref": "This ref is not on the page any more: take a new snapshot.",
    "host_not_allowed": "Refused: this host is not on the list of this lease.",
    "refused_scheme": "Refused: only http and https pages are opened.",
    "bad_url": "Refused: this address cannot be opened.",
    "not_editable": "Refused: only a text field is typed into.",
    "signin_required": "The website asks to sign in again: the person signs in themselves.",
    # A25: the code the person gave in the app (`type_code`).
    "no_code": "No code waits: the person gave none since your last ask, or it was used. Ask "
    "again with apply_ask_person kind code, or ask them to type it in the browser.",
    "not_code_box": "Refused: this is not a one time code box, so the code was not typed and is "
    "gone. Ask again with apply_ask_person kind code, naming the box, or ask the person to type "
    "it in the browser.",
    "other_site": "Refused: the code goes only to the site that asked for it, on the page of your "
    "ask. It was not typed and is gone.",
    "code_too_long": "Refused: this box did not take the whole code. It was not sent, the box "
    "was emptied and the code is gone: ask the person to type it in the browser.",
    "focus_moved": "The page moved the focus out of the code's boxes while the code was typed, "
    "so it was not sent, the boxes were emptied and the code is gone: ask the person to type it "
    "in the browser.",
    "code_not_sent": "The button that sends the code could not be clicked once the code was "
    "typed, so the boxes were emptied and the code is gone: ask the person to type it in the "
    "browser.",
    "code_on_page": "Refused: the person gave a code on this browser, so no screenshot, script or "
    "wait for a text runs until this session ends. Use browser_snapshot, or wait for a time.",
    "code_history": "Refused: the person gave a code on this browser, and going back or forward "
    "can put it back in a box, so neither is done until this session ends.",
    # The one sentence the person reads when the tools close (actions.close_codes).
    "code_shown": "The code you gave showed again, on the site or in the assistant's own call, "
    "so the assistant stopped: finish in the browser, or apply again.",
    "code_box_kept": "Refused: the app typed the code the person gave into this box, so no key "
    "of yours goes into it.",
    # B20: the search's line (tools/line.py), whatever the tool.
    "line": "Refused: the search never applies, submits a form that is no search, writes to "
    "anyone, pays, signs out or changes the account. Go on another way.",
}


def refused(code: str, rule: str | None = None) -> dict[str, Any]:
    return failure(code, MESSAGES.get(code, "Refused."), rule or code)


class OffList(Exception):  # noqa: N818  a control-flow signal, not an error
    """The tab shows a host off the list (or a hop off it was stopped): `run` takes it back and
    answers host_not_allowed, whatever the tool had done or read."""


class PersonInput(Exception):  # noqa: N818  a control-flow signal
    """The person took back input during a paced action."""


# Added to the original exception of a RefusalRecoveryError, which `run` re-raises: browserd
# could not close a tab off the list or take the page back from an address off it.
GUARD_FAILED_NOTE = "browserd: a guard could not be restored"


class RefusalRecoveryError(Exception):
    """Keep a policy repair failure outside ordinary navigation normalization."""

    def __init__(self, original: Exception):
        super().__init__()
        self.original = original


class UnsupportedDiscovery(Exception):  # noqa: N818
    """A discovery execution boundary could not be established or was lost."""


class TabClosed(Exception):  # noqa: N818  a control-flow signal
    """B29: the discovery's tab was closed and opened again blank (`Tab._reopen`): `run` answers
    `tab_closed` with why, until a navigation loads a page in it."""


# B29: after a close for memory, a discovery's context loads none of these (`Tab._lean_route`).
LEAN_KINDS = frozenset({"image", "media", "font"})
# B35: by default each CDP session with Network on keeps the page's script answers until it loads
# a new document; `_watch` reads none of them.
NO_BODIES = {"maxTotalBufferSize": 0, "maxResourceBufferSize": 0}
TAB_CLOSED_MESSAGE = "The tab was closed and opened again blank: navigate to a page again."
# B36: the apply agent's own words, by the reason code knows (`Tab._why_closed`).
AGENT_CLOSED = {
    "crash": "The tab crashed",
    "memory": "The tab was closed because the browser ran short of memory",
    "other": "The tab was closed",
}
AGENT_CLOSED_NEXT = (
    ", and a blank tab opened in its place: list the other tabs with browser_tabs or open the "
    "page again with browser_navigate, and read it before any act, as a send may have gone."
)


def closed_message(tab: "Tab") -> str:
    if not tab.agent:
        return TAB_CLOSED_MESSAGE
    reason = str((tab.told or {}).get("reason") or "other")
    return AGENT_CLOSED.get(reason, AGENT_CLOSED["other"]) + AGENT_CLOSED_NEXT


@dataclass
class State:
    """What the tools keep for one lease (Lease.scratch): the placed documents and the tab."""

    files: dict[str, bytes] = field(default_factory=dict)
    page: Any = None
    guarded: Any = None  # the context the navigation guard is installed on
    blocked: list[str] = field(default_factory=list)
    discovery: bool = False
    scope: "discovery.Scope | None" = None
    native_context: Any = None
    native_cdp: Any = None
    native_failed: bool = False
    signed_in: bool = False  # B17: discovery in the person's own persisted context
    stopped_kind: str = ""  # the resource type of the navigation `blocked` holds, for the log
    route_logged: int = 0  # B20: the discovery's refused requests logged so far
    # B29: the discovery's page that crashed, the blank page opened in place of a closed one and
    # the close it answers while that page is current and blank, and whether images, media and
    # fonts are left out since a close for memory.
    crashed: Any = None
    reopened: Any = None
    closed: dict[str, Any] | None = None
    lean: bool = False
    # A9: the file chooser the person opened during Apply myself, until a document answers it.
    chooser: Any = None
    chooser_id: int = 0
    # A25: the apply agent's open ask (routes.agent_ask: its id, the tab's host, whether a code
    # may answer it), the code the person gave for it until `type_code` takes it, the boxes its
    # keys went into, every code given on the lease until it ends (no answer holds one,
    # tools/codes.py), and whether one showed, which closes the lease's tools.
    ask_id: str = ""
    ask_host: str = ""
    ask_code: bool = False
    code: str | None = field(default=None, repr=False)
    code_host: str = ""
    code_boxes: list[Any] = field(default_factory=list, repr=False)
    shown: codes.Codes = field(default_factory=codes.Codes, repr=False)
    code_closed: bool = False
    # A35: the sends of the agent's lease since its first act with the capability.
    watch: sends.Watch | None = None
    # A47: the tabs a page opened on the agent's lease while the person did not hold its input,
    # each with the lease's input epoch then, until `follow` takes the last one or drops them.
    opened: list[tuple[Any, int]] = field(default_factory=list, repr=False)
    # A50: the apply agent typed, chose, ticked, uploaded or ran a script on this lease: from then
    # on no apply button passes as opening a form (`detect.opens_form`), whatever the page shows.
    form_acted: bool = False

    def drop_code(self) -> None:
        self.code, self.code_host = None, ""

    def end(self) -> None:
        """The lease ended: its documents and its tab are dropped at once, not when the old
        context's route handler (which holds this state) is collected."""
        self.drop_code()
        self.code_boxes, self.ask_id, self.ask_code = [], "", False
        self.shown, self.code_closed = codes.Codes(), False
        if self.watch is not None:
            self.watch.close()
            self.watch = None
        self.files.clear()
        self.blocked.clear()
        self.stopped_kind, self.route_logged = "", 0
        self.page = self.guarded = self.chooser = None
        self.opened = []
        self.form_acted = False
        self.native_context = self.native_cdp = self.scope = None
        self.crashed = self.reopened = self.closed = None
        self.lean = False


@dataclass
class Tab:
    """One call's view of the lease: its request (hosts, selectors, purpose), its state, the
    Playwright browser, whether the call carries the gate's capability, and the pacer."""

    request: Any
    state: State
    browser: Any
    pacer: pacing.Pacer
    gate: bool = False
    lease_tag: str = ""
    discovery: bool = False
    input_allowed: Callable[[], bool] | None = None
    # B20: the person holds the input of this lease now (live.Live.person_holds): the request
    # floor of a discovery does not apply. None, or a call that raises, is the agent's turn.
    person_holds: Callable[[], bool] | None = None
    # A19: this call acted on a submit element with the capability (the result says so).
    submitted: bool = False
    # A20: on the review lease, this call let the agent act on a submit element as a wizard's
    # step (detect.review_step): the act may have sent the form, so the result says so too.
    step_submit: bool = False
    # A35: that act with the capability submitted a form by itself (detect.submits_a_form).
    form_sent: bool = False
    # A50: this call's click passed as an apply button that opens a form (`opens_form`), or A51
    # as a question's answer (`answers`): the click is watched for a send to the page's own site
    # (`opening_click`).
    opening: bool = False
    # Two browsers at once (2026-11-06): the lease's slot (chromium.Slot), its own contexts and
    # tabs; None with one browser, the lease's context is the person's own (persisted_context).
    slot: Any = None
    # B29: the close of the discovery's tab this call's answer carries (`run`), else None.
    told: dict[str, Any] | None = None
    # A47: the lease's input epoch now (a take over adds one, live.Live.take), and whether no
    # person holds its input now, both read live, so a page listener of an earlier call reads
    # them right.
    epoch: Callable[[], int] | None = None
    agent_input: Callable[[], bool] | None = None

    async def home(self) -> Any:
        """The context the lease's tabs live in, when it is not a discovery's own."""
        if self.slot is not None:
            return await self.slot.home()
        persisted = getattr(self.browser, "persisted_context", None)
        return persisted if persisted is not None else self.browser.browser.contexts[0]

    @property
    def agent(self) -> bool:
        """One click Apply's agent lease (A19), or Review first's (A20)."""
        return getattr(self.request, "purpose", None) in (AGENT_PURPOSE, REVIEW_PURPOSE)

    @property
    def review(self) -> bool:
        """Review first's agent lease (A20): no act of the agent sends the form."""
        return getattr(self.request, "purpose", None) == REVIEW_PURPOSE

    def require_input(self) -> None:
        if self.input_allowed is not None and not self.input_allowed():
            raise PersonInput

    def input_epoch(self) -> int | None:
        """The lease's input epoch, read now; None when it cannot be read."""
        try:
            return 0 if self.epoch is None else int(self.epoch())
        except Exception:
            return None

    def agent_turn_now(self, call: bool = True) -> bool:
        """A47: no person holds the lease's input now, fail closed; with `call`, this call's own
        input check passes too (its epoch is the one it started with)."""
        try:
            away = self.agent_input is None or self.agent_input() is True
            away = away and (self.person_holds is None or self.person_holds() is False)
            return away and (not call or self.input_allowed is None or self.input_allowed())
        except Exception:
            return False

    def held(self) -> bool:
        """The person holds the input now, read at each request (fail closed: False)."""
        try:
            return self.person_holds is not None and self.person_holds() is True
        except Exception:
            return False

    @property
    def hosts(self) -> tuple[str, ...]:
        return self.request.hosts

    def allowed(self, url: str) -> bool:
        """On the lease's list; a discovery (B20): any http or https address (the egress proxy
        refuses a private one)."""
        if url == ABOUT_BLANK:
            return True
        if self.state.discovery or self.agent:
            return discovery.public_url(url)
        return policy.url_verdict(url, self.hosts) is None

    def on_list(self, page: Any) -> bool:
        """The page and its main frame show a host of the list."""
        try:
            return self.allowed(page.url) and self.allowed(page.main_frame.url)
        except Exception:
            return False

    async def begin_discovery(self, scope: "discovery.Scope", name: str, args: dict) -> None:
        """The first call of a discovery makes its context: a navigation (or a fetch,
        FIRST_CALLS), on a browser whose pages are all blank (loaded pages may hold listeners:
        never upgraded). Anonymous: a new context, JavaScript on, service workers allowed, no
        download; signed in (B17): the person's own persisted context. Either way the route of
        the line (`_line_route`) holds every request from the first navigation on, and each
        page bypasses service workers so its requests reach that route (`_watch`). A step that
        fails ends the discovery."""
        if self.state.native_failed:
            raise UnsupportedDiscovery
        given = self.state.scope
        if given is not None:
            if given != scope:
                raise UnsupportedDiscovery
            return
        browser = self.browser.browser
        mine = (
            self.slot.pages()
            if self.slot is not None
            else [p for c in browser.contexts for p in chromium.lease_pages(c)]
        )
        # The first call is a navigation, or a web_fetch: "Anywhere on the web" (jobs J21) has
        # no start page, and its first read may be a fetch; its context is made all the same.
        if name not in FIRST_CALLS or any(p.url != ABOUT_BLANK for p in mine):
            raise UnsupportedDiscovery
        self.state.discovery = True
        self.state.signed_in = scope.signed_in
        try:
            async with asyncio.timeout(ACTION_S):
                options = {
                    "java_script_enabled": True,
                    "service_workers": "allow",
                    "accept_downloads": False,
                }
                if scope.signed_in:
                    context = await self.home()
                elif self.slot is not None:
                    context = await self.slot.new_context(**options)
                else:
                    context = await browser.new_context(**options)
                self.state.native_context = self.state.guarded = context
                await context.route("**/*", self._line_route)
                context.on("request", self._hop)
                context.on("page", self.extra_page)
                mine = chromium.lease_pages(context)
                page = mine[0] if mine else await context.new_page()
                self.state.page = page
                for other in chromium.lease_pages(context):
                    if other is not page:
                        await other.close()
                await self._watch(page)
                self.state.scope = scope
        except Exception as exc:
            await self.close_discovery()
            raise UnsupportedDiscovery from exc

    async def _watch(self, page: Any) -> None:
        """Every request of the page reaches the route: its service workers are bypassed (one
        may still register and run; its own fetches, the site's code, are not seen: declared).
        A crash of the page is noted, so its next call opens it again (B29). The session keeps
        no answer of the page (`NO_BODIES`, B35)."""
        page.on("crash", self._crashed)
        client = await page.context.new_cdp_session(page)
        await client.send("Network.enable", NO_BODIES)
        await client.send("Network.setBypassServiceWorker", {"bypass": True})

    def _crashed(self, page: Any) -> None:
        self.state.crashed = page

    def _watch_crash(self, page: Any) -> None:
        """B36: a crash of the apply agent's tab is noted, so its next call opens it again."""
        with contextlib.suppress(Exception):
            page.on("crash", self._crashed)

    async def _lean_route(self, route: Any, request: Any) -> None:
        """B29: after a close for memory, no image, media or font of the context loads; every
        other request falls back to the route of the line, registered before it. While the
        person holds the input, the page loads whole for them."""
        try:
            lean = self.state.lean and request.resource_type in LEAN_KINDS and not self.held()
        except Exception:
            lean = False  # unread: the line's route decides, as for any request
        if lean:
            await route.abort("blockedbyclient")
            return
        await route.fallback()

    def _why_closed(self, page: Any) -> tuple[str, int | None]:
        """Why the discovery's tab closed, only as code knows it: the memory guard's own record
        (chromium.MEMORY_CLOSED), the page's crash event, else `other`."""
        if page is self.state.crashed:
            self.state.crashed = None
            return "crash", None
        try:
            used = chromium.MEMORY_CLOSED.get(page)
        except TypeError:  # a page that cannot be a weak key was never recorded
            used = None
        return ("memory", used) if used is not None else ("other", None)

    async def _reopen(self, closed: Any, context: Any) -> Any:
        """B29: the discovery's tab was closed (the memory guard, a crash, anything else). A
        blank page of the lease's own context takes its place, as a person opens a new tab: the
        context's route of the line, its redirect and page listeners hold it as they held the
        first page, and `_watch` bypasses its service workers. After a close for memory the
        context loads no image, media or font (`_lean_route`). A step that fails ends the
        discovery, as a failed start does. B36: the apply agent's tab the same way, in the
        lease's home context with its guard, its images kept; a step that fails is the call's
        page error, and the lease goes on."""
        reason, used_mib = self._why_closed(closed)
        if not closed.is_closed():
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.close_page(closed), ACTION_S)
        try:
            async with asyncio.timeout(ACTION_S):
                lean = reason == "memory" and self.state.discovery
                if lean and not self.state.lean:
                    await context.route("**/*", self._lean_route)
                    self.state.lean = True
                open_now = chromium.lease_pages(context)
                blank = [p for p in open_now if p.url == ABOUT_BLANK and not p.is_closed()]
                page = blank[0] if blank else await context.new_page()
                if self.state.discovery:
                    await self._watch(page)
                else:
                    self._watch_crash(page)
        except Exception as exc:
            if not self.state.discovery:
                raise
            await self.close_discovery()
            raise UnsupportedDiscovery from exc
        self.state.page = self.state.reopened = page
        self.state.closed = {
            "id": secrets.token_hex(4),
            "reason": reason,
            **({"used_mib": used_mib} if used_mib is not None else {}),
            "media_blocked": self.state.lean,
        }
        log.warning(
            "lease %s: the tab was closed and opened again blank: reason=%s",
            self.lease_tag,
            reason,
        )
        return page

    async def _line_route(self, route: Any, request: Any) -> None:
        """The request floor of the line (line.request_refused): a refused document of the
        tab's main frame is a stopped navigation (settle() says so); any other refused request
        fails alone and the page goes on without it. A refused document (a form's POST) is
        answered 204 No Content, which Chromium never commits, so the tab stays on the page it
        was on: an abort committed Chromium's own error page, `chrome-error://`, and the
        agent's next call was refused off the list (part B of B20, test_b20_native)."""
        # Fail closed: a request that cannot be read is refused, and nothing read below (its
        # kind, its address for the log) can keep it from being refused (part A of B20 found an
        # unbound `kind` there).
        kind = "unknown"
        if not self.state.native_failed and self.held():
            # The person holds the input (Take over, an ask's included): their own sign in, a
            # check's verify POST. The control floor and the script guard are the agent's tools
            # only, and its calls wait meanwhile. Read again for each request: from the moment
            # the input goes back (Give back, TAKEOVER_S, the holder's view gone past the grace,
            # the lease's end), the floor applies, to requests queued before it too.
            await route.fallback()
            return
        try:
            frame = request.frame if request.is_navigation_request() else None
            main = frame is not None and frame.parent_frame is None
        except Exception:  # a service worker's request has no frame: not a document
            frame, main = None, False
        try:
            kind = "document" if frame is not None else str(request.resource_type or "")
            why = line.request_refused(request.method, request.url, kind)
        except Exception:
            why = "unreadable"
        if self.state.native_failed:
            why = why or "ended"
        if why is None:
            await route.fallback()
            return
        try:
            url = str(request.url)
        except Exception:
            url = ""
        if main and not self.state.blocked:
            self.state.blocked.append(url[:200] or "unreadable")
            self.state.stopped_kind = f"{kind}:{why}"
        if self.state.route_logged < ROUTE_LOGGED:
            self.state.route_logged += 1
            log.warning(
                "lease %s: a request refused by the line: %s host=%s kind=%s",
                self.lease_tag,
                why,
                host_of(url),
                KIND_LOGGED.sub("", kind)[:20] or "unknown",
            )
        if frame is not None:
            await route.fulfill(status=204, body="")
            return
        await route.abort("blockedbyclient")

    def last_page(self, page: Any) -> bool:
        """`page` is the browser's last open page, every context's counted as
        chromium.guard_memory counts them; True when they cannot be read."""
        try:
            contexts = self.browser.browser.contexts
            others = (p for c in contexts for p in chromium.lease_pages(c) if p is not page)
            return not any(not p.is_closed() for p in others)
        except Exception:
            return True

    async def close_page(self, page: Any) -> None:
        """Closes a page of the discovery. Chromium quits when its last window closes, and the
        lease with it (measured on Chromium 156, B29): the browser's last page gets a blank one
        in its own context first, as chromium.guard_memory does; any other page closes first,
        so a context never opens one past TABS_MAX. A last page that stays alone stays open."""
        if self.last_page(page):
            await page.context.new_page()
            if self.last_page(page):  # the blank page was closed (extra_page, a failed watch)
                raise RuntimeError("the browser's last page is not closed")
        await page.close()

    async def close_discovery(self) -> None:
        self.state.native_failed = True
        if self.state.signed_in:  # never the person's own context: the discovery tab only
            if self.state.page is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self.close_page(self.state.page), ACTION_S)
            return
        if self.state.native_context is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.state.native_context.close(), ACTION_S)

    async def extra_page(self, page: Any) -> None:
        """A tab the page or the agent opened: watched as the first one, closed past TABS_MAX
        (SPEC-browser: three tabs a session)."""
        if chromium.own_tab(page):
            return
        try:
            if len(chromium.lease_pages(page.context)) > discovery.TABS_MAX:
                await asyncio.wait_for(page.close(), ACTION_S)
                return
            await self._watch(page)
        except Exception:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(page.close(), ACTION_S)

    async def _guard(self, route: Any, request: Any) -> None:
        # A navigation of a tab's main frame to a host outside the list (a link, a redirect, a
        # window.open) never leaves: it is aborted here, and settle() reports it.
        try:
            url = str(request.url)
            off = main_navigation(request) and not self.allowed(url)
        except Exception:  # refused, never raised: Playwright throws it at its next call (A33)
            url, off = "unreadable", True
        if off:
            self.state.blocked.append(url[:200])
            await route.abort("blockedbyclient")
            return
        await route.fallback()

    def _hop(self, request: Any) -> None:
        # A redirect hop of a main frame navigation to a host off the list: the route guard never
        # sees it (Playwright routes the first address of a chain only), so its load is stopped
        # here and settle() takes the tab back. A discovery's hop to any public address goes on,
        # but to a sign out address (line.signs_out): stopped and answered `line`, though the
        # hop has left by then (declared: a redirect is seen after it is sent); not while the
        # person holds the input (Tab.held), as the route.
        # A request that cannot be judged is a hop off the list (A35, fail closed).
        try:
            if request.redirected_from is None or not main_navigation(request):
                return
            url = str(request.url)
            if self.allowed(url) and not (
                self.state.discovery and line.signs_out(url) and not self.held()
            ):
                return
            kind = "redirect"
        except Exception:
            url, kind = "unreadable", "redirect:unreadable"
        self.state.blocked.append(url[:200])
        self.state.stopped_kind = kind
        try:
            frame = request.frame
        except Exception:  # a new tab's first chain: settle() closes the tab off the list
            return
        asyncio.ensure_future(stop_loading(frame))  # noqa: RUF006  fire and forget, the page owns it

    async def guard(self) -> Any:
        """The context the lease's tabs live in, with the navigation guard installed on it once
        (a Chromium started again, browserd/handoff.py, is a new context: guarded again)."""
        if self.state.discovery:
            if self.state.native_context is None or self.state.native_failed:
                raise UnsupportedDiscovery
            return self.state.native_context
        context = await self.home()
        if self.state.guarded is not context:
            await context.route("**/*", self._guard)
            context.on("request", self._hop)
            hosts, tag = self.hosts, self.lease_tag
            if self.agent:  # A19: a tab of any public address stays, at most TABS_MAX
                for tab in chromium.lease_pages(context):
                    self._watch_crash(tab)
                context.on("page", lambda tab: asyncio.ensure_future(self.agent_page(tab)))
            else:
                context.on(
                    "page",
                    lambda tab: asyncio.ensure_future(close_off_list(tab, hosts, tag)),
                )
            if self.request.purpose == "apply_manual":
                # A listener makes Playwright intercept every chooser: no dialog over a folder.
                for tab in chromium.lease_pages(context):
                    tab.on("filechooser", self._chosen)
                context.on("page", lambda tab: tab.on("filechooser", self._chosen))
            self.state.guarded = context
        return context

    async def watch_sends(self) -> None:
        """A35: from the agent's first act with the capability, every send of the lease's
        context is noted (tools/sends.py). A context that is not the one watched (a Chromium
        started again) was not watched meanwhile: a send, fail closed."""
        context = await self.home()
        watch = self.state.watch
        if watch is not None and watch.context is context:
            return
        fresh = sends.Watch(context, self.lease_tag)
        if watch is not None:
            watch.close()
            fresh.sent = True
        self.state.watch = fresh
        await fresh.start()

    async def has_sent(self) -> bool:
        watch = self.state.watch
        if watch is None:
            return True
        try:
            same = watch.context is await self.home()
        except Exception:
            same = False
        return watch.sent or not same

    async def agent_page(self, page: Any) -> None:
        """A19: a tab the page opened on the agent's lease stays (a posting's Apply often opens
        one), closed past TABS_MAX; one off a public address is closed as settle() closes it."""
        if chromium.own_tab(page):
            return
        self._watch_crash(page)
        epoch = self.input_epoch()
        if epoch is not None and self.agent_turn_now(call=False):
            self.state.opened = [*self.state.opened, (page, epoch)][-discovery.TABS_MAX :]
        with contextlib.suppress(Exception):
            if len(chromium.lease_pages(page.context)) > discovery.TABS_MAX:
                await asyncio.wait_for(page.close(), ACTION_S)

    def _chosen(self, chooser: Any) -> None:
        self.state.chooser = chooser
        self.state.chooser_id += 1

    async def page(self, blank_ok: bool = False, tabs: bool = False) -> Any:
        """The page the call acts on. A discovery's tab that was closed is opened again blank
        (B29, `_reopen`) and the call answers `tab_closed`; so does every later call while that
        blank page is current, but a navigation (`blank_ok`). The tab tools (`tabs`) act all the
        same, so the app can give the agent its tab back; their answer names the close too. The
        apply agent's tab that crashed or was closed goes the same way (B36)."""
        context = await self.guard()
        current = self.state.page
        if self.state.discovery or (self.agent and current is not None):
            if current is None:
                raise UnsupportedDiscovery
            fresh = current.is_closed() or current is self.state.crashed
            if fresh:
                current = await self._reopen(current, context)
            reopened = self.state.reopened
            if reopened is not None and (reopened.is_closed() or reopened.url != ABOUT_BLANK):
                self.state.reopened = self.state.closed = None
            if self.state.closed is not None and current is self.state.reopened:
                self.told = self.state.closed
                if not tabs and (fresh or not blank_ok):
                    raise TabClosed
        open_now = chromium.lease_pages(context)
        if current is None or current.is_closed() or current not in open_now:
            current = open_now[0] if open_now else await context.new_page()
            self.state.page = current
        page = await pages.front(current)
        if not self.on_list(page) or self.state.blocked:
            raise OffList
        return page

    async def settle(self, result: dict[str, Any]) -> dict[str, Any]:
        if self.state.native_failed:
            return failure(discovery.UNSUPPORTED, "Refused: native discovery is unavailable.")
        context = self.state.native_context or await self.home()
        for other in chromium.lease_pages(context):
            off = not self.allowed(other.url)
            if other is not self.state.page and off:
                log.warning("lease %s: a tab outside the allow list closed", self.lease_tag)
                try:
                    await (self.close_page(other) if self.state.discovery else other.close())
                except Exception as exc:
                    raise RefusalRecoveryError(exc) from exc
        page = self.state.page
        left = page is not None and not page.is_closed() and not self.on_list(page)
        if left or self.state.blocked:
            # The target's host only, for the next diagnosis (B19): never a path or a query;
            # and what was stopped (a document, a redirect hop: the resource type CDP or
            # Playwright gave, 2026-10-30).
            stopped = host_of(self.state.blocked[0] if self.state.blocked else page.url)
            kind = self.state.stopped_kind if self.state.blocked else "committed"
            try:
                if left:
                    with contextlib.suppress(Exception):  # no history, a timeout: the blank then
                        await page.go_back(timeout=ACTION_S * 1000)
                    if not self.on_list(page):
                        await page.goto(ABOUT_BLANK)
                self.state.blocked.clear()
                self.state.stopped_kind = ""
                log.warning(
                    "lease %s: a navigation outside the allow list stopped: host=%s kind=%s",
                    self.lease_tag,
                    stopped,
                    re.sub(r"[^A-Za-z:_]", "", kind)[:40] or "unknown",
                )
                if self.state.discovery:
                    return {**refused("line"), "url": page.url if page else None}
                return {**refused("host_not_allowed"), "url": page.url if page else None}
            except Exception as exc:
                raise RefusalRecoveryError(exc) from exc
        return result

    async def element(self, args: dict[str, Any]) -> tuple[Any, Any]:
        """The element the ref names, with its facts; (None, failure) when it is gone."""
        ref = policy.ref_of(args)  # a malformed ref is bad_args before the page is touched
        page = await self.page()
        locator = page.locator(f"aria-ref={ref}")
        try:
            if await locator.count() != 1:
                return None, refused("stale_ref")
        except Exception:
            return None, refused("stale_ref")
        return locator, None

    async def facts(self, target: Any, point: bool = False) -> Any:
        """FACTS_JS on the element; with `point`, the element a click lands on too (read after
        the approach, so at the place the click happens)."""
        try:
            return await target.evaluate(
                detect.FACTS_JS,
                {"sels": list(self.request.submit_selectors), "point": point},
            )
        except Exception:
            return None

    def judge(
        self, facts: Any, action: str, tool: str, args: dict | None = None
    ) -> dict[str, Any] | None:
        if self.agent:
            code = detect.agent_verdict(facts, action=action)
            if code is None:
                return None
            if code == "submit" and self.review and detect.review_step(facts, action=action):
                # A20: a wizard's Next or a default submit with no send word, never its send;
                # traced, as it may send the form all the same (the api's `step_submit`).
                self.step_submit = True
                log.info("lease %s: %s on a submit element, a step", self.lease_tag, tool)
                return None
            if code == "submit" and self.opens_form(facts, action, tool):
                return None
            if code == "submit" and self.answers(facts, action, tool):
                return None
            if code != "credential" and self.gate:
                # The capability: the api read the emergency stop off just before this call.
                self.submitted = True
                self.form_sent = self.form_sent or detect.submits_a_form(facts, action)
                log.info("lease %s: %s on a submit element, permitted", self.lease_tag, tool)
                return None
            if code == "credential":
                log.warning("lease %s: %s refused: %s", self.lease_tag, tool, code)
                return refused(code)
            # Expected before every send: the api reads the emergency stop, then sends the act
            # again with the capability. Info, so a WARNING still means a real refusal.
            log.info("lease %s: %s refused: submit_permit rule=%s", self.lease_tag, tool, code)
            return refused("submit_permit", code)
        if self.discovery:
            code = line.control(facts, "key" if action == "key" else action)
            if not code:
                return None
            log.warning(
                "lease %s: %s refused by the line: %s %s",
                self.lease_tag,
                tool,
                code,
                described(facts),
            )
            return refused(code)
        code = detect.verdict(
            facts, action=action, profile_edit=self.request.purpose == "profile_edit"
        )
        if code is None or (code == "submit" and self.gate and tool == "browser_click"):
            if code == "submit":
                log.info("lease %s: gate click on a submit element", self.lease_tag)
            return None
        log.warning("lease %s: %s refused: %s", self.lease_tag, tool, code)
        return refused(code)

    def opens_form(self, facts: Any, action: str, tool: str) -> bool:
        """A50: on the review lease, without the capability, an apply button that sends no filled
        form opens it (`detect.opens_form`), until the agent's first act that fills the lease."""
        if not self.review or self.gate or self.state.form_acted or tool != "browser_click":
            return False
        # A take over (an ask included) may have filled what the page no longer shows.
        if self.input_epoch() != 0 or not detect.opens_form(facts, action=action):
            return False
        log.info(
            "lease %s: %s on an apply button with nothing filled, let through", self.lease_tag, tool
        )
        self.opening = True
        return True

    def answers(self, facts: Any, action: str, tool: str) -> bool:
        """A51: on the review lease, without the capability, a choice that answers a question of
        the form (`detect.answers_question`: "Yes", "No"), watched as an apply button's click."""
        if not self.review or self.gate or tool != "browser_click":
            return False
        if not detect.answers_question(facts, action=action):
            return False
        log.info("lease %s: %s on a question's answer, let through", self.lease_tag, tool)
        # The form holds an answer now: no apply button passes as opening it (`opens_form`).
        self.state.form_acted = True
        self.opening = True
        return True

    async def opening_click(self, act: Callable[[], Awaitable[Any]]) -> Any:
        """A50: the click of an apply button `opens_form` let through (A51: or of an answer
        `answers` let through), watched (tools/sends.py)
        until the page settled: a request other than GET, HEAD or OPTIONS to the page's own site,
        or a form's navigation, makes it a step that may have sent (`step_submit`), which the api
        records as a possible send. A watch that cannot start counts as one."""
        if not self.opening:
            return await act()
        watch: sends.Watch | None = None
        try:
            page = await self.page()
            watch = sends.Watch(await self.home(), self.lease_tag, site=page.url)
            await watch.start()
        except Exception:
            self.step_submit = True
        try:
            return await act()
        finally:
            if watch is not None:
                watch.close()
                if watch.sent:
                    self.step_submit = True
            if self.step_submit:
                log.info("lease %s: the let through click may have sent", self.lease_tag)

    async def approach(self, locator: Any) -> None:
        """The paced way to an element: dwell, scroll into view, hover, a short pause."""
        await self.pacer.dwell()
        self.require_input()
        await locator.scroll_into_view_if_needed(timeout=ACTION_S * 1000)
        self.require_input()
        await locator.hover(timeout=ACTION_S * 1000)
        await self.pacer.hover()
        self.require_input()


async def stop_loading(frame: Any) -> None:
    # Committed already, or the frame gone: settle() takes the tab back.
    with contextlib.suppress(Exception):
        await frame.evaluate("() => window.stop()")


async def run(tab: Tab, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """One tool on the lease's tab. Its arguments are checked first; then every reach of the page
    (Tab.page) checks the tab: off the list (a redirect that committed, a hop seen between calls)
    it is taken back and the call answers host_not_allowed before the tool acts or reads further.
    A result is answered only while the tab is still on the list (settle)."""
    marker, scope = args.get("_discovery"), None
    if (
        tab.state.discovery
        and marker is None
        and name not in {"browser_snapshot", "browser_wait_for"}
    ):
        log.warning(
            "lease %s: %s refused: %s rule=no_marker", tab.lease_tag, name, discovery.UNSUPPORTED
        )
        return failure(
            "unsupported_discovery",
            "Refused: this lease requires discovery permission.",
            "no_marker",
        )
    if marker is not None:
        if (
            marker != discovery.MARKER
            or tab.request.purpose != "sweep"
            or tab.gate
            or name not in discovery.TOOLS
        ):
            log.warning(
                "lease %s: %s refused: %s rule=not_a_sweep_tool",
                tab.lease_tag,
                name,
                discovery.UNSUPPORTED,
            )
            return failure(
                "unsupported_discovery",
                "Refused: discovery is limited to a search sweep.",
                "not_a_sweep_tool",
            )
        scope = discovery.Scope.parse(args.get("_discovery_scope"))
    if tab.state.shown:
        if tab.state.code_closed or tab.state.shown.found(args):
            return close_codes(tab, name)
        if name in CODE_HIDDEN or (name == "browser_wait_for" and CODE_FINDS & set(args)):
            return refused("code_on_page")
        if name in CODE_HISTORY:
            return refused("code_history")
        if name == "browser_press_key" and await code_focused(tab):
            return refused("code_box_kept")
    if name not in CODE_KEEPS:
        tab.state.drop_code()
    if tab.agent and name in OPENED_DROPPED:
        tab.state.opened = []
    opened = await follow(tab) if tab.agent and name in FOLLOWED_BEFORE else None
    answer = await _run(tab, name, args, marker, scope)
    if tab.agent and name in FOLLOWED_AFTER and answer.get("ok"):
        opened = await follow(tab)
    if opened is not None:
        answer = {**answer, "tab_opened": opened}
    if tab.state.shown and tab.state.shown.found(answer):
        return close_codes(tab, name)
    if tab.agent and tab.state.watch is not None:
        return {**answer, "sent": await tab.has_sent()}
    return answer


async def follow(tab: Tab) -> dict[str, Any] | None:
    """A47: the last tab a page opened on the apply agent's lease (`State.opened`) becomes the
    tab its tools act on and is brought to the front, as a person's browser shows a new tab; its
    address and title for the answer. None, and the tabs dropped, when none is still open and on
    the list, or the person took the input over since it opened (the input epoch moved) or holds
    it now: then the agent's tab stays. A switch acts on no page: it sends nothing."""
    opened, tab.state.opened = tab.state.opened, []
    if not opened:
        return None
    now = tab.input_epoch()
    if now is None or not tab.agent_turn_now():
        return None
    try:
        context = await tab.home()
        open_now = chromium.lease_pages(context)
        kept = [
            page
            for page, epoch in opened
            if epoch == now
            and page is not tab.state.page
            and not page.is_closed()
            and any(page is other for other in open_now)
            and tab.on_list(page)
        ]
        if not kept:
            return None
        page = await pages.front(kept[-1])
    except Exception as exc:
        log.warning("lease %s: a new tab not followed: %s", tab.lease_tag, type(exc).__name__)
        return None
    tab.state.page = page
    log.info("lease %s: the agent's tab is the new tab a page opened", tab.lease_tag)
    return {"url": page.url, "title": await title(page)}


async def _run(
    tab: Tab, name: str, args: dict[str, Any], marker: Any, scope: "discovery.Scope | None"
) -> dict[str, Any]:
    try:
        try:
            if marker is not None:
                if scope is None:
                    raise UnsupportedDiscovery
                await tab.begin_discovery(scope, name, args)
                tab.discovery = True
            if tab.agent and tab.gate and name in AGENT_ACTS:
                await tab.watch_sends()
            if (
                tab.agent
                and name in FILLING
                and not (name == "browser_press_key" and args.get("key") in KEYS_THAT_WRITE_NOTHING)
            ):
                tab.state.form_acted = True
            try:
                result = await TOOLS[name](tab, args)
            finally:
                if tab.form_sent and tab.state.watch is not None:
                    tab.state.watch.saw("form")
        except UnsupportedDiscovery:
            log.warning(
                "lease %s: %s refused: %s rule=boundary", tab.lease_tag, name, discovery.UNSUPPORTED
            )
            return failure(
                discovery.UNSUPPORTED,
                "Refused: this native discovery flow is unsupported.",
                "boundary",
            )
        except TabClosed:
            return {
                **failure("tab_closed", closed_message(tab)),
                "url": ABOUT_BLANK,
                "tab_closed": dict(tab.told or {}),
            }
        except OffList:
            log.warning("lease %s: %s refused: host_not_allowed", tab.lease_tag, name)
            return await tab.settle(refused("host_not_allowed"))
        except PersonInput:
            return failure("person_input", "Refused: the person holds the input.")
        if tab.submitted and result.get("ok"):
            result = {**result, "submit_clicked": True}
        if tab.step_submit:
            # Failed or not: the act may have reached the page before the failure.
            result = {**result, "step_submit": True}
        answer = await tab.settle(result) if result.get("ok") else result
        # B29: a navigation or a tab tool on the blank page opened again still names the close.
        return {**answer, "tab_closed": dict(tab.told)} if tab.told else answer
    except RefusalRecoveryError as exc:
        # The original still propagates; its note tells routes.call_tool to answer guard_failed,
        # never the catch all's page_error (round 2 of PR 720).
        exc.original.add_note(GUARD_FAILED_NOTE)
        raise exc.original from None
    except Exception as exc:
        if name != "browser_navigate":
            raise
        from playwright.async_api import Error

        if not isinstance(exc, Error):
            raise
        found = NET_ERROR.search(str(exc))
        log.warning(
            "lease %s: browser_navigate failed: %s net=%s",
            tab.lease_tag,
            type(exc).__name__,
            found.group(0) if found else "-",
        )
        return failure("navigation_failed", "The page did not let this navigation finish.")


async def close_off_list(tab: Any, hosts: tuple[str, ...], lease_tag: str) -> None:
    """A new tab stays only on the list or at the exact internal blank used by the memory
    guard. Navigation off the list is still aborted by the navigation guard."""
    if chromium.own_tab(tab):
        return
    with contextlib.suppress(Exception):
        await tab.wait_for_load_state("domcontentloaded", timeout=10_000)
    if (
        not tab.is_closed()
        and tab.url != ABOUT_BLANK
        and policy.url_verdict(tab.url, hosts) is not None
    ):
        log.warning("lease %s: a tab outside the allow list closed", lease_tag)
        with contextlib.suppress(Exception):
            await tab.close()


async def title(page: Any) -> str:
    # A navigation under way (a redirect the page started) destroys the context title() reads.
    try:
        return await page.title()
    except Exception:
        return ""


def _chooser(tab: Tab) -> dict[str, Any]:
    return (
        {"chooser": True, "chooser_id": tab.state.chooser_id}
        if tab.state.chooser is not None
        else {}
    )


async def _here(tab: Tab) -> dict[str, Any]:
    page = await tab.page()
    return {"ok": True, "url": page.url, "title": await title(page), **_chooser(tab)}


async def snapshot(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    page = await tab.page()
    limit = policy.DISCOVERY_SNAPSHOT_MAX if tab.state.discovery else policy.SNAPSHOT_MAX
    text, cut = policy.cut_snapshot(await pages.snapshot_for_ai(page), limit)
    text = await boxes_hidden(tab, page, text)
    native_files = await pages.native_files(page, text)
    credentials = await pages.credentials(page, text)
    return {
        "ok": True,
        "url": page.url,
        "title": await title(page),
        "snapshot": text,
        "native_files": native_files,
        "credentials": credentials,
        "cut": cut,
        **_chooser(tab),
    }


async def navigate(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    url = args.get("url")
    code = policy.url_verdict(url, tab.hosts)
    if (
        (tab.state.discovery or tab.agent)
        and code == "host_not_allowed"
        and discovery.public_url(url)
    ):
        code = None  # B20, A19: any public address (the egress proxy refuses a private one)
    if code:
        log.warning(
            "lease %s: browser_navigate refused: %s host=%s", tab.lease_tag, code, host_of(url)
        )
        return refused(code)
    if tab.state.discovery and line.signs_out(url):
        # B20: a sign out address never opens (line.signs_out), refused before the dwell; the
        # route refuses it too, from a link, a script or a popup.
        log.warning(
            "lease %s: browser_navigate refused by the line: sign_out host=%s",
            tab.lease_tag,
            host_of(url),
        )
        return refused("line")
    page = await tab.page(blank_ok=True)
    await tab.pacer.dwell()
    # Apply myself may open its form during PERSON_TIME. Automated navigation must still own
    # input after both pacing and the helper's awaited focus, immediately before goto.
    before_input = tab.require_input if tab.request.purpose != "apply_manual" else None
    result = await pages.navigate(page, args["url"], before_input=before_input)
    if result.get("ok"):
        await tab.pacer.read()
    elif tab.discovery or tab.agent:
        # Why a page of a search or of the apply agent did not load: the failure, Chromium's net
        # error if it named one, and the target's host; never its path or query (a person's
        # profile names them).
        found = NET_ERROR.search(str(result.get("detail") or ""))
        log.warning(
            "lease %s: browser_navigate failed: %s net=%s host=%s",
            tab.lease_tag,
            result.get("error"),
            found.group(0) if found else "-",
            host_of(url),
        )
    return await tab.settle(result)


NET_ERROR = re.compile(r"net::ERR_[A-Z_]{1,60}|interrupted by another navigation|Timeout")


async def click(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    button = args.get("button", "left")
    if button not in ("left", "right", "middle") or args.get("modifiers"):
        return failure("bad_args", "Only a plain click is allowed, with no modifier key.")
    locator, gone = await tab.element(args)
    if gone:
        return gone
    try:
        await tab.approach(locator)
    except Exception as exc:
        if not tab.discovery or type(exc).__name__ != "TimeoutError":
            raise
        return await not_ready(tab, locator, exc)
    facts = await tab.facts(locator, point=True)
    no = tab.judge(facts, "click", "browser_click")
    if no:
        return no
    tab.require_input()

    async def act() -> dict[str, Any]:
        await locator.click(
            button=button,
            click_count=2 if args.get("doubleClick") else 1,
            timeout=ACTION_S * 1000,
        )
        return await tab.settle(await _here(tab))

    return await tab.opening_click(act)


# Round 2 (sweep of 2026-10-30, 14:42): the first click on Welcome to the Jungle's cookie
# banner failed with a bare TimeoutError: the element never became ready for the pointer within
# ACTION_S (Playwright's hover waits for it to be visible, stable and to receive the events), and
# neither the agent nor the log said why. A discovery's click that times out on the way to its
# element now answers why, from Playwright's own words (ACTIONABILITY, never the page's) and from
# where a click would land: another element there (an overlay, a banner, transparent or not) is
# `element_covered`, naming that element's tag and role in the log, never its text; else a
# `page_error` saying the element is hidden, moving or out of reach.
ACTIONABILITY = (
    ("intercepts pointer events", "covered"),
    ("not visible", "not_visible"),
    ("not stable", "moving"),
    ("outside of the viewport", "outside_viewport"),
    ("not enabled", "disabled"),
    ("detached", "detached"),
)
NOT_READY = (
    "The element did not become clickable: it is hidden, still moving or out of reach. Read the "
    "page again with browser_snapshot and try again or another way."
)


def actionability(message: object) -> str:
    """Why Playwright's wait for an element ran out, as one of the code's own words."""
    text = str(message)
    return next((reason for words, reason in ACTIONABILITY if words in text), "unknown")


BOX_COVERED = (
    "Another element covers this box, such as the button showing the place the website set, a "
    "list of suggestions or a cookie banner: click that button (or the box's clear button) "
    "first to open the box, or close the banner, then type again."
)


async def not_ready(
    tab: Tab, locator: Any, exc: Exception, tool: str = "browser_click"
) -> dict[str, Any]:
    """A discovery's click or typing whose element never became ready (above): covered, or not
    ready. A text box covered says what to click first (round 3, BOX_COVERED)."""
    reason = actionability(exc)
    facts = await tab.facts(locator, point=True)
    point = facts.get("point") if isinstance(facts, dict) else None
    covered = reason == "covered" or (isinstance(point, dict) and point.get("inside") is False)
    over = (
        f"{_logged(point.get('tag'))}/{_logged(point.get('role'))}"
        if isinstance(point, dict) and point.get("inside") is False
        else "-"
    )
    log.warning(
        "lease %s: %s not ready: reason=%s covered_by=%s",
        tab.lease_tag,
        tool,
        reason,
        over,
    )
    if covered and tool == "browser_type":
        return failure("element_covered", BOX_COVERED)
    if covered:
        return failure(
            "element_covered",
            "Another element covers this one, such as a cookie banner or a transparent layer "
            "over the page: close it first, then try again.",
        )
    return failure("page_error", NOT_READY)


# A card's links, in page order (CARD_LINKS at most, one more to tell a longer list).
FOCUSED_JS = """e => {
  let a = document.activeElement;
  for (let i = 0; a && a.shadowRoot && a.shadowRoot.activeElement && i < 50; i++) {
    a = a.shadowRoot.activeElement;
  }
  return a === e;
}"""


EMPTY_ONLY_JS = """(element, text) => {
  const input = element instanceof HTMLInputElement;
  const textarea = element instanceof HTMLTextAreaElement;
  if ((!input && !textarea) || element.disabled || element.readOnly ||
      (input && !['text', 'search', 'tel', 'url', 'email', 'number'].includes(element.type)))
    return {ok: false, error: 'unsupported_empty_write'};
  if (element.value !== '') return {ok: false, error: 'not_empty'};
  const prototype = textarea ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, 'value').set.call(element, text);
  element.dispatchEvent(new Event('input', {bubbles: true}));
  element.dispatchEvent(new Event('change', {bubbles: true}));
  return {ok: true};
}"""


async def type_text(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text")
    if not isinstance(text, str) or len(text) > policy.TEXT_MAX:
        return failure(
            "bad_args",
            f"text must be a string of at most {policy.TEXT_MAX} characters.",
        )
    if CONTROL.search(text.replace("\n", "")):
        return failure(
            "bad_args",
            "text holds a control character (a tab, a return): none is typed.",
        )
    locator, gone = await tab.element(args)
    if gone:
        return gone
    if await is_code_box(tab.state, locator):
        return refused("code_box_kept")
    # The field is clicked before the keys: judged as a text entry and at its click point.
    # Round 3 (sweep of 2026-10-30, 16:08): LinkedIn's place box was covered (Playwright's
    # "intercepts pointer events") and the typing failed with a bare TimeoutError. In a signed
    # in search, a box covered by another element is focused instead of clicked, judged on its
    # own facts (no click lands anywhere), and typed in only while it holds the focus; any
    # other element not ready answers why (`not_ready`, BOX_COVERED).
    covered = False
    try:
        await tab.approach(locator)
    except Exception as exc:
        if not tab.discovery or type(exc).__name__ != "TimeoutError":
            raise
        if actionability(exc) != "covered":
            return await not_ready(tab, locator, exc, "browser_type")
        covered = True
    facts = await tab.facts(locator, point=not covered)
    no = tab.judge(facts, "type", "browser_type", args)
    if no is None and args.get("submit"):
        no = tab.judge(facts, "key", "browser_type", args)  # Enter after the text
    if no:
        return no
    if "\n" in text and not detect.multiline(facts):
        return failure(
            "bad_args",
            "A newline goes into a multi line field only, never a one line one.",
        )
    if "empty_only" in args and type(args["empty_only"]) is not bool:
        return failure("bad_args", "empty_only must be a boolean.")
    if args.get("empty_only"):
        if tab.request.purpose != "profile_edit" or args.get("submit"):
            return failure("bad_args", "An empty-only profile write cannot submit.")
        await tab.pacer.dwell()
        tab.require_input()
        # Check and setter share one synchronous browser task, with no CDP/await gap.
        result = await locator.evaluate(EMPTY_ONLY_JS, text)
        if not result.get("ok"):
            return refused(str(result.get("error") or "not_empty"))
        return await tab.settle(await _here(tab))
    tab.require_input()
    if covered:
        await locator.focus(timeout=ACTION_S * 1000)
        if await locator.evaluate(FOCUSED_JS, timeout=ACTION_S * 1000) is not True:
            log.warning("lease %s: browser_type covered: the box took no focus", tab.lease_tag)
            return failure("element_covered", BOX_COVERED)
        log.warning("lease %s: browser_type covered: typed through the focus", tab.lease_tag)
    else:
        await locator.click(timeout=ACTION_S * 1000)
    tab.require_input()
    await locator.fill("", timeout=ACTION_S * 1000)
    if covered and await locator.evaluate(FOCUSED_JS, timeout=ACTION_S * 1000) is not True:
        return failure("element_covered", BOX_COVERED)
    page = await tab.page()
    if len(text) >= pacing.PASTE_FROM:
        await tab.pacer.dwell()
        tab.require_input()
        await page.keyboard.insert_text(text)
    else:
        for char, delay in zip(text, tab.pacer.key_delays_s(len(text)), strict=True):
            tab.require_input()
            if char in ("\n", " "):
                # Inserted, no key pressed: a newline is no Enter, and a space no Space on a
                # button the page moved the focus to.
                await page.keyboard.insert_text(char)
            else:
                await page.keyboard.type(char)
            await tab.pacer.sleep(delay)
    if args.get("submit"):
        tab.require_input()
        await page.keyboard.press("Enter")
    return await tab.settle(await _here(tab))


CODE_PURPOSES = (AGENT_PURPOSE, REVIEW_PURPOSE)
MAIN_REF = re.compile(r"^e\d{1,7}$")  # a ref of the top document, never of a frame
# The calls that keep a code the person gave until `type_code`: it reads them, or reads it. Any
# other call (an act, a navigation, a tab) drops it first: the code goes in at once or never.
CODE_KEEPS = frozenset({"browser_snapshot", "browser_wait_for", "browser_type_code"})
# Refused from the first code given until the lease ends: browserd cannot know what pixels, a
# script or a search of the page's text would give of it, so it does not try; nor back and
# forward, since Chromium puts a form's values back.
CODE_HIDDEN = frozenset({"browser_take_screenshot", "browser_evaluate"})
CODE_FINDS = frozenset({"text", "textGone"})  # browser_wait_for's search of the page's text
CODE_HISTORY = frozenset({"browser_navigate_back", "browser_navigate_forward"})
CODE_ANSWER_S = 10.0  # the site's answer to a code sent: another document, or its box gone
CODE_POLL_S = 0.25
BOX_HIDDEN = "[hidden: a box the app typed the person's code into]"
VALUE_JS = "e => e.isConnected ? String(e.value || '') : null"
SAME_JS = "(e, other) => e === other"
# The box is still on its page: in its document and drawn (a transparent box over slots is).
SHOWN_JS = """e => e.isConnected && e.getClientRects().length > 0
  && getComputedStyle(e).visibility !== 'hidden'"""
ENTRY_HEAD = re.compile(r'(?P<head>\s*- \S+(?: "(?:[^"\\]|\\.)*")?(?: \[[^\]\n]*\])*)(?::.*)?')


async def type_code(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    """A25: types the code the person gave in the app (`State.code`, routes.give_code) into the
    one time code box `ref` names, once; sends it with the element `submit` names when the form
    has one (else the page sends it at its last character); and answers the site's answer only:
    `taken` (another document, or the box gone from the page) or `kept` (the box still there
    after CODE_ANSWER_S; every box its keys went into is emptied first, `_kept`). All is checked
    before the first key: the lease (an apply agent's), the page's host (the ask's), the refs
    (of the top document), the box (`detect.code_box`, its document's host, room for the code)
    and, with `submit`, that the agent's own click on it is allowed now (`Tab.judge`, the
    capability as for any click). A refusal uses the code up, but `submit_permit`, which the
    api answers with the same call and the capability. No view of the page is answered between
    the first key and the site's answer, and the end of the call is read for the code
    (`_answered`)."""
    code, host = tab.state.code, tab.state.code_host
    if tab.request.purpose not in CODE_PURPOSES:
        tab.state.drop_code()
        return refused("not_code_box", "not_code_lease")
    if code is None:
        return refused("no_code")
    try:
        box, send, no = await _code_targets(tab, args, host, len(code))
    except BaseException:
        tab.state.drop_code()
        raise
    if no is None or no.get("error") != "submit_permit":
        tab.state.drop_code()
    if no is not None:
        return no
    return await _type_and_send(tab, code, host, box, send)


async def _code_targets(
    tab: Tab, args: dict[str, Any], host: str, length: int
) -> tuple[Any, Any, dict[str, Any] | None]:
    """The box and the element that sends it, or the refusal of `type_code`'s checks."""
    ref, send_ref = policy.ref_of(args), args.get("submit")
    if not MAIN_REF.fullmatch(ref):
        return None, None, refused("not_code_box", "frame")
    if send_ref is not None and (
        not isinstance(send_ref, str) or not MAIN_REF.fullmatch(send_ref) or send_ref == ref
    ):
        message = "submit is the ref of the element that sends the code, in the top document."
        return None, None, failure("bad_args", message)
    page = await tab.page()
    if not host or host_of(page.url) != host:
        log.warning("lease %s: browser_type_code refused: other_site", tab.lease_tag)
        return None, None, refused("other_site")
    box, gone = await tab.element(args)
    if gone:
        return None, None, gone
    await tab.approach(box)
    try:
        facts = await box.evaluate(detect.CODE_BOX_JS)
    except Exception:
        facts = None
    if (no := detect.code_box(facts)) is not None:
        log.warning("lease %s: browser_type_code refused: %s", tab.lease_tag, no)
        if no == "credential":
            return None, None, failure("credential", MESSAGES["not_code_box"], "credential")
        return None, None, refused(no)
    if facts.get("host") != host:
        return None, None, refused("other_site")
    if type(facts.get("max")) is int and 1 < facts["max"] < length:
        return None, None, refused("code_too_long")
    if send_ref is None:
        return box, None, None
    send, gone = await tab.element({"ref": send_ref})
    if gone:
        return None, None, gone
    await tab.approach(send)
    before = (tab.submitted, tab.step_submit)
    no = tab.judge(await tab.facts(send, point=True), "click", "browser_type_code")
    tab.submitted, tab.step_submit = before  # the click after the keys is judged again
    return box, send, no


async def _type_and_send(tab: Tab, code: str, host: str, box: Any, send: Any) -> dict[str, Any]:
    """The keys, the click and the wait of `type_code`. Each key goes to the focused element of
    the top document: the named box for the first, then that box or one the page moved the
    focus to (a form of one character per box) while `detect.key_box` holds it on the ask's
    host. Any failure after the first key empties the boxes, and closes the lease's tools when
    browserd cannot make sure they are empty (`_kept`)."""
    page = await tab.page()
    landed: list[Any] = []
    try:
        tab.require_input()
        await box.focus(timeout=ACTION_S * 1000)
        await box.fill("", timeout=ACTION_S * 1000)
        landed.append(await box.element_handle())
        tab.state.code_boxes = landed
        delays = tab.pacer.key_delays_s(len(code))
        for i, (char, delay) in enumerate(zip(code, delays, strict=True)):
            tab.require_input()
            if not await _key_target(page, host, landed, first=i == 0):
                log.warning("lease %s: browser_type_code stopped: focus_moved", tab.lease_tag)
                return await _kept(tab, landed, "focus_moved")
            await page.keyboard.type(char)
            await tab.pacer.sleep(delay)
        whole = await _whole(landed, code)
        if whole is False:
            return await _kept(tab, landed, "code_too_long")
        if whole is True and send is not None and not await _send(tab, send):
            return await _kept(tab, landed, "code_not_sent")
        if await _site_answer(tab, landed[0]) == "kept":
            return await _kept(tab, landed, None)
    except Exception:
        if landed:
            await _kept(tab, landed, "code_not_sent")
        raise
    log.info("lease %s: browser_type_code: the site took the code", tab.lease_tag)
    return await _answered(tab, {"ok": True, "code": "taken"})


async def _key_target(page: Any, host: str, landed: list[Any], *, first: bool) -> bool:
    """The next key goes to one of the code's boxes: the named box (`landed[0]`) for the first
    key; then a box of `landed`, or one `detect.key_box` holds on the ask's host (added)."""
    try:
        focused = await page.evaluate_handle(DEEP_FOCUS_JS)  # the top document's own focus
        for seen in landed[:1] if first else landed:
            if await seen.evaluate(SAME_JS, focused) is True:
                return True
        if first:
            return False
        facts = await focused.evaluate(detect.CODE_BOX_JS)
    except Exception:
        return False
    if not detect.key_box(facts) or facts.get("host") != host:
        return False
    landed.append(focused)
    return True


async def _whole(landed: list[Any], code: str) -> bool | None:
    """The boxes' values, joined in the order the keys went in, are the code (their marks out,
    any case); None when a box left its document (the page sent it at its last character)."""
    values = []
    for seen in landed:
        try:
            value = await seen.evaluate(VALUE_JS)
        except Exception:
            return None
        if value is None:
            return None
        values.append(value)
    joined = "".join(c for c in unicodedata.normalize("NFKC", "".join(values)) if c.isalnum())
    return joined.casefold() == code.casefold()


async def _send(tab: Tab, send: Any) -> bool:
    """The click on the element that sends the code, by the agent's own click's path: the
    approach, the facts at the click point and `Tab.judge` (with the call's capability). False
    when the judge refuses it now or it is gone."""
    try:
        if await send.count() != 1:
            return False
    except Exception:
        return False
    await tab.approach(send)
    if tab.judge(await tab.facts(send, point=True), "click", "browser_type_code"):
        return False
    tab.require_input()
    await send.click(timeout=ACTION_S * 1000)
    return True


async def _site_answer(tab: Tab, box: Any) -> str:
    """`taken` when the box's document is gone or the box left the page within CODE_ANSWER_S,
    else `kept`."""
    for _ in range(int(CODE_ANSWER_S / CODE_POLL_S)):
        try:
            if await box.evaluate(SHOWN_JS) is not True:
                return "taken"
        except Exception:
            return "taken"
        await tab.pacer.sleep(CODE_POLL_S)
    return "kept"


async def _kept(tab: Tab, landed: list[Any], why: str | None) -> dict[str, Any]:
    """Empties every box the keys went into, the way the page's own script follows (Playwright's
    fill), and reads them back: a box out of its document holds nothing the page shows. When one
    cannot be emptied or read back empty, the lease's tools close. Else `kept`, or the refusal
    `why`."""
    try:
        for seen in landed:
            if await seen.evaluate(VALUE_JS) not in (None, ""):
                tab.require_input()
                await seen.fill("", timeout=ACTION_S * 1000)
        empty = all([await seen.evaluate(VALUE_JS) in (None, "") for seen in landed])
    except Exception:
        empty = False
    if not empty:
        return close_codes(tab, "browser_type_code")
    log.info("lease %s: browser_type_code: the code's boxes emptied", tab.lease_tag)
    if why is not None:
        return refused(why)
    return await _answered(tab, {"ok": True, "code": "kept"})


async def _answered(tab: Tab, outcome: dict[str, Any]) -> dict[str, Any]:
    """The outcome of `type_code` once browserd read the page it leaves (its snapshot with the
    code's boxes hidden, its address, title and the tabs' addresses and titles): the tools close
    when that reading holds a code. A reading that fails answers the outcome alone, which holds
    nothing of the page; the next answer is read as every answer is (`run`)."""
    try:
        page = await tab.page()
        with contextlib.suppress(Exception):
            await page.wait_for_load_state("domcontentloaded", timeout=ACTION_S * 1000)
        reading: list[Any] = [await TOOLS["browser_snapshot"](tab, {})]
    except Exception:
        reading = []
    with contextlib.suppress(Exception):
        reading += [(p.url, await title(p)) for p in chromium.lease_pages(await tab.home())]
    if tab.state.shown.found(reading):
        return close_codes(tab, "browser_type_code")
    return await tab.settle(outcome)


async def boxes_hidden(tab: Tab, page: Any, text: str) -> str:
    """`text` (a snapshot of `page`) with the value of every box browserd typed a code into
    hidden, whatever it holds, while that box is still on the page (by the element: its line's
    ref resolves to it); a box out of its document is forgotten."""
    boxes = [b for b in tab.state.code_boxes if await _connected(b)]
    tab.state.code_boxes = boxes
    if not boxes:
        return text
    hidden: set[str] = set()
    for ref in pages.entry_refs(text)[: pages.CREDENTIAL_REFS_MAX]:
        for box in boxes:
            try:
                same = await page.eval_on_selector(f"aria-ref={ref}", SAME_JS, box)
            except Exception:
                same = False
            if same is True:
                hidden.add(f"[ref={ref}]")
    if not hidden:
        return text
    lines = []
    for row in text.split("\n"):
        found = ENTRY_HEAD.fullmatch(row)
        hide = found and any(ref in found["head"] for ref in hidden)
        lines.append(f"{found['head']}: {BOX_HIDDEN}" if hide else row)
    return "\n".join(lines)


async def _connected(box: Any) -> bool:
    try:
        return await box.evaluate(VALUE_JS) is not None
    except Exception:
        return False


async def is_code_box(state: State, target: Any) -> bool:
    """`target` (a locator or a handle) is a box browserd typed a code into; True when that
    cannot be read while one is on the page (fail closed)."""
    if not state.code_boxes:
        return False
    for box in state.code_boxes:
        try:
            if await target.evaluate(SAME_JS, box) is True:
                return True
        except Exception:
            return await _connected(box)
    return False


async def code_focused(tab: Tab) -> bool:
    """A key would go to a box browserd typed a code into, or to a box whose value holds a code;
    True when the focus cannot be read while such a box is on the page (fail closed)."""
    try:
        focused, _ = await focus_of(await tab.page())
        value = await focused.evaluate(VALUE_JS) if focused is not None else None
    except Exception:
        focused, value = None, None
    if value is not None and tab.state.shown.found(value):
        return True
    if focused is None:
        return any([await _connected(box) for box in tab.state.code_boxes])
    return await is_code_box(tab.state, focused)


def close_codes(tab: Tab, name: str) -> dict[str, Any]:
    """An answer of the lease would hold a code the person gave, or the agent's own call holds
    one: no answer, and the lease's tools take no more calls until it ends (`code_shown`)."""
    if not tab.state.code_closed:
        log.warning("lease %s: %s: a code showed, the tools close", tab.lease_tag, name)
    tab.state.code_closed = True
    return refused("code_shown")


async def select_option(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    values = args.get("values")
    if not isinstance(values, list) or not 0 < len(values) <= 20:
        return failure("bad_args", "values must be a list of 1 to 20 option values or labels.")
    if not all(isinstance(v, str) and len(v) <= 500 for v in values):
        return failure("bad_args", "values must be strings.")
    locator, gone = await tab.element(args)
    if gone:
        return gone
    no = tab.judge(await tab.facts(locator), "check", "browser_select_option", args)
    if no:
        return no
    await tab.approach(locator)
    tab.require_input()
    chosen = await locator.select_option(values, timeout=ACTION_S * 1000)
    return await tab.settle({**await _here(tab), "selected": chosen})


async def check(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    checked = args.get("checked", True)
    if not isinstance(checked, bool):
        return failure("bad_args", "checked must be true or false.")
    locator, gone = await tab.element(args)
    if gone:
        return gone
    await tab.approach(locator)
    no = tab.judge(await tab.facts(locator, point=True), "check", "browser_check")
    if no:
        return no
    tab.require_input()
    await locator.set_checked(checked, timeout=ACTION_S * 1000)
    return await tab.settle(await _here(tab))


async def file_upload(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    names = args.get("paths")
    if not isinstance(names, list) or not 0 < len(names) <= policy.FILES_MAX:
        return failure("bad_args", "paths must list the names of documents given to this lease.")
    missing = [n for n in names if not isinstance(n, str) or n not in tab.state.files]
    if missing:
        log.warning("lease %s: browser_file_upload refused: file_not_given", tab.lease_tag)
        return failure("file_not_given", "Refused: only documents given to this lease upload.")
    payloads = [
        {"name": n, "mimeType": "application/pdf", "buffer": tab.state.files[n]} for n in names
    ]
    if not args.get("ref") and tab.request.purpose == "apply_manual":
        # A9: no element names the answer to the file chooser the person opened.
        chooser = tab.state.chooser
        if chooser is None:
            return failure("no_chooser", "No file chooser is open.")
        if type(args.get("chooser_id")) is not int or args["chooser_id"] != tab.state.chooser_id:
            return failure(
                "chooser_changed", "The file chooser changed. Choose the document again."
            )
        await tab.pacer.dwell()
        tab.require_input()
        if tab.state.chooser is not chooser:
            return failure(
                "chooser_changed", "The file chooser changed. Choose the document again."
            )
        await chooser.set_files(payloads, timeout=ACTION_S * 1000)
        if tab.state.chooser is chooser:
            tab.state.chooser = None
        return await tab.settle({**await _here(tab), "uploaded": names})
    locator, gone = await tab.element(args)
    if gone:
        return gone
    facts = await tab.facts(locator)
    if isinstance(facts, dict) and facts.get("tag") == "input" and facts.get("type") == "file":
        await tab.pacer.dwell()
        tab.require_input()
        await locator.set_input_files(payloads, timeout=ACTION_S * 1000)
        return await tab.settle({**await _here(tab), "uploaded": names})
    # A button that opens the file chooser (an Attach button): clicked as any click is.
    await tab.approach(locator)
    no = tab.judge(await tab.facts(locator, point=True), "click", "browser_file_upload")
    if no:
        return no
    page = await tab.page()
    tab.require_input()
    if tab.state.chooser is not None:
        return failure(
            "chooser_changed", "A file chooser is already open. Choose its document first."
        )
    async with page.expect_file_chooser(timeout=ACTION_S * 1000) as chooser:
        tab.require_input()
        await locator.click(timeout=ACTION_S * 1000)
    opened = await chooser.value
    tab.require_input()
    if tab.request.purpose == "apply_manual" and tab.state.chooser is not opened:
        return failure("chooser_changed", "The file chooser changed. Choose the document again.")
    await opened.set_files(payloads, timeout=ACTION_S * 1000)
    if tab.state.chooser is opened:
        tab.state.chooser = None
    return await tab.settle({**await _here(tab), "uploaded": names})


async def press_key(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    key = args.get("key")
    if key not in policy.KEYS:
        return failure("bad_args", f"key must be one of {', '.join(sorted(policy.KEYS))}.")
    page = await tab.page()
    if key in ("Enter", "Space"):
        focused, tag = await focus_of(page)
        if focused is None:
            log.warning("lease %s: browser_press_key refused: unreadable", tab.lease_tag)
            return refused("unreadable")
        if tag != "BODY":
            # Enter in a field of a form submits it; Enter or Space on a button presses it.
            action = "key" if key == "Enter" else "click"
            no = tab.judge(await tab.facts(focused), action, "browser_press_key")
            if no:
                return no
    await tab.pacer.dwell()
    tab.require_input()
    await page.keyboard.press(" " if key == "Space" else key)
    return await tab.settle(await _here(tab))


async def focus_of(page: Any) -> tuple[Any, str]:
    """The element a key goes to and its tag: the active element, followed through open shadow
    roots and into frames (a Greenhouse form framed by a company site). An iframe, a frame, an
    object or an embed whose content frame is out of reach is unresolved: (None, "") when the
    chain cannot be followed, so Enter and Space are refused (fail closed)."""
    frame: Any = page
    try:
        for _ in range(FRAME_DEPTH):
            handle = await frame.evaluate_handle(DEEP_FOCUS_JS)
            tag = await handle.evaluate(FOCUS_TAG_JS)
            if tag not in ("IFRAME", "FRAME", "OBJECT", "EMBED"):
                return handle, str(tag)
            frame = await handle.content_frame()
            if frame is None:
                return None, ""
    except Exception:
        return None, ""
    return None, ""


async def wait_for(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    page = await tab.page()
    seconds, text, gone = args.get("time"), args.get("text"), args.get("textGone")
    if seconds is not None:
        if not isinstance(seconds, int | float) or not 0 <= seconds <= policy.WAIT_MAX_S:
            return failure("bad_args", f"time is at most {policy.WAIT_MAX_S:g} seconds.")
        await tab.pacer.sleep(float(seconds))
    for wanted, state in ((text, "visible"), (gone, "hidden")):
        if wanted is None:
            continue
        if not isinstance(wanted, str) or not 0 < len(wanted) <= 500:
            return failure("bad_args", "text and textGone are strings of at most 500 characters.")
        try:
            await page.get_by_text(wanted).first.wait_for(
                state=state, timeout=policy.WAIT_MAX_S * 1000
            )
        except Exception:
            return failure("timeout", "The text did not appear or go within the wait.")
    return await tab.settle(await _here(tab))


async def take_screenshot(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    kind = args.get("type", "png")
    if kind not in ("png", "jpeg"):
        return failure("bad_args", "type is png or jpeg.")
    page = await tab.page()
    options: dict[str, Any] = {"type": kind, "timeout": 15_000}
    if kind == "jpeg":
        options["quality"] = 80
    if args.get("ref"):
        locator, gone = await tab.element(args)
        if gone:
            return gone
        data = await locator.screenshot(**options)
    else:
        data = await page.screenshot(full_page=bool(args.get("fullPage")), **options)
    if len(data) > SHOT_MAX:
        return failure("too_large", "The screenshot is too large: take the visible part only.")
    return {
        "ok": True,
        "type": kind,
        "url": page.url,
        "data": base64.b64encode(data).decode(),
    }


async def box(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    """The element's box in CSS pixels of the full page screenshot, and the device scale: for the
    app to outline a designated submit on its "before" screenshot (apply A8). Reads only."""
    locator, gone = await tab.element(args)
    if gone:
        return gone
    found = await locator.bounding_box(timeout=ACTION_S * 1000)
    if found is None:
        return refused("not_visible")
    page = await tab.page()
    x, y, scale = await page.evaluate("() => [window.scrollX, window.scrollY, devicePixelRatio]")
    return {
        "ok": True,
        "x": found["x"] + x,
        "y": found["y"] + y,
        "width": found["width"],
        "height": found["height"],
        "scale": scale,
    }


async def tabs(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    action = args.get("action", "list")
    await tab.page(tabs=True)
    settled = await tab.settle({"ok": True})  # tabs off the list are closed before any is listed
    if not settled.get("ok"):
        return settled
    context = tab.state.native_context if tab.discovery else await tab.home()
    found = chromium.lease_pages(context)
    if action in ("select", "close"):
        index = args.get("index")
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(found):
            return failure("bad_args", "index must be the index of an open tab.")
        tab.require_input()
        if action == "select":
            selected = await pages.front(found[index])
            tab.require_input()
            tab.state.page = selected
        elif len(found) > 1:
            closing = found[index]
            await closing.close()
            if closing is tab.state.page:  # the tab acted on is gone: the first one then
                tab.state.page = next(p for p in chromium.lease_pages(context))
        found = chromium.lease_pages(context)
    elif action == "new" and (tab.discovery or tab.agent):
        # B20: a discovery opens a tab of its own, at most TABS_MAX, blank until it navigates.
        if len(found) >= discovery.TABS_MAX:
            return failure("too_many_tabs", f"At most {discovery.TABS_MAX} tabs are open.")
        tab.require_input()
        tab.state.page = await context.new_page()
        found = chromium.lease_pages(context)
    elif action != "list":
        return failure("bad_args", "action is list, new, select or close.")
    listed = [
        {
            "index": i,
            "url": p.url,
            "title": await p.title(),
            "current": p is tab.state.page,
        }
        for i, p in enumerate(found)
        if tab.on_list(p)
    ]
    return {"ok": True, "tabs": listed}


async def navigate_history(tab: Tab, args: dict[str, Any], back: bool) -> dict[str, Any]:
    """browser_navigate_back and browser_navigate_forward (B20): the tab's history, paced as a
    navigation; the page it lands on meets the route of the line as any load. Waited until the
    entry commits: a page Chromium restores from its back and forward cache fires no
    DOMContentLoaded, so Playwright's "domcontentloaded" timed out on every such Back (part B of
    B20, measured on real Chromium, test_b20_native)."""
    page = await tab.page()
    place = await history_of(page)
    if place is not None:
        target = place[0] - 1 if back else place[0] + 1
        if not 0 <= target < len(place[1]):
            return failure("no_history", "There is no page to go to in this tab's history.")
        if tab.discovery and line.signs_out(place[1][target]):
            # The entry it would load is a sign out address (a page that changed its own
            # address): refused before the move, as browser_navigate refuses it.
            log.warning(
                "lease %s: %s refused by the line: sign_out",
                tab.lease_tag,
                "browser_navigate_back" if back else "browser_navigate_forward",
            )
            return refused("line")
    await tab.pacer.dwell()
    tab.require_input()
    try:
        moved = await (page.go_back if back else page.go_forward)(
            timeout=NAVIGATION_S * 1000, wait_until="commit"
        )
    except Exception as exc:
        # Why, as navigate logs it: the error's type and Chromium's net error, never the address.
        found = NET_ERROR.search(str(exc))
        log.warning(
            "lease %s: %s failed: %s net=%s",
            tab.lease_tag,
            "browser_navigate_back" if back else "browser_navigate_forward",
            type(exc).__name__,
            found.group(0) if found else "-",
        )
        return failure("navigation_failed", "The page did not let this navigation finish.")
    if moved is None and place is None:  # a restore from the cache answers None as well
        return failure("no_history", "There is no page to go to in this tab's history.")
    await tab.pacer.read()
    return await tab.settle(await _here(tab))


async def history_of(page: Any) -> tuple[int, list[str]] | None:
    """The tab's place in its history and the address of each entry (CDP), None when unread:
    Playwright's go_back answers None both with no entry and for a page restored from the back
    and forward cache, so it cannot tell them apart."""
    try:
        client = await page.context.new_cdp_session(page)
        try:
            found = await asyncio.wait_for(client.send("Page.getNavigationHistory"), ACTION_S)
        finally:
            with contextlib.suppress(Exception):
                await client.detach()
        return int(found["currentIndex"]), [str(e.get("url") or "") for e in found["entries"]]
    except Exception:
        return None


async def navigate_back(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    return await navigate_history(tab, args, back=True)


async def navigate_forward(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    return await navigate_history(tab, args, back=False)


async def hover(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    """browser_hover (B20): the pointer over an element, the way a hand gets there."""
    locator, gone = await tab.element(args)
    if gone:
        return gone
    await tab.approach(locator)
    return await tab.settle(await _here(tab))


SCROLL_MAX = 20_000  # pixels one scroll moves at most, either way


async def scroll(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    """browser_scroll (B20): the page, or the element `ref` names, by `dy` (down when positive)
    and `dx` pixels; a wheel over the element, so a list that loads more on scroll does."""
    dx, dy = args.get("dx", 0), args.get("dy", 600)
    if not all(
        isinstance(v, int) and not isinstance(v, bool) and abs(v) <= SCROLL_MAX for v in (dx, dy)
    ):
        return failure("bad_args", f"dx and dy are whole pixels, at most {SCROLL_MAX} either way.")
    page = await tab.page()
    await tab.pacer.dwell()
    if args.get("ref"):
        locator, gone = await tab.element(args)
        if gone:
            return gone
        await tab.approach(locator)
    tab.require_input()
    await page.mouse.wheel(dx, dy)
    await tab.pacer.hover()
    return await tab.settle(await _here(tab))


SCRIPT_MAX = 10_000  # characters of the agent's script
# A19: the apply agent's script, `() => ...` as text, run as the page's own and its result as
# JSON text (a value JSON cannot hold answers its String form).
AGENT_SCRIPT_JS = """async (source) => {
  const value = await (0, eval)("(" + source + ")")();
  try { return JSON.stringify(value === undefined ? null : value); }
  catch (e) { return String(value); }
}"""
RESULT_MAX = 20_000  # characters of its result returned
# B27 (owner 2026-11-17: "let the agent write code in a sandbox or whatever"): a discovery's
# script, the website search's, may read every result card and fetch the next pages from the
# page's own origin in one run: DISCOVERY_SCRIPT_MAX characters, DISCOVERY_SCRIPT_S seconds,
# its result DISCOVERY_RESULT_MAX characters (the api keeps it, finder.SCRIPT_RESULT_MAX). Every
# other lease keeps SCRIPT_MAX, policy.WAIT_MAX_S and RESULT_MAX; the line is the same for both.
DISCOVERY_SCRIPT_MAX = 40_000
DISCOVERY_SCRIPT_S = 120.0
DISCOVERY_RESULT_MAX = 500_000


async def evaluate(tab: Tab, args: dict[str, Any]) -> dict[str, Any]:
    """browser_evaluate (B20): the agent's own script on the page, `() => ...`, its result as
    JSON text (RESULT_MAX). It runs inside
    line.SCRIPT_GUARD_JS, which refuses `element.click()`, `form.submit()` and
    `form.requestSubmit()` on what the line refuses; whatever it sends otherwise meets the route
    of the line (a document POST that is no search, a POST to an apply, message or account
    address are refused). What browserd cannot see in a script: an event it builds and
    dispatches itself, a WebSocket, a worker it starts; the request floor holds what leaves."""
    agent = tab.agent and not tab.discovery
    if not tab.discovery and not agent:
        return failure("bad_args", "browser_evaluate runs in a website search only.")
    source = args.get("function")
    most = SCRIPT_MAX if agent else DISCOVERY_SCRIPT_MAX
    if not isinstance(source, str) or not 0 < len(source) <= most:
        return failure("bad_args", f"function is a script of at most {most} characters.")
    if agent:
        # A19: a script may submit the form, so it runs only with the capability (the
        # emergency stop off), with no guard of the line; its result as JSON text.
        if not tab.gate:
            log.info("lease %s: browser_evaluate refused: submit_permit", tab.lease_tag)  # as judge
            return refused("submit_permit")
        # A35: browserd cannot see what a script sends, so a script with the capability is one.
        tab.form_sent = True
        page = await tab.page()
        await tab.pacer.dwell()
        tab.require_input()
        try:
            async with asyncio.timeout(policy.WAIT_MAX_S):
                value = await page.evaluate(AGENT_SCRIPT_JS, source)
        except TimeoutError:
            return failure("timeout", f"The script ran past {policy.WAIT_MAX_S:g} seconds.")
        except Exception as exc:
            message = str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__
            return failure("script_error", f"The script failed: {message}")
        text = value if isinstance(value, str) else "null"
        result = {"ok": True, "result": text[:RESULT_MAX], "cut": len(text) > RESULT_MAX}
        settled = await tab.settle(await _here(tab))
        return {**settled, **result} if settled.get("ok") else settled
    page = await tab.page()
    await tab.pacer.dwell()
    tab.require_input()
    try:
        async with asyncio.timeout(DISCOVERY_SCRIPT_S):
            text = await page.evaluate(line.SCRIPT_GUARD_JS, [source, line.SCRIPT_RULES])
    except TimeoutError:
        return failure("timeout", f"The script ran past {DISCOVERY_SCRIPT_S:g} seconds.")
    except Exception as exc:
        message = str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__
        refused_line = "browserd: refused by the line" in message
        return failure(
            "line" if refused_line else "script_error",
            MESSAGES["line"] if refused_line else f"The script failed: {message}",
        )
    text = text if isinstance(text, str) else "null"
    result = {
        "ok": True,
        "result": text[:DISCOVERY_RESULT_MAX],
        "cut": len(text) > DISCOVERY_RESULT_MAX,
    }
    settled = await tab.settle(await _here(tab))
    return {**settled, **result} if settled.get("ok") else settled


Tool = Callable[[Tab, dict[str, Any]], Awaitable[dict[str, Any]]]
TOOLS: dict[str, Tool] = {
    "browser_snapshot": snapshot,
    "browser_navigate": navigate,
    "browser_click": click,
    "browser_type": type_text,
    "browser_select_option": select_option,
    "browser_check": check,
    "browser_file_upload": file_upload,
    "browser_press_key": press_key,
    "browser_box": box,
    "browser_wait_for": wait_for,
    "browser_take_screenshot": take_screenshot,
    "browser_tabs": tabs,
    "browser_request_signin": request_signin.run,  # B12: browserd/tools/request_signin.py
    # B20: the rest of the Playwright CLI set, for a website search.
    "browser_navigate_back": navigate_back,
    "browser_navigate_forward": navigate_forward,
    "browser_hover": hover,
    "browser_scroll": scroll,
    "browser_evaluate": evaluate,
    "browser_ask_person": ask_person.run,  # browserd/tools/ask_person.py
    "browser_type_code": type_code,  # A25: the code the person gave in the app
    "web_fetch": fetch.run,  # B28: a discovery's GET of a public page
}
