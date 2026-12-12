"""/api/jobs: the caller's job list with its counts and fit histogram, one job in detail, a file
download, and the import of a jobs document.

Every route needs a session (the app-wide default deny) and acts on the caller's rows only: the
user id comes from `current_user`, never from the request, and another user's job or file
answers the same 404 as one that does not exist.

GET /api/jobs, query parameters (all optional, any combination):
- status, type: repeat the parameter for several values (`?status=found&status=applied`); an
  unknown value is a 422.
- company: case-insensitive substring of the company.
- q: full text over company, title, location and notes, in web search syntax (words are ANDed,
  "quoted phrase", `or`, `-word`). Postgres 'simple' configuration: case is ignored, accents
  are not ("developpeur" does not find "développeur"), words are matched whole (no stemming,
  no prefix: "engineer" does not find "engineering").
- fit_min, fit_max: 0 to 100, inclusive; either one leaves out unscored rows. fit_min above
  fit_max is a 422.
- found_from, found_to: ISO dates, inclusive; from after to is a 422.
- place (repeated, at most 20, each with a letter or a digit, 100 characters at most): the
  location holds one of them as whole words, case and accents aside ("reunion" finds "Saint-Denis,
  La Réunion", "Paris" does not find "Parisot").
- work_mode (repeated): remote, hybrid, office, not_stated (no stated work mode).
- source (repeated, at most 20): one of the names the posting's source holds, or the part of one
  before ":" ("linkedin" finds "linkedin:data/Paris"); a posting found on two websites has both.
- published_within (days, 0 to 3650, from the app's today) and published_from (ISO date): the
  posting's published date is on or after the later of the two; published_undated=true keeps
  the postings without a date as well.
- pay: stated or not_stated; pay_min with pay_period (year, month, day, hour), together or not
  at all: the pay stated per that period whose top reaches pay_min (the currency is not compared).
- application (repeated): none, under_way, waiting (for the person), sent, failed, as the
  posting's newest application reads (app/apply/list_filter.py).
- sweep: a sweep's id, the postings it added.
- sort: found_on (default: newest found first), fit (best first, unscored last), company (A to
  Z), status (pipeline order), updated (last changed first), published (newest published first,
  undated last), pay (yearly, monthly, daily then hourly pays, highest first, unstated last).
  Ties are broken by fit or the found date, then id.
- limit: 1 to 200 (default 50); cursor: the next_cursor of the previous page, with the same
  sort (a cursor of another sort, or a damaged one, is a 422).
The answer holds the page, next_cursor, total (rows matching every filter), counts_by_status
(every filter but status, so tabs can show their counts) and fit_histogram (every filter).

GET /api/jobs/places: the same filters (not sort, limit, cursor); the filtered rows grouped by
the places their location names, for the map, with the locations no place matches (places.py).

GET /api/jobs/facets: the same filters; the places (the parts of the locations between commas and
brackets) and the websites (the source names before ":") of the filtered rows, each over every
filter but its own, with their counts, most first, FACETS_MAX of each.

GET /api/jobs/{id}/files/{file_id}: the bytes with their stored type, `inline` for a PDF (the
browser shows it) and `attachment` for anything else, `X-Content-Type-Options: nosniff`,
`Cache-Control: private, no-cache` and a strong ETag (the SHA-256), 304 on If-None-Match.

POST /api/jobs/{id}/check: "Check now", the posting's own address asked now (liveness_check.py,
SPEC-jobs "Liveness"); the job as the check left it, closed when its page says so.

GET /api/jobs/rescore/status: the rescore that follows a change of the skills section
(app/jobs/rescore.py): idle, waiting or running, the revision asked for and the one done, and
the counts of the last one.

POST /api/jobs/import: the import document as the JSON body, IMPORT_HTTP_MAX_BYTES (10 MiB, as
Caddy) at most, 413 above. Larger imports (Harald's ~18 MB) go through the CLI inside the api
container: `./deploy.sh jobs import <email>`.
"""

