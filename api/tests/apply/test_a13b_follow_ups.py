"""Follow ups of A13b (issue #522): Cancel stops a Full auto item the app is still deciding on,
before any click. Full auto has had no hold and no rehearsal since the owner's answers of
2026-11-30 (docs/decisions.md, "Browser and apply"): the settings that set them are gone, and one
left in an environment is ignored."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply.models import State
from app.config import Settings, load_settings
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application
from tests.apply.test_a13_full_auto import (
    api,
    authorisations,
    filled,
    job,
    stub,
    turn_on,
)
from tests.identity.api_helpers import Api

__all__ = ["api", "stub"]

URL = "postgresql+psycopg://x:y@db/z"
GONE = ("APPLY_HOLD_S", "APPLY_REHEARSALS", "TEST_APPLY_HOLD_S")


# --- the settings of the hold and the rehearsals are gone ---------------------------------------


def test_a_hold_or_rehearsal_setting_left_in_the_environment_is_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in GONE:
        monkeypatch.setenv(name, "60")
    monkeypatch.setenv("DATABASE_URL", URL)
    found = load_settings()
    assert not {name.lower() for name in GONE} & set(Settings.model_fields)
    assert not hasattr(found, "apply_hold_floor_s")


def test_the_settings_answer_names_no_hold_and_no_rehearsal(api: Api, person_a: Person) -> None:
    token = api.login_token(person_a.email)
    shown = api.get("/api/apply/settings", token=token).json()
    assert not {"hold_s", "hold_min_s", "rehearsals", "rehearsals_done"} & set(shown)
    put = api.request("PUT", "/api/apply/settings", token=token, json={"hold_s": 1800})
    assert put.status_code == 422


# --- Cancel while the app decides ----------------------------------------------------------------


def test_cancel_of_an_item_the_app_still_decides_on_stops_it_before_any_click(
    api: Api,
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    stub: str,
) -> None:
    turn_on(db, person_a)
    app_id = filled(db, factory, person_a, stub)
    assert (application(db, app_id).state, application(db, app_id).mode.value) == (
        State.ready,
        "full_auto",
    )
    other = api.post(f"/api/applications/{app_id}/cancel", token=api.login_token(person_b.email))
    assert other.status_code == 404
    cancelled = api.post(
        f"/api/applications/{app_id}/cancel", token=api.login_token(person_a.email)
    )
    assert (cancelled.status_code, cancelled.json()["state"]) == (200, "cancelled")
    _, decided = job(factory, stub, app_id, AT)
    _, after = job(factory, stub, app_id, AT + timedelta(minutes=1))
    assert (decided.gate_clicks, after.gate_clicks) == ([], [])
    db.expire_all()
    assert application(db, app_id).state is State.cancelled
    assert authorisations(db, app_id) == []
