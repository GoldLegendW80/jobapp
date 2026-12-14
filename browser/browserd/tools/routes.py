"""The tool API of the current lease (browser B5), added to browserd/app.py's router list:

  POST /leases/{id}/tools/{name}   args as JSON; `X-Lease-Token` required. 200 with the tool's
                                   result (`ok` true, or false with the refusal's code); 404
                                   unknown tool or not the current lease, 403 a wrong token or
                                   capability, 409 the lease waits for the person or is a
                                   person's own session (`person_session`, B7), 410 the lease
                                   ended during the call
  PUT  /leases/{id}/files/{name}   a document for browser_file_upload: a PDF by its magic bytes,
                                   at most 20 MB (413 past it, before a byte is read), at most
                                   FILES_MAX per lease, held in memory with the lease and gone
                                   with it (never on a disk, never readable by Chromium's uid;
                                   State.end drops them when the lease ends)

The gate's capability: a random value made for a lease of a purpose in GATE_PURPOSES when it is
created, answered once to the api in POST /leases (`gate_capability`), kept here as its hash
only. A `browser_click` that carries it in `X-Gate-Capability` may click an element the submit
detector marks; nothing else may, and a wrong value is refused before the page is touched. The
api's `client.gate_click` is its only sender (api/app/browser/client.py).

Apply myself (A9): `browser_snapshot` with `{"passive": true}` on an `apply_manual` lease is the
app's watch of the page the person fills; it does not count as activity (Manager.call). Outside
the app's turn (`app_turn`, filling details or attaching a document) only PERSON_TIME's tools
run there. Input ownership is checked again after pacing, so Take over stops an action already
waiting to click or type. A chooser upload names the boundary returned by the passive watch.

Ordinary live Take over pauses tool calls until Give back or expiry. The first call then
returns person_used with the new page rather than executing its old action. Every paced input,
including a gate click or private opener, also checks the live owner and takeover generation.

Calls on one lease run one at a time, through `Manager.call` (the lease's idle timer and its end
cancel them).
"""

import asyncio
import contextlib
import hashlib
import hmac
import logging
import re
import secrets
from typing import Any
from urllib.parse import urlsplit

from browserd.leases import (
    APPLY_WAIT_S,
    APPLY_WAITS,
    ASK_MAX_S,
    ASK_PURPOSES,
    MANUAL_PURPOSE,
    Lease,
    LeaseEnded,
    LeaseError,
)
from browserd.tools import actions, linkedin, pacing, policy

log = logging.getLogger("browserd")
# A19: One click Apply's agent lease gets the capability too: the api sends it with a tool call
# only while the emergency stop is off (APPLY_SUBMIT_ENABLED, the administrator's pause), and
# only with it may that lease's tools act on a submit element (actions.Tab.judge).
# A20: Review first's agent lease gets one too, for the gate's click after the person's Confirm
# only: on it a call with the capability is a browser_click (the agent's session never has it).
GATE_PURPOSES = ("apply_submit", "profile_edit", actions.AGENT_PURPOSE, actions.REVIEW_PURPOSE)
# What Playwright's error says when another element would take the click or the hover (its
# actionability log): told to the agent as `element_covered` (a cookie banner, 2026-10-28).
COVERED = "intercepts pointer events"
LEASE_ID = r"(?P<lease_id>[0-9a-f-]{36})"
LOCKS: dict[str, asyncio.Lock] = {}
PACER = pacing.Pacer()
# What the app may do on an `apply_manual` lease while the person holds the input: read, open the
# form or inspect its controls. Attaching a document claims the app's input turn.
PERSON_TIME = frozenset({
    "browser_snapshot", "browser_navigate", "browser_box",
    "browser_take_screenshot", "browser_wait_for",
})  # fmt: skip