import re
import secrets
import time
import uuid
from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_session, read_snapshot
from app.identity import deps
from app.identity.models import User
from app.identity.schemas import ErrorOut
from app.jobs import (
    languages,
    liveness_check,
    match,
    notices,
    places,
    scoring,
    service,
    work_permit,
)
from app.jobs import rescore as auto_rescore
from app.jobs import undo as undo_tokens
from app.jobs.importer import kind
from app.jobs.models import PAY_MAX, ContractType, Job, JobFile, JobStatus, PayPeriod
from app.jobs.schemas import (
    IMPORT_HTTP_MAX_BYTES,
    BulkIn,
    BulkItemOut,
    BulkOut,
    DocumentError,
    DuplicateOut,
    EventOut,
    FacetOut,
    FacetsOut,
    FileOut,
    FitBucket,
    FitHistogram,
    ImportSummaryOut,
    JobCreateIn,
    JobDetail,
    JobListItem,
    JobListPage,
    JobPatchIn,
    JobsImportDocument,
    JobTextIn,
    MatchOut,
    MissingOut,
    RescoreIn,
    RescoreOut,
    RescoreOutcomeOut,
    RescoreStatusOut,
    StaleOut,
    UndoIn,
    UndoOut,
    parse_document,
)
from app.jobs.service import (
    ApplicationChoice,
    InvalidCursorError,
    JobFilters,
    JobSort,
    PayChoice,
    WorkModeChoice,
)

NO_STORE = {"Cache-Control": "no-store"}
FILE_CACHE = "private, no-cache"
LIST_LIMIT_MAX = 200
EVENTS_IN_DETAIL = 50
Q_MAX = 200
VALUES_MAX = 20  # values of a repeated place or source
PUBLISHED_WITHIN_MAX = 3650
NOT_FOUND = "Job not found."
FILE_NOT_FOUND = "File not found."
TOO_LARGE = (
    "The import file is larger than 10 MiB. Import it with the CLI instead "
    "(./deploy.sh jobs import <email>)."
)


def _no_store(response: Response) -> None:
    """Job data is private: no browser or proxy keeps a copy."""
    response.headers.update(NO_STORE)


router = APIRouter(prefix="/api/jobs", tags=["jobs"])

Db = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(deps.current_user)]

_401 = {401: {"model": ErrorOut, "description": "Not signed in"}}
_404 = {404: {"model": ErrorOut, "description": "No such job (or not yours)"}}
_422 = {422: {"model": ErrorOut, "description": "Invalid parameters"}}


def _invalid(field: str, message: str) -> RequestValidationError:
    """A 422 formatted by the app's handler like every other one: `field: message`."""
    return RequestValidationError(
        [{"type": "value_error", "loc": ("query", field), "msg": message}]
    )


# JobListItem's fields that are no Job column
_COMPUTED = frozenset(
    {
        "file_count",
        "languages_missing",
        "page_given_up",
        "page_walled",
        "page_elsewhere",
        "match_career",
        "match_culture",
        "blend",
    }
)


def _item(
    job: Job,
    file_count: int,
    spoken: tuple[languages.Spoken, ...],
    given_up: dict[uuid.UUID, str] | None = None,
) -> JobListItem:
    data = {name: getattr(job, name) for name in JobListItem.model_fields if name not in _COMPUTED}
    missing = languages.missing(job.languages, spoken)
    reason = (given_up or {}).get(job.id)
    read = match.reading(job.match)
    career, culture = (read.career, read.culture) if read else (None, None)
    return JobListItem(
        **data,
        match_career=career,
        match_culture=culture,
        blend=scoring.blend(job.fit, career, culture),
        file_count=file_count,
        languages_missing=missing,
        page_given_up=reason is not None,
        page_walled=reason == "walled",
        page_elsewhere=job.list_url is not None and service.page_elsewhere(job.url, job.source),
    )


def _given_up(db: Session, user: User, jobs: list[Job]) -> dict[uuid.UUID, str]:
    """Jobs J36: of these postings seen only in a list, those whose page the app no longer
    tries to read, with the reason of the latest failed reading."""
    return service.pages_given_up(db, user.id, [job.id for job in jobs if job.list_url])


