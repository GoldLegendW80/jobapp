"""A render wait belongs to one render of one fill attempt, not to a poll or a dead lease."""

from types import SimpleNamespace
from unittest.mock import Mock

from app.apply import run
from tests.apply.conftest import AT


def _db(*events: SimpleNamespace) -> Mock:
    db = Mock()
    db.execute.return_value.all.return_value = [(e.at, e.data) for e in events]
    return db


def _render_wait(**data: object) -> SimpleNamespace:
    return SimpleNamespace(at=AT, data={"needs": run.RENDERING, "document": "cv", **data})


def test_a_changed_needs_does_not_restart_the_same_attempts_render_wait() -> None:
    letter = SimpleNamespace(at=AT, data={"needs": "documents:writing", "document": "letter"})
    db = _db(letter, _render_wait(attempt=1, revision=4))
    application = SimpleNamespace(id="application", user_id="person", needs="retry", attempt=1)
    assert run._render_wait_start(db, application, "cv", 4) == AT
    application.attempt = 2
    assert run._render_wait_start(db, application, "cv", 4) is None


def test_another_render_or_a_step_2_that_went_on_starts_a_new_hour() -> None:
    application = SimpleNamespace(id="application", user_id="person", needs=None, attempt=1)
    db = _db(_render_wait(attempt=1, revision=4))
    assert run._render_wait_start(db, application, "cv", 5) is None
    browser = SimpleNamespace(at=AT, data={"needs": "browser_queue", "position": 2})
    db = _db(browser, _render_wait(attempt=1, revision=4))
    assert run._render_wait_start(db, application, "cv", 4) is None


def test_a_wait_written_before_the_revision_was_recorded_keeps_its_hour() -> None:
    application = SimpleNamespace(id="application", user_id="person", needs=None, attempt=1)
    assert run._render_wait_start(_db(_render_wait(attempt=1)), application, "cv", 7) == AT
