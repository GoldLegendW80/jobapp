"""D33 (owner, 2026-11-29: "je ne veux pas de cette validation humaine"): no version of a document
is approved. The approve route answers as a route that does not exist, no route writes
`approved_at`, "Mark as sent" freezes the version it names whatever an older release approved,
and in the code only retention still reads the column (it keeps the versions approved before),
until a contract migration drops it. `current`, the freeze at `applied` and the apply run are in
test_freeze.py and tests/apply/test_356_render_wait.py."""

from __future__ import annotations

import ast
import uuid
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

import app as app_package
from app.documents.models import DocumentVersion, Kind
from tests.documents.render_support import CV
from tests.documents.test_freeze import (
    _approved_before,
    _marks,
    _status,
    _write,
    both,
    two,
)
from tests.identity.api_helpers import Api
from tests.identity.conftest import api, app, clock, engine, factory, migrated_url

__all__ = ["api", "app", "both", "clock", "engine", "factory", "migrated_url", "two"]

APP = Path(app_package.__file__).parent


def _approvals(factory: sessionmaker[Session], document: uuid.UUID) -> dict[int, bool]:
    """number -> whether `approved_at` holds a value."""
    with factory() as db:
        rows = db.execute(
            sa.select(DocumentVersion.number, DocumentVersion.approved_at).where(
                DocumentVersion.document_id == document
            )
        ).all()
    return {number: at is not None for number, at in sorted(rows)}


def test_the_approve_route_answers_as_a_route_that_does_not_exist(
    both: dict[str, Any], api: Api, factory: sessionmaker[Session]
) -> None:
    base = f"/api/documents/{both['cv']}/versions/1"
    unknown = api.post(f"{base}/no-such-action", token=both["alex"])
    for token in (both["alex"], both["blake"]):
        approve = api.post(f"{base}/approve", token=token)
        assert (approve.status_code, approve.json()) == (unknown.status_code, unknown.json())
    assert unknown.status_code == 404
    assert _approvals(factory, both["cv"]) == {1: False, 2: False}


def test_no_route_writes_approved_at_and_a_mark_written_before_stays_as_it_was(
    both: dict[str, Any], api: Api, factory: sessionmaker[Session], clock: Any
) -> None:
    token, cv = both["alex"], both["cv"]
    _approved_before(factory, cv, 1)
    assert api.post(f"/api/documents/{cv}/versions/1/restore", token=token).status_code == 200
    assert api.post(f"/api/documents/{cv}/render", token=token).status_code == 202
    _write(factory, clock, both["alex_id"], both["posting"], Kind.cv, {**CV, "headline": "Third"})
    assert api.post(f"/api/documents/{cv}/versions/2/mark-sent", token=token).status_code == 200
    _status(api, token, both["posting"], "applied")
    listed = api.get(f"/api/documents/{cv}/versions", token=token).json()
    assert [one["number"] for one in listed] == [3, 2, 1]
    assert all("approved_at" not in one for one in listed)
    posting = api.get(f"/api/jobs/{both['posting']}/documents", token=token).json()
    assert all("approved" not in one for one in posting["documents"])
    assert _approvals(factory, cv) == {1: True, 2: False, 3: False}
    assert _approvals(factory, both["letter"]) == {1: False}


def test_mark_as_sent_freezes_the_version_named_whatever_was_approved(
    both: dict[str, Any], api: Api, factory: sessionmaker[Session]
) -> None:
    _approved_before(factory, both["cv"], 2)
    url = f"/api/documents/{both['cv']}/versions/1/mark-sent"
    assert api.post(url, token=both["alex"]).status_code == 200
    assert _marks(factory, both["cv"]) == {1: "marked_sent", 2: None}
    _status(api, both["alex"], both["posting"], "applied")
    assert _marks(factory, both["cv"]) == {1: "marked_sent", 2: None}
    assert _marks(factory, both["letter"]) == {1: "applied"}


def _names_approved_at(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == "approved_at"
    if isinstance(node, ast.keyword):
        return node.arg == "approved_at"
    if isinstance(node, ast.Name):
        return node.id == "approved_at"
    return isinstance(node, ast.Constant) and node.value == "approved_at"


def _owners(tree: ast.AST, owner: str) -> set[str]:
    """The names of the innermost functions or classes whose code (not text) names the column."""
    found: set[str] = set()
    for child in ast.iter_child_nodes(tree):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            found |= _owners(child, child.name)
        elif any(_names_approved_at(node) for node in ast.walk(child)):
            found.add(owner)
    return found


def test_in_the_app_only_the_model_and_retention_name_approved_at() -> None:
    """Nothing reads or writes the column but the table's model and `store.prune`, which keeps
    the versions an older release approved. A contract migration removes both with it."""
    found = sorted(
        (path.relative_to(APP).as_posix(), owner)
        for path in APP.rglob("*.py")
        for owner in _owners(ast.parse(path.read_text(encoding="utf-8")), "<module>")
    )
    assert found == [("documents/models.py", "DocumentVersion"), ("documents/store.py", "prune")]