def _filters(
    request: Request,
    status_: Annotated[list[JobStatus] | None, Query(alias="status")] = None,
    type_: Annotated[list[ContractType] | None, Query(alias="type")] = None,
    company: Annotated[str | None, Query(max_length=Q_MAX)] = None,
    q: Annotated[str | None, Query(max_length=Q_MAX)] = None,
    fit_min: Annotated[int | None, Query(ge=0, le=100)] = None,
    fit_max: Annotated[int | None, Query(ge=0, le=100)] = None,
    found_from: date | None = None,
    found_to: date | None = None,
    place: Annotated[list[str] | None, Query(max_length=VALUES_MAX)] = None,
    work_mode: Annotated[list[WorkModeChoice] | None, Query()] = None,
    source: Annotated[list[str] | None, Query(max_length=VALUES_MAX)] = None,
    published_within: Annotated[int | None, Query(ge=0, le=PUBLISHED_WITHIN_MAX)] = None,
    published_from: date | None = None,
    published_undated: bool = False,
    pay: PayChoice | None = None,
    pay_min: Annotated[int | None, Query(ge=1, le=PAY_MAX)] = None,
    pay_period: PayPeriod | None = None,
    application: Annotated[list[ApplicationChoice] | None, Query()] = None,
    sweep: uuid.UUID | None = None,
    search: uuid.UUID | service.MainSearch | None = None,
    criteria: service.CriteriaChoice = service.CriteriaChoice.all,
    listing: service.ListingChoice = service.ListingChoice.all,
) -> JobFilters:
    """The list filters of the query, shared by GET /api/jobs, /places and /facets."""
    if fit_min is not None and fit_max is not None and fit_min > fit_max:
        raise _invalid("fit_min", "fit_min must not be above fit_max")
    if found_from is not None and found_to is not None and found_from > found_to:
        raise _invalid("found_from", "found_from must not be after found_to")
    for value in place or ():
        if len(value) > service.PLACE_CHARS or not any(c.isalnum() for c in value):
            raise _invalid("place", "a place needs a letter or a digit, 100 characters at most")
    if any(len(value) > Q_MAX or not value.strip() for value in source or ()):
        raise _invalid("source", "a source is 1 to 200 characters")
    if (pay_min is None) != (pay_period is None):
        raise _invalid("pay_min", "pay_min and pay_period go together")
    if pay is PayChoice.not_stated and pay_min is not None:
        raise _invalid("pay", "pay=not_stated cannot have a pay_min")
    bounds = [b for b in (published_from,) if b is not None]
    if published_within is not None:
        bounds.append(_today(request) - timedelta(days=published_within))
    return JobFilters(
        statuses=tuple(dict.fromkeys(status_ or ())),
        contract_types=tuple(dict.fromkeys(type_ or ())),
        company=company,
        q=q,
        fit_min=fit_min,
        fit_max=fit_max,
        found_from=found_from,
        found_to=found_to,
        places=tuple(dict.fromkeys(place or ())),
        work_modes=tuple(dict.fromkeys(work_mode or ())),
        sources=tuple(dict.fromkeys(source or ())),
        published_from=max(bounds) if bounds else None,
        published_undated=published_undated,
        pay=pay,
        pay_min=pay_min,
        pay_period=pay_period,
        applications=tuple(dict.fromkeys(application or ())),
        sweep=sweep,
        search=search,
        criteria=criteria,
        listing=listing,
    )


Filters = Annotated[JobFilters, Depends(_filters)]


