"""D6: the documents api through the app, two e2e people. Isolation (another person's ids are
404), the save with If-Match and its notes, the render request coalesced, the PDF and page image
headers, versions with their corrections and restore, language and template switches
(unknown, another person's, a frozen latest), the templates and their thumbnails, the settings,
the literal paths before `/api/documents/{id}`, an edit kept while the render queue is full, and
the file name's ASCII spelling."""

from __future__ import annotations

import asyncio
import copy
import io
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

import pypdfium2 as pdfium
import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from PIL import Image
from sqlalchemy.orm import Session, sessionmaker

from app.agents import runs as agent_runs
from app.agents.crypto import Keyring
from app.agents.definitions import DEFAULT_MODEL
from app.agents.models import AgentRun, ModelCredential, RunStatus
from app.body_limit import DEFAULT_MAX_BYTES, TOO_LARGE, limit_for
from app.documents import content, render_job, store
from app.documents.models import (
    Document,
    DocumentVersion,
    FreezeReason,
    GenerationMode,
    GenerationStatus,
    GenerationTrigger,
)
from app.documents.router import NAME_MAX, UNDRAWABLE, ascii_name
from app.documents.settings import STARTER_PHRASES
from tests.agents.conftest import new_key
from tests.agents.run_helpers import save_credential
from tests.documents.render_support import (
    CV,
    FakeRenderer,
    RecordingQueue,
    give_profile,
    pdf_of,
)
from tests.identity.api_helpers import Api, make_user
from tests.identity.conftest import api, app, clock, engine, factory, migrated_url

__all__ = ["api", "app", "clock", "engine", "factory", "migrated_url"]

ALEX = "e2e-docs-api-alex@example.org"
BLAKE = "e2e-docs-api-blake@example.org"


@pytest.fixture
def queue(app: FastAPI) -> RecordingQueue:
    recording = RecordingQueue()
    app.state.queue = recording
    return recording


def _person(
    factory: sessionmaker[Session], api: Api, email: str, clock: Any
) -> tuple[str, uuid.UUID]:
    user = make_user(factory, email=email, name=email.split("@")[0])
    give_profile(factory, user.id, clock())
    return api.login_token(email), user.id


def _posting(
    factory: sessionmaker[Session], user: uuid.UUID, company: str = "Lumen Café"
) -> uuid.UUID:
    with factory() as db:
        found = db.execute(
            sa.text(
                "INSERT INTO jobs (user_id, slug, company, title, posting_text) VALUES "
                "(:u, :s, :c, 'Platform engineer', 'Lumen is hiring a platform engineer.') "
                "RETURNING id"
            ),
            {"u": user, "s": f"lumen-{uuid.uuid4().hex[:8]}", "c": company},
        ).scalar_one()
        db.commit()
    return found


def _document(
    factory: sessionmaker[Session], user: uuid.UUID, posting: uuid.UUID, clock: Any
) -> uuid.UUID:
    with factory() as db:
        document = store.get_or_create(db, user, posting, store.Kind.cv, at=clock())
        db.commit()
        return document.id


def _render(factory: sessionmaker[Session], queue: RecordingQueue, clock: Any) -> None:
    ctx = {
        "sessions": factory,
        "clock": clock,
        "documents_render": FakeRenderer(),
        "documents_retry_after_s": 0,
    }
    for job in queue.jobs:
        asyncio.run(render_job.render_document(ctx, *job["args"]))
    queue.jobs.clear()


@pytest.fixture
def two(
    factory: sessionmaker[Session], api: Api, clock: Any, queue: RecordingQueue
) -> dict[str, Any]:
    alex, alex_id = _person(factory, api, ALEX, clock)
    blake, _ = _person(factory, api, BLAKE, clock)
    posting = _posting(factory, alex_id)
    document = _document(factory, alex_id, posting, clock)
    return {
        "alex": alex,
        "blake": blake,
        "alex_id": alex_id,
        "posting": posting,
        "document": document,
    }


def _save(api: Api, token: str, document: uuid.UUID, content: dict[str, Any], revision: int) -> Any:
    return api.request(
        "PUT",
        f"/api/documents/{document}/draft",
        token=token,
        json=content,
        headers={"If-Match": str(revision)},
    )


