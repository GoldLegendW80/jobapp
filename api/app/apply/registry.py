"""The routers of the apply module, included once by app.main (apply A2).

The list is complete from the first day, one line per router file, with the task that adds the
file (tasks/apply/todo.md, "Who owns which shared file"). A file that does not exist yet is
skipped; one that exists and fails to import fails the start. So a later task adds its file and
changes no line here, nor in app.main.
"""

import importlib
import importlib.util

from fastapi import APIRouter, FastAPI

ROUTER_MODULES: tuple[str, ...] = (
    "router",  # A2: start an application, list and read them
    "approval_router",  # A6: approve, reject, cancel, submitted, retry
    "settings_router",  # A11: the Applications settings, company caps, the answer bank
    "queue_router",  # A12: the review queue
    "full_auto_router",  # A13a: the rehearsal's answer
    "manual_router",  # A9: Apply myself's panel
    "profile_router",  # A18a: Complete my profile on this site, the run
    "profile_approve_router",  # A18b: its gate and its save
    "bulk_router",  # Apply to the selected postings of the Jobs list and the map
    "followups_router",  # Follow ups of sent applications (owner, 2026-11-07)
    "relaunch_router",  # A40: relaunch past applications together
)


def load(
    names: tuple[str, ...] = ROUTER_MODULES, package: str = "app.apply"
) -> tuple[APIRouter, ...]:
    """The `router` of every listed module that exists, in the order of the list."""
    found: list[APIRouter] = []
    for name in names:
        if importlib.util.find_spec(f"{package}.{name}") is None:
            continue
        router = importlib.import_module(f"{package}.{name}").router
        if not isinstance(router, APIRouter):
            raise TypeError(f"{package}.{name}.router is not an APIRouter")
        found.append(router)
    return tuple(found)


def include(app: FastAPI) -> None:
    from app.apply import list_filter
    from app.apply.signin import register

    register()
    list_filter.register()
    for router in load():
        app.include_router(router)