@router.get(
    "", response_model=JobListPage, responses={**_401, **_422}, dependencies=[Depends(_no_store)]
)
def list_jobs(
    user: CurrentUser,
    db: Db,
    filters: Filters,
    sort: JobSort = JobSort.found_on,
    limit: Annotated[int, Query(ge=1, le=LIST_LIMIT_MAX)] = 50,
    cursor: Annotated[str | None, Query(max_length=1000)] = None,
) -> JobListPage:
    """One page of the caller's jobs, with the counts and the histogram of the filtered set."""
    read_snapshot(db)  # the page, the counts and the histogram are one moment of the table
    try:
        page = service.list_page(db, user.id, filters, sort, limit, cursor)
    except InvalidCursorError as exc:
        raise _invalid("cursor", str(exc)) from None
    counts = service.status_counts(db, user.id, filters)
    buckets, unscored = service.fit_histogram(db, user.id, filters)
    spoken = languages.spoken_of(db, user.id)
    selected = filters.statuses or tuple(JobStatus)
    given_up = _given_up(db, user, [job for job, _ in page.rows])
    return JobListPage(
        items=[_item(job, files, spoken, given_up) for job, files in page.rows],
        next_cursor=page.next_cursor,
        total=sum(counts[s] for s in selected),
        counts_by_status=counts,
        fit_histogram=FitHistogram(
            buckets=[
                FitBucket(low=i * 10, high=100 if i == len(buckets) - 1 else i * 10 + 9, count=n)
                for i, n in enumerate(buckets)
            ],
            unscored=unscored,
        ),
    )


@router.get(
    "/places",
    response_model=places.PlacesOut,
    responses={**_401, **_422},
    dependencies=[Depends(_no_store)],
)
def jobs_places(user: CurrentUser, db: Db, filters: Filters) -> places.PlacesOut:
    """The caller's jobs under the list filters, grouped by place for the map (see places.py)."""
    return places.places_map(db, user.id, filters)


@router.get(
    "/facets",
    response_model=FacetsOut,
    responses={**_401, **_422},
    dependencies=[Depends(_no_store)],
)
def jobs_facets(user: CurrentUser, db: Db, filters: Filters) -> FacetsOut:
    """The places and the websites of the caller's filtered jobs, for the Filters panel."""
    read_snapshot(db)
    found_places, websites = service.facets(db, user.id, filters)
    return FacetsOut(
        places=[FacetOut(value=f.value, count=f.count) for f in found_places],
        sources=[FacetOut(value=f.value, count=f.count) for f in websites],
    )


