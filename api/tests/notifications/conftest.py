"""The api, its clock and two people (Alice, Bob), as the agents tests have them."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from app.identity.models import User
from app.notifications import tick
from tests.agents import conftest as agents
from tests.identity.api_helpers import Api, Clock
from tests.notifications.support import Browser, PushServices

migrated_url = agents.migrated_url
engine = agents.engine
factory = agents.factory
clock = agents.clock
key = agents.key
anthropic_api = agents.anthropic_api
app = agents.app
api = agents.api
alice = agents.alice
bob = agents.bob


@pytest.fixture
def services() -> PushServices:
    return PushServices()


@pytest.fixture
def run_tick(
    app: FastAPI, factory: sessionmaker[Session], clock: Clock, services: PushServices
) -> Callable[[], int]:
    """One tick of the worker, TICK_SECONDS after the last."""

    def one() -> int:
        clock.advance(seconds=tick.TICK_SECONDS)

        async def run() -> int:
            async with services.client() as client:
                return await tick.run(factory, app.state.credentials_keyring, clock, client)

        return asyncio.run(run())

    # The first tick of a server makes its key.
    one()
    return one


@pytest.fixture
def turn_on(api: Api) -> Callable[[str, Browser], str]:
    def one(token: str, browser: Browser) -> str:
        said = api.request("PUT", "/api/me/notifications/devices", token=token, json=browser.body())
        assert said.status_code == 200, said.text
        return str(said.json()["id"])

    return one


@pytest.fixture
def who(factory: sessionmaker[Session]) -> Callable[[str], uuid.UUID]:
    def one(email: str) -> uuid.UUID:
        with factory() as db:
            return db.scalars(sa.select(User.id).where(User.email == email)).one()

    return one
