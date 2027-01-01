"""/api/me/notifications: the caller's notifications (UI28).

- GET answers {public_key, kinds, devices}: the key a browser subscribes with, null when this
  server has none (no CREDENTIALS_KEY, or its worker has not run yet); the kinds with the person's
  choice; their devices, `current` for the ones turned on in this session.
- PUT /devices {endpoint, p256dh, auth}: this browser receives the notifications, until its
  session ends. Idempotent; 422 for an address that is no browser's push service.
- DELETE /devices/{id}: 204, also when there was none.
- POST /devices/{id}/test: one notification to that device, by the worker's next tick.
- PUT /kinds/{key} {on}: 204, 404 for a kind that does not exist.

No answer carries the address of a device: whoever holds it reaches that browser.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.agents.ratelimit import RateLimiter
from app.db import get_session
from app.identity import deps, throttle
from app.identity import service as identity_service
from app.identity.models import User
from app.identity.schemas import ErrorOut
from app.notifications import keys, service, webpush
from app.notifications.models import ENDPOINT_MAX, PushDevice

WINDOW_S = 10 * 60.0
WRITES_MAX = 60
TESTS_MAX = 5

NO_KEY = "Notifications are not set up on this server yet."
NO_DEVICE = "This device no longer receives notifications. Turn them on again."
NO_KIND = "No such notification."
NOT_A_BROWSER = "This browser's address for notifications is not one this app can use."


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/api/me/notifications", tags=["notifications"], dependencies=[Depends(_no_store)]
)

Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(deps.current_user)]
CurrentSession = Annotated[identity_service.ActiveSession, Depends(deps.current_session)]

_404 = {404: {"model": ErrorOut}}
_429 = {429: {"model": ErrorOut, "description": "Too many attempts; see Retry-After"}}


class KindOut(BaseModel):
    key: str
    title: str
    sentence: str
    on: bool


class DeviceOut(BaseModel):
    id: uuid.UUID
    user_agent: str | None
    current: bool
    created_at: datetime
    sent_at: datetime | None


class NotificationsOut(BaseModel):
    public_key: str | None
    kinds: list[KindOut]
    devices: list[DeviceOut]


class DeviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str = Field(min_length=1, max_length=ENDPOINT_MAX)
    p256dh: str = Field(min_length=1, max_length=100)
    auth: str = Field(min_length=1, max_length=40)


class TurnedOnOut(BaseModel):
    id: uuid.UUID


class KindIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


def limiters() -> dict[str, RateLimiter]:
    """One count per app, on its state (app.main)."""
    return {
        "writes": RateLimiter(WRITES_MAX, WINDOW_S),
        "tests": RateLimiter(TESTS_MAX, WINDOW_S),
    }


def _limit(request: Request, user: User, name: str) -> None:
    wait = request.app.state.notification_limits[name].take(user.id)
    if wait is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many changes. {throttle.wait_phrase(wait)}",
            headers={"Retry-After": str(wait)},
        )


@router.get("", response_model=NotificationsOut)
def read(request: Request, active: CurrentSession, db: Db) -> NotificationsOut:
    key = keys.public_key(db) if request.app.state.credentials_keyring is not None else None
    off = service.kinds_off(db, active.user.id)
    found = service.devices(db, active.user.id, deps.clock(request))
    return NotificationsOut(
        public_key=webpush.b64(key) if key is not None else None,
        kinds=[
            KindOut(key=k.key, title=k.title, sentence=k.sentence, on=k.key not in off)
            for k in service.KINDS
        ],
        devices=[
            DeviceOut(
                id=device.id,
                user_agent=user_agent,
                current=device.session_id == active.row.id,
                created_at=device.created_at,
                sent_at=device.sent_at,
            )
            for device, user_agent in found
        ],
    )


@router.put("/devices", response_model=TurnedOnOut, responses=_429)
def turn_on(body: DeviceIn, request: Request, active: CurrentSession, db: Db) -> TurnedOnOut:
    _limit(request, active.user, "writes")
    if request.app.state.credentials_keyring is None or keys.public_key(db) is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=NO_KEY)
    try:
        p256dh, auth = webpush.unb64(body.p256dh), webpush.unb64(body.auth)
    except ValueError:
        p256dh = auth = b""
    if webpush.endpoint_error(body.endpoint) or webpush.keys_error(p256dh, auth):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=NOT_A_BROWSER)
    device = service.turn_on(
        db, active.user.id, active.row.id, body.endpoint, p256dh, auth, deps.clock(request)
    )
    out = TurnedOnOut(id=device.id)
    db.commit()
    return out


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def turn_off(device_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    service.turn_off(db, user.id, device_id)
    db.commit()


@router.post(
    "/devices/{device_id}/test",
    status_code=status.HTTP_202_ACCEPTED,
    responses={**_404, **_429},
)
def test(device_id: uuid.UUID, request: Request, user: CurrentUser, db: Db) -> None:
    _limit(request, user, "tests")
    device = db.get(PushDevice, device_id)
    if device is None or device.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_DEVICE)
    now = deps.clock(request)
    service.put(db, device.id, service.test_notice(now), now)
    db.commit()


@router.put("/kinds/{key}", status_code=status.HTTP_204_NO_CONTENT, responses={**_404, **_429})
def set_kind(key: str, body: KindIn, request: Request, user: CurrentUser, db: Db) -> None:
    _limit(request, user, "writes")
    kind = service.BY_KEY.get(key)
    if kind is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_KIND)
    service.set_kind(db, user.id, kind, body.on, deps.clock(request))
    db.commit()