async def _import_body(request: Request) -> bytes:
    """The body, refused with 413 as soon as it is known to exceed the limit: from
    Content-Length when declared, else while it streams in (nothing larger is buffered)."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > IMPORT_HTTP_MAX_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=TOO_LARGE)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > IMPORT_HTTP_MAX_BYTES:
            raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=TOO_LARGE)
        chunks.append(chunk)
    return b"".join(chunks)


def _validation_error(exc: ValidationError) -> RequestValidationError:
    errors = []
    for error in exc.errors(include_input=False, include_url=False):
        message = str(error.get("msg", "invalid value")).removeprefix("Value error, ")
        errors.append({**error, "loc": ("body", *error.get("loc", ())), "msg": message})
    return RequestValidationError(errors)


@router.post(
    "/import",
    response_model=ImportSummaryOut,
    responses={
        **_401,
        413: {"model": ErrorOut, "description": "The document is larger than 10 MiB"},
        **_422,
    },
    dependencies=[Depends(_no_store)],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": JobsImportDocument.model_json_schema()}},
        }
    },
)
def import_jobs(
    raw: Annotated[bytes, Depends(_import_body)], user: CurrentUser, request: Request, db: Db
) -> ImportSummaryOut:
    """Load a jobs import document into the caller's jobs (idempotent, see service.import_jobs),
    in one transaction."""
    try:
        document = parse_document(raw, IMPORT_HTTP_MAX_BYTES)
    except DocumentError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None
    except ValidationError as exc:
        raise _validation_error(exc) from None
    summary = service.import_jobs(db, user.id, document.jobs, deps.clock(request))
    db.commit()
    return ImportSummaryOut(
        created=summary.created,
        updated=summary.updated,
        unchanged=summary.unchanged,
        skipped=summary.skipped,
        files_added=summary.files_added,
        files_replaced=summary.files_replaced,
        files_unchanged=summary.files_unchanged,
        files_kept=summary.files_kept,
        fits_manual=summary.fits_manual,
        fits_checked=summary.fits_checked,
        warnings=[*document.warnings, *summary.warnings],
    )


@router.get(
    "/{job_id}",
    response_model=JobDetail,
    responses={**_401, **_404},
    dependencies=[Depends(_no_store)],
)
def read_job(job_id: str, user: CurrentUser, request: Request, db: Db) -> JobDetail:
    """One of the caller's jobs: every field, the posting text, the files (without their bytes),
    the newest events and what to know before the click."""
    read_snapshot(db)  # the events and their count are one moment, with the job
    return _detail(db, user, _job_or_404(db, user, job_id), _today(request))


def _today(request: Request) -> date:
    return notices.today_of(deps.clock(request))


def _detail(db: Session, user: User, job: Job, today: date) -> JobDetail:
    files = service.list_files(db, user.id, job.id)
    events, events_total = service.recent_events(db, user.id, job.id, EVENTS_IN_DETAIL)
    item = _item(job, len(files), languages.spoken_of(db, user.id), _given_up(db, user, [job]))
    return JobDetail(
        **item.model_dump(),
        posting_text=job.posting_text,
        legacy=job.legacy,
        files=[FileOut.model_validate(f) for f in files],
        events=[EventOut.model_validate(e) for e in events],
        events_total=events_total,
        notices=notices.notices_of(db, user.id, [job], today)[job.id],
        match=_match_of(db, user.id, job),
    )


def _match_of(db: Session, user_id: uuid.UUID, job: Job) -> MatchOut | None:
    """The reading, the right to work the posting requires and the person lacks first among its
    gaps (jobs J47, work_permit.py)."""
    read = match.reading(job.match)
    if read is None:
        return None
    current = match.is_current(read, job.posting_text)
    out = MatchOut(**read.model_dump(exclude={"text", "permit"}), current=current)
    found = work_permit.of_job(job, notices.person_of(db, user_id))
    if found is not None:
        out.gaps = [found.line, *out.gaps]
    return out


@router.post(
    "/{job_id}/check",
    response_model=JobDetail,
    responses={**_401, **_404},
    dependencies=[Depends(_no_store)],
)
def check_job(job_id: str, user: CurrentUser, request: Request, db: Db) -> JobDetail:
    """Is the posting still open: its own address asked now (SPEC-jobs, "Liveness"). The job as
    the check left it: closed when its page says so, else with what the check found."""
    target = _uuid_or_404(job_id, NOT_FOUND)
    if liveness_check.check_now(request, user.id, target) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return _detail(db, user, _job_or_404(db, user, job_id), _today(request))


_UUID = re.compile(r"^[0-9a-fA-F]{8}-?([0-9a-fA-F]{4}-?){3}[0-9a-fA-F]{12}$")


def _uuid_or_404(value: str, detail: str) -> uuid.UUID:
    """A path id that is not a UUID names nothing: 404, as a missing row."""
    if not _UUID.match(value):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)
    return uuid.UUID(value)


def _job_or_404(db: Session, user: User, job_id: str) -> Job:
    job = service.get_job(db, user.id, _uuid_or_404(job_id, NOT_FOUND))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return job


def _matches(if_none_match: str | None, etag: str) -> bool:
    """RFC 9110 weak comparison of If-None-Match with the current ETag (`*` matches any)."""
    if if_none_match is None:
        return False
    return any(
        tag.strip() == "*" or tag.strip().removeprefix("W/") == etag
        for tag in if_none_match.split(",")
    )


def _disposition(file: JobFile, job: Job) -> str:
    kind = "inline" if file.mime == "application/pdf" else "attachment"
    return f'{kind}; filename="{job.slug}-{file.name}"'


@router.get(
    "/{job_id}/files/{file_id}",
    responses={
        **_401,
        200: {"content": {"application/pdf": {}, "application/json": {}}, "description": "File"},
        304: {"description": "If-None-Match matches the file"},
        404: {"model": ErrorOut, "description": "No such job or file (or not yours)"},
    },
    response_class=Response,
)
def download_file(job_id: str, file_id: str, user: CurrentUser, request: Request, db: Db) -> Any:
    """The file's bytes with its stored type."""
    job = _job_or_404(db, user, job_id)
    file = service.get_file(db, user.id, job.id, _uuid_or_404(file_id, FILE_NOT_FOUND))
    if file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=FILE_NOT_FOUND)
    etag = f'"{bytes(file.sha256).hex()}"'
    headers = {
        "Cache-Control": FILE_CACHE,
        "ETag": etag,
        "X-Content-Type-Options": "nosniff",
    }
    if _matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    media_type = file.mime
    if media_type.startswith("text/") or media_type == "application/json":
        media_type = f"{media_type}; charset=utf-8"
    return Response(
        content=bytes(file.content),
        media_type=media_type,
        headers={**headers, "Content-Disposition": _disposition(file, job)},
    )