def test_save_render_read_the_pdf_and_the_page_image(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    alex, document = two["alex"], two["document"]
    saved = _save(api, alex, document, CV, 1)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["draft_revision"] == 2
    assert body["render"]["state"] == "queued"
    assert saved.headers["cache-control"] == "private, no-store"
    for _ in range(3):  # coalesced: one job
        asked = api.post(f"/api/documents/{document}/render", token=alex)
        assert asked.status_code == 202
    assert len(queue.jobs) == 1
    _render(factory, queue, clock)
    read = api.get(f"/api/documents/{document}", token=alex).json()
    assert read["render"] == {"state": "idle", "revision": 2, "error": None, "message": None}
    assert read["latest"]["number"] == 1
    assert read["latest"]["has_pdf"] is True
    pdf = api.get(f"/api/documents/{document}/versions/1/pdf", token=alex)
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"] == 'inline; filename="Alex_Example_Lumen_Cafe_CV.pdf"'
    assert pdf.headers["cache-control"] == "private, no-store"
    assert pdf.headers["x-content-type-options"] == "nosniff"
    png = api.get(f"/api/documents/{document}/versions/1/page1.png?width=200", token=alex)
    assert png.status_code == 200
    assert png.content.startswith(b"\x89PNG")
    assert png.headers["cache-control"] == "private, no-store"
    listed = api.get(f"/api/jobs/{two['posting']}/documents", token=alex).json()["documents"]
    assert [d["id"] for d in listed] == [str(document)]
    assert listed[0]["sent"] == []
    with factory() as db:
        status = db.execute(
            sa.text("SELECT status FROM jobs WHERE id = :j"), {"j": two["posting"]}
        ).scalar_one()
    assert status == "cv_ready"


def _tall_page() -> bytes:
    document = pdfium.PdfDocument.new()
    document.new_page(20, 14_400).close()
    out = io.BytesIO()
    document.save(out)
    document.close()
    return out.getvalue()


UNDRAWABLE_PDFS = [
    pytest.param(lambda pdf: b"<html>not a PDF</html>", id="non PDF bytes"),
    pytest.param(lambda pdf: pdf[: len(pdf) // 3], id="a truncated PDF"),
    pytest.param(lambda pdf: b"%PDF-1.7\n%%EOF\n", id="a header and nothing"),
    pytest.param(lambda pdf: _tall_page(), id="a page 720 times as long as wide"),
]


@pytest.mark.parametrize("spoil", UNDRAWABLE_PDFS)
def test_a_pdf_that_cannot_be_drawn_answers_422_with_a_sentence(
    two: dict[str, Any],
    api: Api,
    factory: sessionmaker[Session],
    queue: RecordingQueue,
    clock: Any,
    spoil: Any,
) -> None:
    alex, document = two["alex"], two["document"]
    assert _save(api, alex, document, CV, 1).status_code == 200
    _render(factory, queue, clock)
    with factory.begin() as db:
        pdf = db.execute(
            sa.text("SELECT pdf FROM document_versions WHERE document_id = :d"), {"d": document}
        ).scalar_one()
        db.execute(
            sa.text("UPDATE document_versions SET pdf = :p WHERE document_id = :d"),
            {"p": spoil(bytes(pdf)), "d": document},
        )
    png = api.get(f"/api/documents/{document}/versions/1/page1.png", token=alex)
    assert png.status_code == 422
    assert png.json() == {"detail": UNDRAWABLE}


def test_a_large_rendered_pdf_draws_its_first_page(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    alex, document = two["alex"], two["document"]
    assert _save(api, alex, document, CV, 1).status_code == 200
    _render(factory, queue, clock)
    large = pdf_of(3_000)
    assert len(large) > 300_000  # 3,000 pages
    with factory.begin() as db:
        db.execute(
            sa.text("UPDATE document_versions SET pdf = :p WHERE document_id = :d"),
            {"p": large, "d": document},
        )
    png = api.get(f"/api/documents/{document}/versions/1/page1.png?width=1200", token=alex)
    assert png.status_code == 200
    assert Image.open(io.BytesIO(png.content)).width == 1200


def test_posting_documents_name_a_failed_generation_until_a_later_one_replaces_it(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], clock: Any
) -> None:
    """D12: the card says why the last attempt failed; a later open or done one hides it."""
    alex, document = two["alex"], two["document"]
    url = f"/api/jobs/{two['posting']}/documents"
    assert api.get(url, token=alex).json()["documents"][0]["generation"] is None
    with factory() as db:
        made = []
        for status, error in (("failed", "token_limit"), ("done", None)):
            made.append(
                store.create_generation(
                    db,
                    two["alex_id"],
                    document,
                    GenerationMode.posting,
                    GenerationTrigger.auto,
                    at=clock(),
                    estimate={},
                    token_ceiling=1000,
                    status=GenerationStatus(status),
                ),
            )
            made[-1].error = error
            db.commit()
            if status == "failed":
                shown = api.get(url, token=alex).json()["documents"][0]["generation"]
                assert shown == {
                    "status": "failed",
                    "wait_reason": None,
                    "error": "token_limit",
                    "resumes_at": None,
                }
                clock.advance(seconds=1)
    assert api.get(url, token=alex).json()["documents"][0]["generation"] is None
    other = api.get(url, token=two["blake"])
    assert other.status_code == 404


def test_a_writer_waiting_for_the_usage_limit_s_reset_says_when_it_resumes(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], clock: Any
) -> None:
    """Agents A15: the posting's documents serve the reset while the writer's run is queued."""
    alex, alex_id = two["alex"], two["alex_id"]
    url = f"/api/jobs/{two['posting']}/documents"
    reset = clock() + timedelta(hours=5)
    save_credential(factory, Keyring.from_text(new_key()), alex_id)
    with factory() as db:
        generation = store.create_generation(
            db,
            alex_id,
            two["document"],
            GenerationMode.posting,
            GenerationTrigger.click,
            at=clock(),
            estimate={},
            token_ceiling=1000,
            status=GenerationStatus.running,
        )
        run = agent_runs.create_run(
            db, alex_id, "echo", two["posting"], {"message": "hello"}, DEFAULT_MODEL, clock()
        )
        generation.run_id, run_id = run.id, run.id
        db.execute(
            sa.update(ModelCredential)
            .where(ModelCredential.user_id == alex_id)
            .values(limited_until=reset)
        )
        db.commit()

    def shown() -> Any:
        return api.get(url, token=alex).json()["documents"][0]["generation"]["resumes_at"]

    assert datetime.fromisoformat(shown()) == reset
    clock.advance(seconds=5 * 3600 - 1)
    assert datetime.fromisoformat(shown()) == reset
    clock.advance(seconds=1)
    assert shown() is None  # the reset has come: the run starts
    clock.advance(seconds=-1)
    with factory() as db:
        db.execute(
            sa.update(AgentRun).where(AgentRun.id == run_id).values(status=RunStatus.running)
        )
        db.commit()
    assert shown() is None  # a writer that runs waits for nothing


@pytest.mark.parametrize(
    ("modes", "shown"),
    [
        # A chat or a shortening that fails is not the writing of the document: no "Try again".
        ((("posting", "done"), ("chat", "failed")), None),
        ((("posting", "done"), ("shorten", "failed")), None),
        # Nor does one that ends well hide a writing that failed before it.
        ((("posting", "failed"), ("chat", "done")), "failed"),
        ((("posting", "failed"), ("shorten", "failed")), "failed"),
        ((("chat", "failed"), ("posting", "failed")), "failed"),
        ((("posting", "failed"), ("posting", "done")), None),
    ],
)
def test_posting_documents_name_only_a_failed_writing_of_the_document(
    two: dict[str, Any],
    api: Api,
    factory: sessionmaker[Session],
    clock: Any,
    modes: tuple[tuple[str, str], ...],
    shown: str | None,
) -> None:
    alex, document = two["alex"], two["document"]
    with factory() as db:
        for mode, status in modes:
            made = store.create_generation(
                db,
                two["alex_id"],
                document,
                GenerationMode(mode),
                GenerationTrigger.click,
                at=clock(),
                estimate={},
                token_ceiling=1000,
                status=GenerationStatus(status),
            )
            made.error = "run_failed" if status == "failed" else None
            db.commit()
            clock.advance(seconds=1)
    generation = api.get(f"/api/jobs/{two['posting']}/documents", token=alex).json()["documents"][
        0
    ]["generation"]
    assert (generation or {}).get("status") == shown


def test_another_persons_document_does_not_exist(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    alex, blake, document = two["alex"], two["blake"], two["document"]
    _save(api, alex, document, CV, 1)
    _render(factory, queue, clock)
    for method, path in [
        ("GET", f"/api/documents/{document}"),
        ("POST", f"/api/documents/{document}/render"),
        ("GET", f"/api/documents/{document}/versions"),
        ("GET", f"/api/documents/{document}/versions/1"),
        ("GET", f"/api/documents/{document}/versions/1/pdf"),
        ("GET", f"/api/documents/{document}/versions/1/page1.png"),
        ("POST", f"/api/documents/{document}/versions/1/restore"),
        ("GET", f"/api/jobs/{two['posting']}/documents"),
    ]:
        assert api.request(method, path, token=blake).status_code == 404, path
    assert _save(api, blake, document, CV, 2).status_code == 404
    patched = api.request(
        "PATCH", f"/api/documents/{document}", token=blake, json={"language": "fr"}
    )
    assert patched.status_code == 404
    assert queue.jobs == []
    with factory() as db:
        found = db.execute(sa.select(Document).where(Document.id == document)).scalar_one()
    assert found.draft_revision == 2
    assert found.language.value == "en"


def test_a_stale_save_is_409_with_the_current_draft_and_a_save_without_revision_428(
    two: dict[str, Any], api: Api
) -> None:
    alex, document = two["alex"], two["document"]
    assert _save(api, alex, document, CV, 1).status_code == 200
    stale = _save(api, alex, document, {**CV, "headline": "Late"}, 1)
    assert stale.status_code == 409
    assert stale.json()["document"]["draft_revision"] == 2
    missing = api.request("PUT", f"/api/documents/{document}/draft", token=alex, json=CV)
    assert missing.status_code == 428
    invalid = _save(api, alex, document, {**CV, "headline": "x" * 5000}, 2)
    assert invalid.status_code == 422
    assert invalid.json()["detail"][0]["path"] == "headline"


def test_a_hand_draft_with_an_issue_is_saved_and_rendered_with_its_note(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    content = copy.deepcopy(CV)
    content["experience"][0]["bullets"][0] = "Cut the cloud bill by 87 percent in one quarter."
    saved = _save(api, two["alex"], two["document"], content, 1)
    assert saved.status_code == 200
    assert saved.json()["notes"], "the unsupported number is noted"
    _render(factory, queue, clock)
    assert (
        api.get(f"/api/documents/{two['document']}/versions/1/pdf", token=two["alex"]).status_code
        == 200
    )


def test_versions_carry_their_corrections_and_restore(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    alex, document = two["alex"], two["document"]
    content = copy.deepcopy(CV)
    content["experience"][0]["bullets"][0] += " 漢字"
    _save(api, alex, document, content, 1)
    _render(factory, queue, clock)
    version = api.get(f"/api/documents/{document}/versions/1", token=alex).json()
    assert version["unprintable"]
    assert version["unprintable"][0]["code"] == "not_printable"
    assert version["corrections_count"] >= 1
    assert version["unprintable_count"] >= 1
    _save(api, alex, document, {**CV, "headline": "Second"}, 2)
    _render(factory, queue, clock)
    restored = api.post(f"/api/documents/{document}/versions/1/restore", token=alex)
    assert restored.status_code == 200
    assert restored.json()["draft_revision"] == 4
    assert len(queue.jobs) == 1
    listed = api.get(f"/api/documents/{document}/versions", token=alex).json()
    assert [v["number"] for v in listed] == [2, 1]
    assert api.get(f"/api/documents/{document}/versions/9/pdf", token=alex).status_code == 404


def test_template_and_language_switches(
    two: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue, clock: Any
) -> None:
    alex, blake, document = two["alex"], two["blake"], two["document"]
    _save(api, alex, document, CV, 1)
    _render(factory, queue, clock)
    with factory() as db:
        (version,) = db.execute(
            sa.select(DocumentVersion).where(DocumentVersion.document_id == document)
        ).scalars()
        store.freeze(db, two["alex_id"], version.id, FreezeReason.marked_sent, clock())
        frozen_sha = version.pdf_sha256
        db.commit()
    unknown = api.request(
        "PATCH", f"/api/documents/{document}", token=alex, json={"template_slug": "nope"}
    )
    assert unknown.status_code == 422
    # A slug longer than the column takes is refused by the schema (the body limit test wants
    # every schema bounded); 64 characters still reach the template lookup.
    for slug, schema in (("a" * 65, True), ("a" * 64, False)):
        refused = api.request(
            "PATCH", f"/api/documents/{document}", token=alex, json={"template_slug": slug}
        )
        assert refused.status_code == 422
        assert (refused.json()["detail"] == unknown.json()["detail"]) is not schema
        assert ("at most 64 characters" in refused.json()["detail"]) is schema
    # Another person's own template: Blake's row, asked for by Alex.
    with factory() as db:
        blake_id = db.execute(
            sa.text("SELECT id FROM users WHERE email = :e"), {"e": BLAKE}
        ).scalar_one()
        db.execute(
            sa.text(
                "INSERT INTO document_user_templates (user_id, slug, name, manifest, cv_html, "
                "letter_html, css, font_families) VALUES "
                "(:u, 'upload-abcd1234', 'Mine', '{}', '', '', '', '{}')"
            ),
            {"u": blake_id},
        )
        db.commit()
    theirs = api.request(
        "PATCH", f"/api/documents/{document}", token=alex, json={"template_slug": "upload-abcd1234"}
    )
    assert theirs.status_code == 422
    switched = api.request(
        "PATCH", f"/api/documents/{document}", token=alex, json={"language": "fr"}
    )
    assert switched.status_code == 200
    assert switched.json()["language"] == "fr"
    assert switched.json()["latest"]["number"] == 2  # a new version after the frozen one
    _render(factory, queue, clock)
    with factory() as db:
        versions = list(
            db.execute(
                sa.select(DocumentVersion)
                .where(DocumentVersion.document_id == document)
                .order_by(DocumentVersion.number)
            ).scalars()
        )
    assert versions[0].pdf_sha256 == frozen_sha
    assert versions[0].frozen_at is not None
    assert versions[1].language.value == "fr"
    assert versions[1].pdf_sha256 is not None
    assert (
        api.request(
            "PATCH", f"/api/documents/{document}", token=blake, json={"template_slug": "band"}
        ).status_code
        == 404
    )


def test_templates_thumbnails_and_settings(two: dict[str, Any], api: Api) -> None:
    alex, blake = two["alex"], two["blake"]
    gallery = api.get("/api/document-templates", token=alex).json()["templates"]
    band = next(t for t in gallery if t["slug"] == "band")
    assert band["user"] is False
    assert set(band["name"]) == {"en", "fr"}
    thumbnail = api.get(band["thumbnails"]["cv"], token=blake)  # public data of the app
    assert thumbnail.status_code == 200
    assert thumbnail.content.startswith(b"\x89PNG")
    assert thumbnail.headers["cache-control"].startswith("public, max-age=")
    assert api.get("/api/document-templates/../../etc/thumbnail", token=alex).status_code == 404
    assert (
        api.get("/api/document-templates/upload-abcd1234/thumbnail", token=alex).status_code == 404
    )
    read = api.get("/api/documents/settings", token=alex)
    assert read.status_code == 200
    assert read.json() == {
        "no_dash_separators": False,
        "banned_phrases": [],
        "starter_phrases": False,
        "letter_words": 350,
        "starter_list": list(STARTER_PHRASES),
    }
    saved = api.request(
        "PUT",
        "/api/documents/settings",
        token=alex,
        json={"no_dash_separators": True, "banned_phrases": ["synergy"]},
    )
    assert saved.status_code == 200
    assert saved.json()["banned_phrases"] == ["synergy"]
    assert api.get("/api/documents/settings", token=blake).json()["no_dash_separators"] is False
    refused = api.request(
        "PUT", "/api/documents/settings", token=alex, json={"no_dash_separators": "yes"}
    )
    assert refused.status_code == 422


def test_the_render_queue_is_bounded_per_person(
    two: dict[str, Any],
    api: Api,
    factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    clock: Any,
) -> None:
    monkeypatch.setattr(render_job, "QUEUED_PER_USER", 1)
    second = _document(factory, two["alex_id"], _posting(factory, two["alex_id"]), clock)
    assert (
        api.post(f"/api/documents/{two['document']}/render", token=two["alex"]).status_code == 202
    )
    refused = api.post(f"/api/documents/{second}/render", token=two["alex"])
    assert refused.status_code == 429
    assert "waiting" in refused.json()["detail"]


@pytest.fixture
def full(
    two: dict[str, Any],
    api: Api,
    factory: sessionmaker[Session],
    queue: RecordingQueue,
    monkeypatch: pytest.MonkeyPatch,
    clock: Any,
) -> dict[str, Any]:
    """Alex's second document with a rendered version 1, and the queue full: a bound of one,
    and a render waiting on the first document."""
    second = _document(factory, two["alex_id"], _posting(factory, two["alex_id"]), clock)
    assert _save(api, two["alex"], second, CV, 1).status_code == 200
    _render(factory, queue, clock)
    monkeypatch.setattr(render_job, "QUEUED_PER_USER", 1)
    assert (
        api.post(f"/api/documents/{two['document']}/render", token=two["alex"]).status_code == 202
    )
    assert api.post(f"/api/documents/{second}/render", token=two["alex"]).status_code == 429
    return {**two, "second": second, "waiting": list(queue.jobs)}


def _deferred(factory: sessionmaker[Session], queue: RecordingQueue, full: dict[str, Any]) -> None:
    """The edit's render waits, not queued now: resend_queued sends it within a minute."""
    with factory() as db:
        state = db.execute(
            sa.select(Document.render_state).where(Document.id == full["second"])
        ).scalar_one()
    assert state.value == "queued"
    assert queue.jobs == full["waiting"]


def test_a_save_is_stored_when_the_render_queue_is_full(
    full: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue
) -> None:
    saved = _save(api, full["alex"], full["second"], {**CV, "headline": "Kept"}, 2)
    assert saved.status_code == 200, saved.text
    assert saved.json()["draft_revision"] == 3
    assert saved.json()["draft"]["headline"] == "Kept"
    _deferred(factory, queue, full)


def test_a_restore_is_stored_when_the_render_queue_is_full(
    full: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue
) -> None:
    restored = api.post(f"/api/documents/{full['second']}/versions/1/restore", token=full["alex"])
    assert restored.status_code == 200, restored.text
    assert restored.json()["draft_revision"] == 3
    assert restored.json()["draft_written_by"] == "restore"
    _deferred(factory, queue, full)


@pytest.mark.parametrize(
    "change", [{"template_slug": "photo-columns"}, {"language": "fr"}], ids=["template", "language"]
)
def test_a_switch_is_stored_when_the_render_queue_is_full(
    full: dict[str, Any],
    api: Api,
    factory: sessionmaker[Session],
    queue: RecordingQueue,
    change: dict[str, str],
) -> None:
    switched = api.request(
        "PATCH", f"/api/documents/{full['second']}", token=full["alex"], json=change
    )
    assert switched.status_code == 200, switched.text
    for key, value in change.items():
        assert switched.json()[key] == value
    _deferred(factory, queue, full)


def test_a_draft_body_over_its_class_is_413_and_one_at_the_class_is_saved(
    two: dict[str, Any], api: Api
) -> None:
    path = f"/api/documents/{two['document']}/draft"
    limit = limit_for("PUT", path)
    assert limit is not None
    assert content.RAW_MAX_BYTES < limit < DEFAULT_MAX_BYTES
    body = json.dumps(CV).encode()
    at_limit = body[:-1] + b" " * (limit - len(body)) + b"}"
    headers = {"If-Match": "1", "Content-Type": "application/json"}
    over = api.request("PUT", path, token=two["alex"], content=at_limit + b" ", headers=headers)
    assert over.status_code == 413, over.text
    assert over.json() == {"detail": TOO_LARGE}
    saved = api.request("PUT", path, token=two["alex"], content=at_limit, headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["draft_revision"] == 2


def test_a_patch_that_changes_nothing_asks_for_no_render(
    full: dict[str, Any], api: Api, factory: sessionmaker[Session], queue: RecordingQueue
) -> None:
    same = {"template_slug": "band", "language": "en"}
    for change in (same, {}):
        kept = api.request(
            "PATCH", f"/api/documents/{full['second']}", token=full["alex"], json=change
        )
        assert kept.status_code == 200, kept.text
        assert kept.json()["render"]["state"] == "idle"
        assert {key: kept.json()[key] for key in same} == same
    assert queue.jobs == full["waiting"]
    with factory() as db:
        count = db.execute(
            sa.select(sa.func.count())
            .select_from(DocumentVersion)
            .where(DocumentVersion.document_id == full["second"])
        ).scalar_one()
    assert count == 1


@pytest.mark.parametrize(
    ("parts", "suffix", "name"),
    [
        (("Søren Kierkegaard", "Lumen"), "CV", "Soren_Kierkegaard_Lumen_CV"),
        (("Łukasz Żółć", "Ørsted"), "CV", "Lukasz_Zolc_Orsted_CV"),
        (("Æsa Hæð", "Straße AG"), "Letter", "Aesa_Haed_Strasse_AG_Letter"),
        (("Þóra Ðorđević", "Œuvre"), "CV", "Thora_Dordevic_Oeuvre_CV"),
        (("Hélène Müller", "Café Crème"), "CV", "Helene_Muller_Cafe_Creme_CV"),
        (("Ana-María O'Neil", "R&D, Inc."), "CV", "Ana_Maria_O_Neil_R_D_Inc_CV"),
        (("İlkay Işık", "Ħamrun Ŧech"), "CV", "Ilkay_Isik_Hamrun_Tech_CV"),
        (("ﬁona", "①Two"), "CV", "fiona_1Two_CV"),
        (("漢字", "Лумен"), "CV", "CV"),
        (("", ""), "Letter", "Letter"),
        (("   ", "!!!"), "CV", "CV"),
        (("Alex Example", ""), "CV", "Alex_Example_CV"),
        (("Ａｌｅｘ　Ｅｘａｍｐｌｅ", ""), "CV", "Alex_Example_CV"),
        (("Nguyễn Văn An", "Đà Nẵng Co"), "CV", "Nguyen_Van_An_Da_Nang_Co_CV"),
        (("Ce\u0301line", "Zoe\u0308"), "CV", "Celine_Zoe_CV"),
        (("GROẞ", "MÆRSK"), "CV", "GROSS_MAERSK_CV"),
        (("Al\u200dex", "Lu\u00admen"), "CV", "Alex_Lumen_CV"),
        (("Alex 🚀", "Lumen\ufe0f"), "CV", "Alex_Lumen_CV"),
        (("Αλέξης", "Lumen"), "CV", "Lumen_CV"),
        (("Alex ٣", "Lumen ³"), "CV", "Alex_Lumen_3_CV"),
        (("Alex", "../../etc/passwd"), "CV", "Alex_etc_passwd_CV"),
        (('Alex"; x=1', "Lumen\r\nSet-Cookie"), "CV", "Alex_x_1_Lumen_Set_Cookie_CV"),
        (("Bjørn Øster", "Fjærland"), "Letter", "Bjorn_Oster_Fjaerland_Letter"),
        (("Paweł Wałęsa", ""), "CV", "Pawel_Walesa_CV"),
        (("Ŋuolja Áilu", "ŊUOLJA"), "CV", "Nguolja_Ailu_NGUOLJA_CV"),
        (("Leŋŋa", ""), "Letter", "Lengnga_Letter"),
        (("Əliyev Rəşad", "ƏLİ"), "CV", "Eliyev_Resad_ELI_CV"),
        (("Ǝmeka", "ǝ"), "CV", "Emeka_e_CV"),
        (("Ɗanjuma Ɓello", "Ƙano Ƴola"), "CV", "Danjuma_Bello_Kano_Yola_CV"),
        (("Ɛfua Ɔsei", "Ɣeƒe"), "CV", "Efua_Osei_Gefe_CV"),
        (("Ɖoe ɖa", "Ʋɔ"), "CV", "Doe_da_Vo_CV"),
        (("ǅuro", "Ǿresund"), "CV", "Dzuro_Oresund_CV"),
        (("ʃʒʔ Alex", ""), "CV", "Alex_CV"),
        (("Ǽsa", "ǽble"), "CV", "Aesa_aeble_CV"),
        (("Ǣrin", "ǣsc"), "CV", "Aerin_aesc_CV"),
        (("ǼSA", "LǢR"), "CV", "AESA_LAER_CV"),
        (("Æ\u0301sa", "æ\u0304"), "CV", "Aesa_ae_CV"),
        (("Ǿle", "ǿre"), "CV", "Ole_ore_CV"),
        (("Ʉkpo", "ʉwa"), "CV", "Ukpo_uwa_CV"),
        (("ȷan", "ɟo ʄa"), "CV", "jan_jo_ja_CV"),
        (("ĸaalaaq", ""), "CV", "qaalaaq_CV"),
        (("ŊGUYEN", "Ŋuyen"), "CV", "NGGUYEN_Nguyen_CV"),
        (("Ŋ-GUYEN", "Ŋ1"), "CV", "Ng_GUYEN_Ng1_CV"),
        (("ÞÓRA", "ÞO"), "CV", "THORA_THO_CV"),
        (("ÐÓRA", "ĐORĐE"), "CV", "DORA_DORDE_CV"),
        (("STRAßE", "GROß"), "CV", "STRASSE_GROSS_CV"),
        (("Aß", "ß"), "CV", "Ass_ss_CV"),
        (("ÆØ", "Æ"), "CV", "AEO_Ae_CV"),
        (("MÆRSK A/S", "Mærsk"), "CV", "MAERSK_A_S_Maersk_CV"),
        (("ŒUVRE", "œuvre"), "CV", "OEUVRE_oeuvre_CV"),
        (("LEŊŊA", "leŋŋa"), "CV", "LENGNGA_lengnga_CV"),
        (("İSTANBUL", "IŞIK ıŞIK"), "CV", "ISTANBUL_ISIK_iSIK_CV"),
        (("Ʒa Ƿynn", "ɐ"), "CV", "a_ynn_CV"),
    ],
)
def test_the_file_name_spells_letters_in_ascii(
    parts: tuple[str, str], suffix: str, name: str
) -> None:
    assert ascii_name(*parts, suffix=suffix) == name


@pytest.mark.parametrize("char", [chr(code) for code in range(0xC0, 0x180) if chr(code).isalpha()])
def test_every_letter_of_latin_1_and_latin_extended_a_is_spelled(char: str) -> None:
    name = ascii_name(char)
    assert name.isascii()
    assert name.isalpha()
    assert name[0].isupper() == char.isupper()


@pytest.mark.parametrize("suffix", ["CV", "Letter"])
@pytest.mark.parametrize(
    "parts",
    [
        ("A" * 300, "Lumen"),
        ("Alex", "B" * 300),
        ("Ø" * 200, "Æ" * 200),
        ("a " * 200, ""),
        ("Ŋ" * 200, "ß" * 200),
        ("Ǽ" * 300, ""),
    ],
)
def test_the_cut_at_the_name_limit_keeps_the_suffix(parts: tuple[str, str], suffix: str) -> None:
    name = ascii_name(*parts, suffix=suffix)
    assert len(name) <= NAME_MAX
    assert name.endswith(f"_{suffix}")
    assert "__" not in name
