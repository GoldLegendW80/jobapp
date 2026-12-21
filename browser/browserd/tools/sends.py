"""A35: whether the apply agent's lease sent anything since its first act with the capability.

One click Apply's agent arms the send (`applier.arm`) before its first act on an element browserd
marks as a submit, and a posting's Apply `<button>` is one, though it often only opens the
employer's page. From that act on, `Watch` reads every request of the lease's context, every tab
of it (the tab acted on, one it opened, any other), and every navigation Chromium says a form
asked for: the lease has sent something (`sent`) once a request with another method than GET,
HEAD or OPTIONS left (a form's POST, a script's POST, PUT, PATCH or DELETE, a beacon, a link's
ping), a form was submitted whatever its method (CDP `Page.frameRequestedNavigation`, reason
`formSubmissionGet` or `formSubmissionPost`, `form.submit()` from a script included), or a
request or a navigation could not be read, or the act itself submitted a form (a form's submit
control, Enter in a form's field, a submit browserd knows by its structure: `detect.submits_a_form`,
for a form whose target is a new tab, which Chromium reports as no form navigation), or the act was
a script run with the capability (`browser_evaluate`: browserd cannot see what a script sends). A
tab browserd could not watch counts as a send, and
so does a context that is not the one watched (a Chromium started again). Opening a tab and
loading pages with GET send nothing. Every answer of the lease from then on says so (`sent`,
actions.run): never reset, so the api reads at the run's end whatever came after the act.

A50: on Review first's lease, the click of an apply button that opens a form
(`actions.Tab.opening_click`) is watched alone, for a request to the page's own site (`site_of`)
that carries a form or JSON (`carries_form`), or a form: a landing page's analytics to another
site, a beacon or a ping, and a request of no such body send nothing of the person's; a send to
another site than the page's, or in a body of another type, is not seen there.

Declared open points: a WebSocket's or a WebRTC channel's messages are not read; a form
submitted with GET by a script into a new tab, or inside a cross site frame that was not one when
the watch began, is not seen (its POST is); a request a page makes after the api's last read of
the run is not seen.
"""

import asyncio
import contextlib
import logging
from typing import Any
from urllib.parse import urlsplit

from browserd import chromium

log = logging.getLogger("browserd")

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
FORM_REASONS = frozenset({"formSubmissionGet", "formSubmissionPost"})
FORM_BODIES = frozenset(
    {"application/x-www-form-urlencoded", "multipart/form-data", "application/json", "text/plain"}
)
ATTACH_S = 5.0


def sends(request: Any) -> bool:
    """The request may carry something to the site: any method but GET, HEAD or OPTIONS, or one
    that cannot be read."""
    try:
        method = request.method
    except Exception:
        return True
    return not isinstance(method, str) or method.upper() not in SAFE_METHODS


def form_asked(params: Any) -> bool:
    """A navigation Chromium says a form asked for, or one whose reason cannot be read."""
    reason = params.get("reason") if isinstance(params, dict) else None
    return not isinstance(reason, str) or reason in FORM_REASONS


def carries_form(request: Any) -> bool:
    """A50: the request's body is a form's, JSON, plain text or of no type (its content type),
    and it is no beacon nor a link's ping (resource type `ping`); one whose type or headers
    cannot be read counts."""
    try:
        kind = request.resource_type
        headers = request.headers
    except Exception:
        return True
    if not isinstance(kind, str) or not isinstance(headers, dict):
        return True
    if kind.lower() == "ping":
        return False
    media = next(
        (value for name, value in headers.items() if str(name).lower() == "content-type"), None
    )
    if not isinstance(media, str):
        return True
    media = media.split(";", 1)[0].strip().lower()
    return not media or media in FORM_BODIES or media.endswith("+json")