# --- J4: add, edit, bulk, undo, rescore ---------------------------------------------------------

RESCORE_BATCH = 100
RESCORE_MAX_ROWS = 2_000  # per call; the client calls again with `after` for the rest
RESCORE_BUDGET_S = 20.0  # per call, checked between batches
NO_SKILLS = "Your profile has no skills to score with yet. Add them in Profile, then rescore."
DUPLICATE = "This posting is already in your list."
STALE = "This job changed since you loaded it. Reload it and try again."
_409 = {
    409: {
        "model": DuplicateOut,
        "description": "Duplicate posting, stale version, or the job is being changed",
    }
}


def _duplicate(job: Job) -> JSONResponse:
    body = DuplicateOut(detail=DUPLICATE, existing_id=job.id, existing_slug=job.slug)
    return JSONResponse(status_code=409, content=body.model_dump(mode="json"), headers=NO_STORE)


def _missing(missing: list[uuid.UUID]) -> JSONResponse:
    shown = ", ".join(str(m) for m in missing[:5])
    more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
    noun = "job was" if len(missing) == 1 else "jobs were"
    body = MissingOut(detail=f"{len(missing)} {noun} not found: {shown}{more}.", missing=missing)
    return JSONResponse(status_code=404, content=body.model_dump(mode="json"), headers=NO_STORE)


def _undo_key(request: Request) -> bytes:
    """The undo signing key, from SECRET_KEY (required in production). Without one (development
    and tests) a random key of this process: its tokens die with it, which is harmless."""
    settings = request.app.state.settings
    if settings.secret_key is not None and settings.secret_key.get_secret_value():
        return undo_tokens.derive_key(settings.secret_key.get_secret_value().encode())
    state = request.app.state
    if not hasattr(state, "undo_secret"):
        state.undo_secret = secrets.token_bytes(32)
    return undo_tokens.derive_key(state.undo_secret)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=JobDetail,
    responses={**_401, **_409, **_422},
    dependencies=[Depends(_no_store)],
)
def add_job(body: JobCreateIn, user: CurrentUser, request: Request, db: Db) -> Any:
    """Add a posting by hand. Scored at once when it has a posting text and the profile has
    skills. 409 with the existing job when it is already in the list (same URL, tracking
    parameters and scheme aside, or same company, title and location)."""
    now = deps.clock(request)
    new = service.NewJob(
        company=body.company,
        title=body.title,
        location=body.location,
        url=body.url,
        contract_type=body.contract_type or kind(body.title, body.location, body.url or ""),
        source="manual",
        posting_text=body.posting_text,
    )
    try:
        job, _ = service.add_manual_job(db, user.id, new, now)
        db.commit()
    except service.DuplicateJobError as exc:
        db.rollback()
        return _duplicate(exc.job)
    except IntegrityError:
        # The same posting added at the same moment by another request: report that one.
        db.rollback()
        existing = service.find_duplicate(
            db, user.id, company=new.company, title=new.title, location=new.location, url=new.url
        )
        if existing is None:
            raise
        return _duplicate(existing)
    return _detail(db, user, job, _today(request))