def _hash(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def issue_capability(lease: Lease) -> str | None:
    """The gate's capability of a new lease, for the gate's purposes only."""
    if lease.request.purpose not in GATE_PURPOSES:
        return None
    capability = secrets.token_urlsafe(32)
    lease.gate_hash = _hash(capability)
    return capability


def state_of(lease: Lease) -> actions.State:
    state = lease.scratch.get("tools")
    if state is None:
        state = lease.scratch["tools"] = actions.State()
    return state


def _lock(lease: Lease, held: Any = None) -> asyncio.Lock:
    # One lock per lease, and only those of the leases held (`held`: their ids) are kept.
    kept = {lease.lease_id, *(held or ())}
    for old in [key for key in LOCKS if key not in kept]:
        del LOCKS[old]
    return LOCKS.setdefault(lease.lease_id, asyncio.Lock())


def _held_ids(svc: Any) -> set[str]:
    return {lease.lease_id for lease in svc.manager.held()}


async def _run(
    svc: Any,
    lease_id: str,
    token: str,
    work: Any,
    *,
    touch: bool = True,
    passive_wait: bool = False,
) -> Any:
    try:
        return await svc.manager.call(lease_id, token, work, touch=touch, passive_wait=passive_wait)
    except LeaseEnded as exc:
        raise LeaseError(410, "lease_ended", reason=exc.reason) from None


def _tab(svc: Any, lease: Lease, *, gate: bool = False) -> actions.Tab:
    from browserd.live import live_of

    live = live_of(svc)
    epoch = lease.scratch.get("input_epoch", 0)
    slot_of = getattr(svc.manager.browser, "slot_of", None)
    return actions.Tab(
        request=lease.request,
        state=state_of(lease),
        browser=svc.manager.browser,
        pacer=PACER,
        gate=gate,
        lease_tag=lease.lease_id[:8],
        input_allowed=lambda: (
            svc.manager.get(lease.lease_id) is lease
            and not lease.person_input
            and live.holder(lease.lease_id) is None
            and not live.input_held()
            and lease.scratch.get("input_epoch", 0) == epoch
            and (lease.request.purpose != MANUAL_PURPOSE or lease.app_turn)
        ),
        person_holds=lambda: (
            svc.manager.get(lease.lease_id) is lease and live.person_holds(lease.lease_id)
        ),
        slot=slot_of(lease) if callable(slot_of) else None,
        epoch=lambda: lease.scratch.get("input_epoch", 0),
        agent_input=lambda: (
            svc.manager.get(lease.lease_id) is lease
            and not lease.person_input
            and live.holder(lease.lease_id) is None
            and not live.input_held()
        ),
    )


async def _turn(svc: Any, lease: Lease, tab: actions.Tab) -> dict[str, Any] | None:
    from browserd.live import live_of

    if lease.request.purpose == MANUAL_PURPOSE or lease.wait_reason in APPLY_WAITS:
        return None
    if await live_of(svc).agent_turn(lease.lease_id) is None:
        return None
    # The caller must inspect the new page before retrying. In particular, an old Submit or
    # Save cannot resume after the person may have changed its approved fields.
    page = await actions.run(tab, "browser_snapshot", {})
    title = str(page.get("title") or "the current page")
    return {
        **actions.failure("person_used", f"The person used the browser; the page is now {title}."),
        "page": page,
    }


async def call_tool(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    name, lease_id = match["name"], match["lease_id"]
    if name not in actions.TOOLS:
        raise LeaseError(404, "unknown_tool")
    token = req.headers.get("x-lease-token", "")
    lease = svc.manager.check_token(lease_id, token)
    if not lease.request.automation:  # B7: a person's own session has no agent
        raise LeaseError(409, "person_session")
    args = req.json()
    if not isinstance(args, dict):
        raise LeaseError(400, "bad_args")
    capability = req.headers.get("x-gate-capability")
    if capability is not None:
        good = bool(lease.gate_hash) and hmac.compare_digest(lease.gate_hash, _hash(capability))
        agent = lease.request.purpose == actions.AGENT_PURPOSE
        if not good or (name != "browser_click" and not (agent and name in actions.AGENT_ACTS)):
            raise LeaseError(403, "bad_capability")
    manual = lease.request.purpose == MANUAL_PURPOSE
    tab = _tab(svc, lease, gate=capability is not None)

    async def work() -> dict[str, Any]:
        async with _lock(lease, _held_ids(svc)):
            if taken := await _turn(svc, lease, tab):
                return taken
            if manual and not lease.app_turn and name not in PERSON_TIME:
                log.info("lease %s: %s refused: person_input", lease_id[:8], name)
                return actions.failure("person_input", "Refused: the person holds the input.")
            try:
                return await actions.run(tab, name, args)
            except ValueError as exc:
                said = actions.failure("bad_args", f"Bad argument: {exc}.")
                return actions.close_codes(tab, name) if tab.state.shown.found(said) else said
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                kind = type(exc).__name__
                if actions.GUARD_FAILED_NOTE in getattr(exc, "__notes__", ()):
                    # A tab off the list could not be closed, or the page not taken back from
                    # an address off it (Tab.settle): no page the agent may recover on, so its
                    # own code, which ends the website in the api (round 2 of PR 720).
                    log.warning("lease %s: %s guard failed: %s", lease_id[:8], name, kind)
                    return actions.failure(
                        "guard_failed",
                        "Refused: the browser could not take back a page outside the allow list.",
                    )
                # Why, in the code's own words only (actions.actionability, round 2).
                log.warning(
                    "lease %s: %s failed: %s reason=%s",
                    lease_id[:8],
                    name,
                    kind,
                    actions.actionability(exc),
                )
                if COVERED in str(exc):  # Playwright's actionability log: a banner over it
                    return actions.failure(
                        "element_covered",
                        "Another element covers this one, such as a cookie banner: close it "
                        "first, then try again.",
                    )
                return actions.failure("page_error", "The page did not let this action finish.")

    passive = name == "browser_snapshot" and args.get("passive") is True
    wait_read = (
        passive and lease.request.purpose == "apply_fill" and lease.wait_reason in APPLY_WAITS
    )
    passive = passive and (manual or wait_read)
    return 200, await _run(svc, lease_id, token, work, touch=not passive, passive_wait=wait_read)


async def apply_wait(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    """Private Apply code path. No duration, arbitrary tool, or sign-in handoff is accepted."""
    lease_id, action = match["lease_id"], match["action"]
    lease = svc.manager.check_token(lease_id, req.headers.get("x-lease-token", ""))
    if lease.request.purpose != "apply_fill" or not lease.request.automation:
        raise LeaseError(403, "wrong_purpose")
    body = req.json()
    expected = {"reason"} if action == "begin" else set()
    if not isinstance(body, dict) or set(body) != expected:
        raise LeaseError(400, "bad_args")
    if action == "begin" and (
        not isinstance(body["reason"], str) or body["reason"] not in APPLY_WAITS
    ):
        raise LeaseError(400, "bad_args")
    async with _lock(lease, _held_ids(svc)):
        if svc.manager.get(lease.lease_id) is not lease:
            raise LeaseError(410, "lease_ended")
        now = svc.manager.clock()
        if reason := lease.expired(now):
            await svc.manager.release(lease_id, reason)
            raise LeaseError(410, "lease_ended", reason=reason)
        if action == "begin":
            if lease.state == "waiting_person" and lease.wait_reason not in APPLY_WAITS:
                raise LeaseError(409, "waiting_person")
            # One immutable allowance for the lease, including repeated interruptions.
            deadline = lease.scratch.setdefault("apply_wait_deadline", now + APPLY_WAIT_S)
            if now >= deadline:
                await svc.manager.release(lease_id, "person_timeout")
                raise LeaseError(410, "lease_ended", reason="person_timeout")
            lease.wait_person(now, body["reason"], "", deadline - now)
            lease.person_input = True
        elif lease.state != "waiting_person" or lease.wait_reason not in APPLY_WAITS:
            raise LeaseError(409, "not_waiting")
        elif action == "resume":
            lease.person_input = False
            from browserd.live import live_of

            live_of(svc).give_back(lease_id)
            lease.resume(now)
        return 200, {"lease": lease.public(now)}


ASK_ID = re.compile(r"^[0-9a-f]{16}$")
CODE = re.compile(r"^[0-9A-Za-z]{6,16}$")  # the api's applier.CODE, spaces and hyphens out
ASK_KEYS = frozenset({"left_s", "ask", "code"})


def _begin_body(body: Any) -> bool:
    if not isinstance(body, dict) or "left_s" not in body or not set(body) <= ASK_KEYS:
        return False
    left, ask, code = body["left_s"], body.get("ask", ""), body.get("code", False)
    if type(left) is not int or not 1 <= left <= ASK_MAX_S or type(code) is not bool:
        return False
    return isinstance(ask, str) and (ASK_ID.fullmatch(ask) is not None or (ask == "" and not code))


async def agent_ask(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    """A25, code owned (never a model tool): `begin` `{left_s, ask, code}` puts the apply agent's
    lease in its wait for the person (`ask_person`, the tab's host noted, both timers suspended);
    a lease the person holds already stays theirs. `ask` names the ask, and `code` says whether a
    code the person gives in the app may answer it (`give_code`); a begin drops a code left from
    an ask before. `resume` `{}` makes it active again after the person's answer in the app; a
    take over under way keeps it until Give back. No code is taken after a resume. A begin also
    answers `person_used`: the person took the lease over since the agent's last tool call, told
    here once, in place of the next tool call (`Live.agent_turn`)."""
    from browserd.live import live_of

    lease_id, action = match["lease_id"], match["action"]
    lease = svc.manager.check_token(lease_id, req.headers.get("x-lease-token", ""))
    if lease.request.purpose not in ASK_PURPOSES or not lease.request.automation:
        raise LeaseError(403, "wrong_purpose")
    body = req.json()
    if action == "begin" and not _begin_body(body):
        raise LeaseError(400, "bad_args")
    if action == "resume" and body != {}:
        raise LeaseError(400, "bad_args")
    state = state_of(lease)
    async with _lock(lease, _held_ids(svc)):
        if svc.manager.get(lease.lease_id) is not lease:
            raise LeaseError(410, "lease_ended")
        now = svc.manager.clock()
        if reason := lease.expired(now):
            await svc.manager.release(lease_id, reason)
            raise LeaseError(410, "lease_ended", reason=reason)
        if action == "begin":
            host = ""
            with contextlib.suppress(Exception):
                if state.page is not None and not state.page.is_closed():
                    host = (urlsplit(state.page.url).hostname or "")[:253]
            if state.shown.found(host):  # an answer to the api, which shows it: never a code
                host, state.code_closed = "", True
            state.drop_code()
            state.ask_id, state.ask_host = body.get("ask", ""), host
            state.ask_code = body.get("code", False)
            if lease.state == "active":
                lease.wait_person(now, "ask_person", host, body["left_s"])
            used = live_of(svc).used
            told = {"person_used": lease.lease_id in used}
            used.discard(lease.lease_id)
        else:
            state.ask_code, told = False, {}
            if lease.wait_reason == "ask_person":
                lease.resume(now)
        return 200, {"lease": lease.public(now), **told}


async def give_code(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    """A25, the api's code path only (the control secret, no lease token, never a model tool):
    `{user_id, ask, code}` keeps the code the person gave in the app on their apply agent's lease
    while its ask `ask` waits for one (`agent_ask` begin with `code`), bound to the host of that
    ask's page, until `type_code` takes it, the next act or ask, `erase_code` or the lease's end;
    one code per ask. No answer of the lease holds it until the lease ends (`State.shown`).
    404 another lease or person, 403 another purpose, 409 no such ask waits or a code waits
    already, 400 a malformed body. Its answer, its refusals and its log line hold no code."""
    lease = svc.manager.get(match["lease_id"])
    body = req.json()
    if not isinstance(body, dict) or set(body) != {"user_id", "ask", "code"}:
        raise LeaseError(400, "bad_args")
    if lease is None or body["user_id"] != lease.request.user_id:
        raise LeaseError(404, "not_found")
    if lease.request.purpose not in ASK_PURPOSES or not lease.request.automation:
        raise LeaseError(403, "wrong_purpose")
    if not isinstance(body["code"], str) or not CODE.fullmatch(body["code"]):
        raise LeaseError(400, "bad_args")
    state = state_of(lease)
    async with _lock(lease, _held_ids(svc)):
        waits = lease.state == "waiting_person" and lease.wait_reason in ("ask_person", "takeover")
        if not (waits and state.ask_code and state.ask_id and body["ask"] == state.ask_id):
            raise LeaseError(409, "not_waiting")
        if state.code is not None or not state.shown.add(body["code"]):
            raise LeaseError(409, "not_waiting")
        state.code, state.code_host = body["code"], state.ask_host
    log.info("lease %s: the person gave a code", lease.lease_id[:8])
    return 200, {"ok": True}


async def erase_code(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    """A25, the api's and the worker's: `{user_id}` drops the code the person gave, if any (an
    answer the api could not record, the run's end); no answer holds it until the lease ends. 404
    another lease or person."""
    lease = svc.manager.get(match["lease_id"])
    body = req.json()
    if not isinstance(body, dict) or set(body) != {"user_id"}:
        raise LeaseError(400, "bad_args")
    if lease is None or body["user_id"] != lease.request.user_id:
        raise LeaseError(404, "not_found")
    state_of(lease).drop_code()
    return 200, {"ok": True}


async def put_file(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    name, lease_id = match["name"], match["lease_id"]
    token = req.headers.get("x-lease-token", "")
    lease = svc.manager.check_token(lease_id, token)
    if not lease.request.automation:
        raise LeaseError(409, "person_session")
    state = state_of(lease)
    code = policy.file_verdict(name, req.body, state.files)
    if code:
        raise LeaseError(413 if code == "file_too_large" else 400, code)

    async def work() -> dict[str, Any]:
        async with _lock(lease, _held_ids(svc)):
            # Again under the lease's lock: two PUTs of new names at FILES_MAX - 1 both passed
            # the check above, and only one may be held.
            again = policy.file_verdict(name, req.body, state.files)
            if again:
                raise LeaseError(413 if again == "file_too_large" else 400, again)
            state.files[name] = req.body
        return {"ok": True, "name": name, "size": len(req.body)}

    return 200, await _run(svc, lease_id, token, work)


async def linkedin_open(svc: Any, req: Any, match: re.Match[str]) -> tuple[int, Any]:
    """Private application code endpoint, never dispatched as an agent tool."""
    lease_id = match["lease_id"]
    token = req.headers.get("x-lease-token", "")
    lease = svc.manager.check_token(lease_id, token)
    body = req.json()
    if not isinstance(body, dict) or set(body) != {"job_id"} or not isinstance(body["job_id"], str):
        raise LeaseError(400, "bad_args")
    if not linkedin.JOB.fullmatch(body["job_id"]):
        raise LeaseError(400, "bad_args")
    tab = _tab(svc, lease)

    async def work() -> dict[str, Any]:
        async with _lock(lease, _held_ids(svc)):
            if taken := await _turn(svc, lease, tab):
                return taken
            try:
                tab.require_input()
                result = await linkedin.open_modal(
                    tab, body["job_id"], svc.manager.config.linkedin_stub_base_url
                )
            except actions.OffList:
                return await tab.settle(actions.refused("host_not_allowed"))
            except actions.PersonInput:
                return actions.failure("person_input", "Refused: the person holds the input.")
            except Exception:
                # A detached element during approach is a refusal, never a replacement click.
                result = actions.refused("linkedin_opener_refused")
            return await tab.settle(result)

    return 200, await _run(svc, lease_id, token, work)


# (method, pattern, handler, body_max): browserd/app.py makes its Route of each.
ROUTES = [
    ("POST", re.compile(rf"/leases/{LEASE_ID}/apply-wait/(?P<action>begin|read|resume)"),
     apply_wait, 128),
    ("POST", re.compile(rf"/leases/{LEASE_ID}/linkedin/open"), linkedin_open, 128),
    ("POST", re.compile(rf"/leases/{LEASE_ID}/ask/(?P<action>begin|resume)"), agent_ask, 128),
    ("POST", re.compile(rf"/leases/{LEASE_ID}/code"), give_code, 256),
    ("POST", re.compile(rf"/leases/{LEASE_ID}/code/erase"), erase_code, 128),
    # B27: a discovery's script of 40,000 characters, JSON escaped, and its scope of 32 KiB.
    ("POST", re.compile(rf"/leases/{LEASE_ID}/tools/(?P<name>[a-z_]{{1,48}})"), call_tool,
     320 * 1024),
    ("PUT", re.compile(rf"/leases/{LEASE_ID}/files/(?P<name>[^/]{{1,100}})"), put_file,
     policy.FILE_MAX),
]  # fmt: skip
