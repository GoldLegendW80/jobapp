"""The browser's tools for the code of the api and the worker (browser B5): what the apply
adapters (apply A4), the apply run (A5) and the gate (A6) call to drive the lease they hold.

`LeaseTools` is bound to one person and one lease: it is made from what `Leases.acquire` gave
the caller that started the lease (its id and token), and before every call it asks the store
whether that person still holds that lease (`Leases.holds`, one Redis read): a lease of another
person, an ended one or a made up id is refused here (`BrowserError("ended")`) before anything
reaches browserd, which then checks the token itself. Each method is one tool of browserd's
tool layer (browser/browserd/tools/actions.py) with Playwright MCP's argument names, and answers
its result: `ok` true, or false with the refusal's code (`submit`, `danger`, `host_not_allowed`,
`stale_ref`, ...). A refusal is a result, not an error.

`call` refuses browserd's sign in tool (`bad_tool`): only app.browser.handoff.request_signin
asks it, through `ask_signin`, so the api's copy of the lease waits with browserd's.

`gate_click` is the one call that may click a submit element: it needs the gate's capability,
which `Leases.acquire` returns on the starting call of an `apply_submit` or `profile_edit` lease
only (`Acquired.capability`). It is a function of its own and not a method of `LeaseTools`, so a
binding of these tools for an agent never carries it. `agent_act` (apply A19) is the same for
One click Apply's agent lease: the apply session's code sends the capability with an acting
call once it read the emergency stop off, and the model never holds it.
"""

import contextlib
from typing import Any

from app.browser.client import BrowserdClient, BrowserError, held_in
from app.browser.leases import Leases, StoreUnavailableError

SIGNIN_TOOL = "browser_request_signin"
SIGNIN_REFUSED = "Ask for a sign in through request_signin (app.browser.handoff), not as a tool."