@router.patch(
    "/{job_id}",
    response_model=JobDetail,
    responses={**_401, **_404, **_409, **_422},
    dependencies=[Depends(_no_store)],
)
def edit_job(job_id: str, body: JobPatchIn, user: CurrentUser, request: Request, db: Db) -> Any:
    """Change a job's status, notes, fit (a number sets it by hand, null goes back to the
    computed one) or details. Each change is recorded as an event with its before and after.
    With `updated_at`, the edit applies only to that version of the job (409 otherwise)."""
    target = _uuid_or_404(job_id, NOT_FOUND)
    job = service.lock_job(db, user.id, target)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    sent = body.model_fields_set
    fields = {name: getattr(body, name) for name in service.EDITABLE_FIELDS if name in sent}
    if "pay" in sent:
        pay = body.pay
        values = (pay.min, pay.max, pay.currency, pay.period) if pay else (None,) * 4
        fields.update(zip(service.PAY_FIELDS, values, strict=True))
    changes = service.JobChanges(
        fields=fields,
        status=body.status,
        notes=body.notes,
        set_fit="fit" in sent,
        fit=body.fit,
    )
    try:
        service.edit_job(
            db,
            job,
            changes,
            deps.clock(request),
            expected_updated_at=body.updated_at,
            skills=lambda: service.user_skills(db, user.id),
        )
        db.commit()
    except service.StaleJobError as exc:
        current = exc.job.updated_at
        db.rollback()
        content = StaleOut(detail=STALE, updated_at=current).model_dump(mode="json")
        return JSONResponse(status_code=409, content=content, headers=NO_STORE)
    except service.DuplicateJobError as exc:
        existing = exc.job
        db.rollback()
        return _duplicate(existing)
    except service.NothingToComputeError as exc:
        db.rollback()
        raise _invalid("fit", exc.reason) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE) from None
    return _detail(db, user, job, _today(request))


SEARCH_UNREADABLE = (
    "Your search settings could not be read: open Settings, Search and save them again."
)


@router.put(
    "/{job_id}/text",
    response_model=JobDetail,
    responses={
        **_401,
        **_404,
        409: {"model": ErrorOut, "description": "Its page was read, or its search is unreadable"},
        **_422,
    },
    dependencies=[Depends(_no_store)],
)
def set_text(job_id: str, body: JobTextIn, user: CurrentUser, request: Request, db: Db) -> Any:
    """Jobs J31b: the text the person pasted for a posting seen only in a list replaces its
    card's, as a later search's read of its page does (`service.set_listed_text`): scored again,
    read again by the posting reader, the never apply rules and the unwanted titles and places
    met, the mention removed. 409 with `code` `page_read` when it is no longer seen in a list,
    `search_unreadable` when its search no longer reads; 422 `text_too_short` for a text too
    short to be a posting's."""
    target = _uuid_or_404(job_id, NOT_FOUND)
    try:
        job = service.set_listed_text(db, user.id, target, body.text, deps.clock(request))
    except service.TextRefusedError as exc:
        db.rollback()
        content = {"detail": exc.detail, "code": exc.code}
        return JSONResponse(status_code=exc.status, content=content, headers=NO_STORE)
    except service.SearchUnreadableError:
        db.rollback()
        content = {"detail": SEARCH_UNREADABLE, "code": "search_unreadable"}
        return JSONResponse(status_code=409, content=content, headers=NO_STORE)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    db.commit()
    return _detail(db, user, job, _today(request))


@router.post(
    "/bulk",
    response_model=BulkOut,
    responses={
        **_401,
        404: {"model": MissingOut, "description": "Ids not found"},
        409: {"model": ErrorOut, "description": "A job is being changed"},
        **_422,
    },
    dependencies=[Depends(_no_store)],
)
def bulk(body: BulkIn, user: CurrentUser, request: Request, db: Db) -> Any:
    """Set the status of and/or append a note to up to 500 jobs, in one transaction: when one
    id is not the caller's, nothing changes and the 404 lists the missing ids. A status change
    returns an undo token, valid for 10 minutes."""
    now = deps.clock(request)
    try:
        outcome = service.bulk_update(
            db, user.id, body.ids, now, status=body.set_.status, notes_append=body.set_.notes_append
        )
    except service.MissingJobsError as exc:
        db.rollback()
        return _missing(exc.missing)
    token = (
        undo_tokens.sign(_undo_key(request), user.id, outcome.undo, now) if outcome.undo else None
    )
    results = [
        BulkItemOut(
            id=r.job.id, changed=r.changed, status=r.job.status, previous_status=r.previous_status
        )
        for r in outcome.results
    ]
    db.commit()
    changed = sum(r.changed for r in results)
    return BulkOut(
        results=results,
        changed=changed,
        unchanged=len(results) - changed,
        undo_token=token,
        undo_expires_at=undo_tokens.expires_at(now) if token else None,
    )