def site_of(url: Any) -> str | None:
    """A50: the last two labels of an address's host ("example.org" for "api.example.org"), a
    site as near as browserd reads one without the public suffix list; None when unread."""
    try:
        host = urlsplit(url).hostname if isinstance(url, str) else None
    except ValueError:
        host = None
    return ".".join(host.rstrip(".").split(".")[-2:]) if host else None


class Watch:
    """The sends of one lease's context, from `start` until `close`; with `site` (A50), the
    requests to that address's site only (`site_of`, one unread counts), forms anywhere."""

    def __init__(self, context: Any, lease_tag: str = "", site: str | None = None) -> None:
        self.context = context
        self.lease_tag = lease_tag
        self.site = None if site is None else site_of(site) or ""
        self.sent = False
        self.sessions: list[Any] = []
        self.closed = False
        # A new tab's attach, held until done: a task with no reference can be collected unrun.
        self.attaching: set[asyncio.Task[None]] = set()

    def saw(self, what: str) -> None:
        if not self.sent:
            log.info("lease %s: the lease sent something: %s", self.lease_tag, what)
        self.sent = True

    async def start(self) -> None:
        """Listens to the context's requests and new tabs, then watches each open tab; a step
        that fails counts as a send."""
        try:
            self.context.on("request", self._request)
            self.context.on("page", self._page)
            pages = chromium.lease_pages(self.context)
        except Exception:
            self.saw("unwatched")
            return
        for page in pages:
            await self._attach(page)

    def _request(self, request: Any) -> None:
        if sends(request) and self._own(request) and (self.site is None or carries_form(request)):
            self.saw("request")

    def _own(self, request: Any) -> bool:
        if self.site is None:
            return True
        try:
            site = site_of(request.url)
        except Exception:
            return True
        return not self.site or site is None or site == self.site

    def _page(self, page: Any) -> None:
        if chromium.own_tab(page):
            return
        task = asyncio.ensure_future(self._attach(page))
        self.attaching.add(task)
        task.add_done_callback(self.attaching.discard)

    async def _attach(self, page: Any) -> None:
        """The form navigations of the tab and of each cross site frame it holds now."""
        try:
            session = await asyncio.wait_for(self.context.new_cdp_session(page), ATTACH_S)
            await self._listen(session)
        except Exception:
            if not _closed(page):
                self.saw("unwatched")
            return
        for frame in _frames(page):
            # A frame of the tab's own process is the tab's session's; Playwright refuses a
            # session for it, and makes one for a cross site frame only.
            with contextlib.suppress(Exception):
                await self._listen(
                    await asyncio.wait_for(self.context.new_cdp_session(frame), ATTACH_S)
                )

    async def _listen(self, session: Any) -> None:
        if self.closed:
            with contextlib.suppress(Exception):
                await session.detach()
            return
        session.on("Page.frameRequestedNavigation", self._navigation)
        await asyncio.wait_for(session.send("Page.enable"), ATTACH_S)
        self.sessions.append(session)

    def _navigation(self, params: Any) -> None:
        if form_asked(params):
            self.saw("form")

    def close(self) -> None:
        """The lease ended: the listeners go, and the sessions are detached in the background."""
        self.closed = True
        with contextlib.suppress(Exception):
            self.context.remove_listener("request", self._request)
            self.context.remove_listener("page", self._page)
        sessions, self.sessions = self.sessions, []
        for session in sessions:
            with contextlib.suppress(Exception):
                detached = asyncio.ensure_future(session.detach())
                # A tab that navigated away took its session: its detach fails, unlogged.
                detached.add_done_callback(_retrieved)


def _retrieved(task: "asyncio.Future[Any]") -> None:
    if not task.cancelled():
        task.exception()


def _closed(page: Any) -> bool:
    try:
        return page.is_closed() is True
    except Exception:
        return False


def _frames(page: Any) -> list[Any]:
    """The tab's frames but its main frame."""
    try:
        return [frame for frame in page.frames if frame is not page.main_frame]
    except Exception:
        return []