class LeaseTools:
    def __init__(
        self, leases: Leases, client: BrowserdClient, user_id: str, lease_id: str, token: str
    ) -> None:
        self.leases, self.client = leases, client
        self.user_id, self.lease_id, self._token = user_id, lease_id, token

    def __repr__(self) -> str:  # never the token
        return f"LeaseTools(lease_id={self.lease_id!r})"

    async def _held(self) -> None:
        if not await self.leases.holds(self.user_id, self.lease_id):
            raise BrowserError("ended")

    async def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        if name == SIGNIN_TOOL:
            return {"ok": False, "error": "bad_tool", "message": SIGNIN_REFUSED}
        return await self._call(name, args or {})

    async def ask_signin(self, site: str, reason: str) -> dict[str, Any]:
        """browserd's sign in tool, for app.browser.handoff.request_signin only: it sets the
        api's copy of the lease waiting and polls, which a bare tool call would not."""
        return await self._call(SIGNIN_TOOL, {"site": site, "reason": reason})

    async def linkedin_open(self, job_id: str) -> dict[str, Any]:
        """The LinkedIn adapter's private opener, absent from `call` and the model tools."""
        await self._held()
        return await self.client.linkedin_open(self.lease_id, self._token, job_id)

    async def _apply_wait(self, action: str, reason: str | None = None) -> dict[str, Any]:
        await self._owned_apply()
        answer = await self.client.apply_wait(self.lease_id, self._token, action, reason)
        lease = answer.get("lease")
        if not isinstance(lease, dict):
            raise BrowserError("unavailable")
        if await self.leases.apply_wait(self.user_id, self.lease_id, lease) is None:
            raise BrowserError("ended")
        return lease

    async def ask_begin(
        self, left_s: int, ask: str = "", code: bool = False
    ) -> tuple[str, bool | None]:
        """A25: the apply agent's wait for the person (browserd's `agent_ask`), the api's copy of
        the lease waiting with it; `code`: the ask takes a code the person gives in the app.
        Answers the tab's host browserd noted, and whether the person took the lease over since
        the agent's last tool call (browserd's `person_used`, told once: here or to the next
        tool call; None when its answer does not say, an older browserd)."""
        await self._held()
        answer = await self.client.agent_ask(
            self.lease_id, self._token, "begin", left_s, ask=ask, code=code
        )
        lease = answer.get("lease")
        if not isinstance(lease, dict):
            raise BrowserError("unavailable")
        host = str(lease.get("wait_host") or "")[:253]
        if lease.get("state") == "waiting_person":
            reason = "takeover" if lease.get("wait_reason") == "takeover" else "ask_person"
            with contextlib.suppress(StoreUnavailableError):
                await self.leases.wait_person(self.user_id, self.lease_id, reason, host, left_s)
        used = answer.get("person_used")
        return host, used if isinstance(used, bool) else None

    async def ask_state(self) -> str:
        """`waiting`, `held` (the person holds the input), `back` (active again: their Give
        back, a take over's end) or `ended`. The api's copy is settled first, so it mirrors a
        take over and never ends the lease at the ask's deadline under the person."""
        await self._held()
        with contextlib.suppress(StoreUnavailableError):
            await self.leases.current(self.user_id)
        lease = held_in(await self.client.current(), self.lease_id)
        if lease is None:
            return "ended"
        if lease.get("state") == "active":
            with contextlib.suppress(StoreUnavailableError):
                await self.leases.resume(self.user_id, self.lease_id)
            return "back"
        return "held" if lease.get("wait_reason") == "takeover" else "waiting"

    async def ask_resume(self) -> None:
        """The person answered in the app: the lease is active again (a take over aside)."""
        await self._held()
        await self.client.agent_ask(self.lease_id, self._token, "resume")
        with contextlib.suppress(StoreUnavailableError):
            await self.leases.resume(self.user_id, self.lease_id)

    async def erase_code(self) -> None:
        """A25: the run ends: a code the person gave and the agent did not type is dropped."""
        await self._held()
        await self.client.erase_code(self.lease_id, self.user_id)

    async def _person_snapshot(self) -> dict[str, Any]:
        await self._owned_apply()
        return await self.client.tool(
            self.lease_id, self._token, "browser_snapshot", {"passive": True}
        )

    async def _owned_apply(self) -> None:
        # current() restores a lost Redis mirror from browserd before checking ownership.
        lease = (await self.leases.current(self.user_id)).find(self.lease_id)
        if lease is None:
            raise BrowserError("ended")
        if lease.purpose != "apply_fill":
            raise BrowserError("refused")

    async def _call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        await self._held()
        return await self.client.tool(self.lease_id, self._token, name, args)

    async def put_file(self, name: str, data: bytes) -> dict[str, Any]:
        """Places a PDF on the lease under `name`, for `upload`."""
        await self._held()
        return await self.client.put_file(self.lease_id, self._token, name, data)

    async def snapshot(self) -> dict[str, Any]:
        return await self.call("browser_snapshot")

    async def navigate(self, url: str) -> dict[str, Any]:
        return await self.call("browser_navigate", {"url": url})

    async def click(self, ref: str, element: str = "") -> dict[str, Any]:
        return await self.call("browser_click", {"ref": ref, "element": element})

    async def type(
        self, ref: str, text: str, element: str = "", submit: bool = False
    ) -> dict[str, Any]:
        args = {"ref": ref, "element": element, "text": text, "submit": submit}
        return await self.call("browser_type", args)

    async def type_empty(self, ref: str, text: str, element: str = "") -> dict[str, Any]:
        """A paced native text write whose empty check and mutation are atomic in browserd."""
        return await self.call(
            "browser_type", {"ref": ref, "element": element, "text": text, "empty_only": True}
        )

    async def select_option(self, ref: str, values: list[str], element: str = "") -> dict[str, Any]:
        return await self.call(
            "browser_select_option", {"ref": ref, "element": element, "values": values}
        )

    async def check(self, ref: str, checked: bool = True, element: str = "") -> dict[str, Any]:
        args = {"ref": ref, "element": element, "checked": checked}
        return await self.call("browser_check", args)

    async def upload(self, ref: str, names: list[str], element: str = "") -> dict[str, Any]:
        return await self.call(
            "browser_file_upload", {"ref": ref, "element": element, "paths": names}
        )

    async def press_key(self, key: str) -> dict[str, Any]:
        return await self.call("browser_press_key", {"key": key})

    async def wait_for(
        self, *, time: float | None = None, text: str | None = None, text_gone: str | None = None
    ) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if time is not None:
            args["time"] = time
        if text is not None:
            args["text"] = text
        if text_gone is not None:
            args["textGone"] = text_gone
        return await self.call("browser_wait_for", args)

    async def screenshot(self, *, full_page: bool = False, kind: str = "png") -> dict[str, Any]:
        return await self.call("browser_take_screenshot", {"fullPage": full_page, "type": kind})

    async def box(self, ref: str, element: str = "") -> dict[str, Any]:
        """The element's box in the full page screenshot (apply A8's highlight); reads only."""
        return await self.call("browser_box", {"ref": ref, "element": element})

    async def tabs(self, action: str = "list", index: int | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {"action": action}
        if index is not None:
            args["index"] = index
        return await self.call("browser_tabs", args)


async def gate_click(
    tools: LeaseTools, ref: str, capability: str, element: str = ""
) -> dict[str, Any]:
    """The apply gate's click on the submit element (apply A6's submit.py, nothing else)."""
    await tools._held()
    return await tools.client.gate_click(tools.lease_id, tools._token, ref, capability, element)


async def agent_act(
    tools: LeaseTools, name: str, args: dict[str, Any], capability: str
) -> dict[str, Any]:
    """An acting tool on an `apply_agent` lease with its capability (A19): browserd lets it act
    on a submit element. Only `app.apply.applier` calls it, after reading the emergency stop."""
    if not capability or name == SIGNIN_TOOL:
        raise BrowserError("refused")
    await tools._held()
    return await tools.client._tool(tools.lease_id, tools._token, name, args, capability)