@router.post(
    "/bulk/undo",
    response_model=UndoOut,
    responses={
        **_401,
        400: {"model": ErrorOut, "description": "Invalid token"},
        409: {"model": ErrorOut, "description": "Nothing left to undo, or a job is being changed"},
        410: {"model": ErrorOut, "description": "The undo window has passed"},
    },
    dependencies=[Depends(_no_store)],
)
def bulk_undo(body: UndoIn, user: CurrentUser, request: Request, db: Db) -> UndoOut:
    """Put back the statuses a bulk change replaced, for the jobs not changed since. A token
    works once."""
    now = deps.clock(request)
    try:
        previous = undo_tokens.verify(_undo_key(request), body.token, user.id, now)
    except undo_tokens.ExpiredTokenError:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This undo has expired: an undo is possible for 10 minutes.",
        ) from None
    except undo_tokens.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="This undo token is not valid."
        ) from None
    outcome = service.undo_bulk(db, user.id, previous, now)
    if not outcome.restored:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Nothing to undo: these jobs were already restored or changed since.",
        )
    db.commit()
    return UndoOut(restored=outcome.restored, skipped=outcome.skipped)


@router.post(
    "/rescore",
    response_model=RescoreOut,
    responses={
        **_401,
        404: {"model": MissingOut, "description": "Ids not found"},
        409: {"model": ErrorOut, "description": "The profile has no skills"},
        **_422,
    },
    dependencies=[Depends(_no_store)],
)
def rescore(body: RescoreIn, user: CurrentUser, request: Request, db: Db) -> Any:
    """Score the caller's jobs again against the profile's skills: all of them, or `ids`. A fit
    set by hand is kept unless `overwrite_manual`. Runs in batches of 100, each committed, and
    stops after 2,000 jobs or 20 seconds: `remaining` and `next_after` say where to resume. A job
    another transaction holds is not waited for: it counts in `skipped_busy`."""
    skills = service.user_skills(db, user.id)
    if skills is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NO_SKILLS)
    ids = list(dict.fromkeys(body.ids)) if body.ids is not None else None
    if ids is not None:
        missing = service.missing_ids(db, user.id, ids)
        if missing:
            return _missing(missing)
    now = deps.clock(request)
    outcome = service.RescoreOutcome()
    started = time.monotonic()
    after = body.after
    looked = 0
    while looked < RESCORE_MAX_ROWS:
        count = service.rescore_batch(
            db,
            user.id,
            skills,
            now,
            ids=ids,
            after=after,
            limit=min(RESCORE_BATCH, RESCORE_MAX_ROWS - looked),
            overwrite_manual=body.overwrite_manual,
            outcome=outcome,
        )
        db.commit()
        looked += count
        after = outcome.last_id
        if count == 0 or time.monotonic() - started > RESCORE_BUDGET_S:
            break
    remaining = service.count_after(db, user.id, ids, after) if after is not None else 0
    if after is None and looked == 0:
        remaining = 0
    return RescoreOut(
        scored=outcome.scored,
        changed=outcome.changed,
        unchanged=outcome.unchanged,
        skipped_manual=outcome.skipped_manual,
        skipped_no_text=outcome.skipped_no_text,
        skipped_busy=outcome.skipped_busy,
        remaining=remaining,
        next_after=after if remaining else None,
    )


@router.get(
    "/rescore/status",
    response_model=RescoreStatusOut,
    responses={**_401},
    dependencies=[Depends(_no_store)],
)
def rescore_status(user: CurrentUser, db: Db) -> RescoreStatusOut:
    """Where the rescore of the caller's last skills change stands (module docstring)."""
    found = auto_rescore.status(db, user.id)
    return RescoreStatusOut(
        state=found.state,  # type: ignore[arg-type]
        wanted_revision=found.wanted_revision,
        done_revision=found.done_revision,
        finished_at=found.finished_at,
        outcome=RescoreOutcomeOut.model_validate(found.outcome) if found.outcome else None,
    )
