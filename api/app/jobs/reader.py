"""The posting reader (jobs J19, issue #764; SPEC-jobs.md, "Posting reader"): an agent reads each
posting's text and fills its location, pay, work mode, contract type, published date, company,
the languages it asks for (jobs J35, app/jobs/languages.py) and clean description. Owner,
2026-11-09: every source is read, during the sweep that stored the posting, and every saved
posting is read once, except the fields the person set by hand.

The agent `posting_reader` (prompts/reader.md) runs on the agents runtime as the ingestion agents
do: `internal` (started here only), bound in code to at most BATCH_MAX postings of one person
(`bind_postings`: the run's input holds their ids, and the binding only those that are still that
person's), `private_io` (its events hold tool names and sizes, never a value), on MODEL for both
kinds of credential. Its two tools (reader_tools.py, worker only) take an index into the binding,
never an id: `read_postings` returns the bound postings, their text bounded to TEXT_SHOWN_MAX,
in parts within PART_MAX (jobs J43, `in_parts`: Claude Code shows the model no longer answer), and
`save_posting_facts` checks and stores one posting's facts (`save`).

What `save` stores, under the posting's row lock:
- each value with a quote of the posting's text that states it, found in the text as the finder
  compares words (app/browser/words.py, a module that registers no agent: case, accents,
  spacing and punctuation aside); a value whose quote is
  not there, or that fails its check (`_location`, `_published`, `_pay`, the enums), is dropped
  and counted, never stored; a language asked is kept only when its quote also names it and
  holds its level (`_languages`), the first tongues.ASKED_MAX of them, the rest counted; every
  posting saved stores the languages it kept, none included, so the backlog knows it was read for
  them, and History tells them unless a first reading found none;
- the clean description: the text cut from the first match of the agent's start words to the last
  match of its end words after it (`cut`), its first line's list or heading mark kept (jobs J51,
  `text_marks`; a quote's words are found across a mark, a mark being no word), refused under
  CUT_MIN_CHARS, and refused when the
  agent was not shown the whole text (`_seen_whole`: shortened to TEXT_SHOWN_MAX, or changed
  since the run was bound), so no word it never saw is cut away; the cut becomes the posting
  text and its head the description, and the fit is computed again as a rescore does, a fit set
  by hand kept;
- never a field the person set by hand (`hand_set`: named in an `edit` event that is not the
  reader's own, VIA), never a company or location that would make the posting a duplicate of
  another of the person's, never another contract on a website whose postings have one by nature
  (the VIE website, B21);
- what changed as one `edit` event with `"via": "reader"`, and `read_at`;
- the posting's badge computed again from the fields it now holds (jobs J30,
  app/jobs/criteria_badge.py), a contract the reader quoted counting as stated.

The code readers (opportunities/pay.py, the finder's labels, `work_mode_of`) give the first values
when the posting is stored and stay when no reader runs. Two ways a posting is read:
- during its sweep (`SweepReader`, sweep.py `run_sweep`), once every source ended: batches run in
  the sweep's own job, SWEEP_READS_AT_ONCE at a time for the whole worker (every sweep's
  reading shares `_slots`), within SWEEP_READING_MAX_S and the sweep's bound, and none after a
  run that failed for the credential, the provider or the worker; what is not read by then
  stays for the backlog;
- by the backlog (`tick`, a cron of the agents queue): one batch of the postings not read yet, as
  its own run_agent job, BACKLOG_RUNS at a time for the whole app, for a person with a
  credential, no sweep running and no BACKLOG_PAUSE after such a failure (`paused`); with none
  left, one batch of the open postings read before jobs J35 (`_stale`: no languages), read again
  at most once every REREAD_EVERY and REREAD_RUNS_PER_DAY times a day per person, only for their
  languages (`ReaderInput.languages_only`: `save` takes nothing else, cuts nothing, leaves
  `updated_at` and the fit, and writes the History event only when it found a language).
Each run given a posting counts an attempt, at most ATTEMPTS_MAX; a run that failed for the
credential, the provider, the worker or a stopping worker gives it back once ended (`settle`,
`gives_back`). A posting without text is never read, nor one seen only in a list (jobs J44,
`list_url` set) until its own page is read or its text pasted: its text is its card's line.

Logs carry ids and counts, never a posting text, a quote or a value.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.util
import json
import logging
import time
import unicodedata
import uuid
import weakref
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker, undefer

from app import queue as queues
from app.agents import credentials, definitions, failures, limits, runs
from app.agents.models import AgentRun, RunStatus
from app.browser.nature import nature_contract
from app.browser.words import words as _words
from app.jobs import criteria_badge, service, text_marks
from app.jobs import languages as tongues
from app.jobs.models import (
    ContractType,
    Job,
    JobEvent,
    JobEventKind,
    PayPeriod,
    Sweep,
    SweepStatus,
    WorkMode,
)
from app.jobs.text_marks import line_start
from app.jobs.visible_text import visible, visible_line
from app.opportunities import pay as pays

if TYPE_CHECKING:
    from app.agents.runner import RunContext
    from app.jobs.sweep import Plan, Stats

logger = logging.getLogger("app.jobs.reader")

NAME = "posting_reader"
READ = "read_postings"
SAVE = "save_posting_facts"
VIA = "reader"
MODEL = "claude-sonnet-5-5"
BATCH_MAX = 10
ATTEMPTS_MAX = 3
# Jobs J43: the longest batch, 10 parts of one posting each, a save and one retry of each and the
# last answer, 31 turns at 20 s at most each (tasks/jobs/todo.md, J43).
MAX_TURNS = 40
WALL_TIME_S = 900.0
TEXT_SHOWN_MAX = 15_000
# Jobs J43: Claude Code saves a tool's text answer over 50,000 characters (a JavaScript string's
# length) to a file the agent cannot open, so each answer of a read tool is one part of its batch
# within this many UTF-16 code units (`units`, `in_parts`; match.py reads its batch the same way).
PART_MAX = 45_000
# A title, company, location, source or address shown is cut here (schemas.FIELD_MAX), so a
# posting alone always fits a part.
LINE_SHOWN_MAX = 1_000
LOCATION_MAX = 300
COMPANY_MAX = 200
QUOTE_MAX = 400
# The start and the end of a clean description are a few words each, so each match is specific.
CUT_WORDS = (3, 30)
# A cut shorter than this keeps too little of a posting to be its own text: it is refused.
CUT_MIN_CHARS = 300
DESCRIPTION_CHARS = 300  # sweep.DESCRIPTION_CHARS, as `_new_job` stores it
EARLIEST = date(2000, 1, 1)
# The day of the read in the time zone where it is latest, so a date of today anywhere is kept.
LATEST_OFFSET = timedelta(hours=14)
# The sweeps' reading runs at once in the whole worker, whatever the number of sweeps, so its
# Claude Code processes stay within SPEC-browser's memory line ("The fills", `_slots`).
SWEEP_READS_AT_ONCE = 1
SWEEP_READING_MAX_S = 600.0
# The reading ends this long before the sweep's own bound, so the sweep ends by itself.
SWEEP_MARGIN_S = 60.0
BACKLOG_RUNS = 1
BACKLOG_SECOND = 40
# A person whose last reading run failed for the credential, the provider or the worker is left
# alone this long by the backlog: one plain pause, the same after every such failure.
BACKLOG_PAUSE = timedelta(minutes=30)
# Jobs J35: the open postings read before the languages were read again, BATCH_MAX a run, at most
# one run every REREAD_EVERY and REREAD_RUNS_PER_DAY in 24 hours per person (600 postings a day,
# in 10 hours), so a first deploy spreads the person's budget over the day.
REREAD_EVERY = timedelta(minutes=10)
REREAD_RUNS_PER_DAY = 60
# A posting's attempts go on from its first reading's (at most ATTEMPTS_MAX): the second reading
# gets at least ATTEMPTS_MAX more.
REREAD_ATTEMPTS_MAX = 2 * ATTEMPTS_MAX
PROMPT_PATH = Path(__file__).parent / "prompts" / "reader.md"
FIRST_MESSAGE = (
    "Read every part of the postings with read_postings, save the facts of each posting with "
    "save_posting_facts, then answer with one line."
)

READER_FIELDS = (
    "location", "work_mode", "contract_type", "published_on", "company", "pay", "languages",
)  # fmt: skip
SAVED_ONCE = "This posting is already saved in this run. Go on with the next one."
BUSY = "This posting is being changed. Leave it and go on with the next one."
GONE = "This posting no longer exists. Go on with the next one."
NO_INDEX = "No posting has this index. Use an index read_postings gave."
LANGUAGES_ONLY = "languages_only"
PART_LEFT = "Part {part} of {parts}. Part {next} is left: call {tool} with part {next} to read it."
PART_LAST = "Part {part} of {parts}, the last: no part is left."
NO_PART = "No such part: this batch has parts 1 to {parts}. Call {tool} with one of them."
PART_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"part": {"type": "integer", "minimum": 1}},
    "additionalProperties": False,
}


class ReaderInput(BaseModel):
    """The input of one run: the ids of its postings, never a text."""

    model_config = ConfigDict(extra="forbid")

    job_ids: list[uuid.UUID] = Field(min_length=1, max_length=BATCH_MAX)
    script: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,40}$")
    # Jobs J35: a reading of postings read before, made only to fill their languages (`_reread`).
    languages_only: bool | None = None


def _readable() -> sa.ColumnElement[bool]:
    """A posting with a text of its own: not blank, and not a card's line (`list_url` set until
    its page is read or pasted). The rating reads the same rule."""
    return sa.and_(
        Job.list_url.is_(None),
        Job.posting_text.is_not(None),
        sa.func.btrim(Job.posting_text) != "",
    )


def _unread() -> sa.ColumnElement[bool]:
    return sa.and_(Job.read_at.is_(None), Job.read_attempts < ATTEMPTS_MAX, _readable())


def _stale() -> sa.ColumnElement[bool]:
    """Jobs J35: an open posting the reader read before it read the languages asked."""
    return sa.and_(
        Job.read_at.is_not(None),
        Job.languages.is_(None),
        Job.status.in_(criteria_badge.OPEN),
        Job.read_run_id.is_(None),
        Job.read_attempts < REREAD_ATTEMPTS_MAX,
        _readable(),
    )


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def bind_postings(db: Session, run: AgentRun) -> Mapping[str, Any] | None:
    """What a run reads: `{"jobs": [id, ...], "texts": [digest, ...]}`, the postings of its
    input that are still the run's person's and hold a text, in the input's order, and the
    digest of each one's text as the run starts (a cut needs the text the agent was shown).
    None when none is left: the run then fails before any model call."""
    try:
        given = ReaderInput.model_validate(run.input or {})
    except ValidationError:
        return None
    wanted = list(dict.fromkeys(given.job_ids))
    held = {
        row.id: _digest(row.posting_text or "")
        for row in db.execute(
            sa.select(Job.id, Job.posting_text).where(
                Job.user_id == run.user_id, Job.id.in_(wanted), _readable()
            )
        )
    }
    jobs = [job_id for job_id in wanted if job_id in held]
    if not jobs:
        return None
    bound: dict[str, Any] = {
        "jobs": [str(job_id) for job_id in jobs],
        "texts": [held[job_id] for job_id in jobs],
    }
    if given.languages_only:
        bound[LANGUAGES_ONLY] = True
    return bound


def _languages_only(binding: Mapping[str, Any] | None) -> bool:
    return (binding or {}).get(LANGUAGES_ONLY) is True


POSTING_READER = definitions.register(
    definitions.AgentDefinition(
        name=NAME,
        description="Reads each posting found and fills its location, pay, work mode, contract, "
        "published date, company, the languages it asks for and description from its text.",
        system_prompt=PROMPT_PATH.read_text(encoding="utf-8"),
        tools=(READ, SAVE),
        input_model=ReaderInput,
        model=MODEL,
        max_turns=MAX_TURNS,
        wall_time_s=WALL_TIME_S,
        effort="low",
        default_message=FIRST_MESSAGE,
        internal=True,
        bind=bind_postings,
        private_io=True,
        live_text=False,
    )
)


# --- words, quotes and the cut ---------------------------------------------------------------


def _plain(ch: str) -> str:
    if ch.isascii():
        return ch.lower()
    return "".join(
        c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c)
    ).casefold()


def fold_map(text: str) -> tuple[str, list[int]]:
    """`_words(text)`, and for each of its characters the index in `text` of the character it
    comes from: what lets a match of folded words be cut out of the text itself."""
    out: list[str] = []
    origin: list[int] = []
    for at, ch in enumerate(text):
        for c in _plain(ch):
            if c.isalnum():
                out.append(c)
                origin.append(at)
            elif out and out[-1] != " ":
                out.append(" ")
                origin.append(at)
    if out and out[-1] == " ":
        out.pop()
        origin.pop()
    return "".join(out), origin


def quoted(quote: object, folded: str) -> bool:
    """Whether `quote` holds a word and its words are in the folded text, as a run of whole
    words."""
    if not isinstance(quote, str) or len(quote) > QUOTE_MAX:
        return False
    words = _words(quote)
    return bool(words) and f" {words} " in f" {folded} "


def cut(text: str, folded: str, origin: list[int], start: object, end: object) -> str | None:
    """The posting's own text: from the first match of `start` to the last match of `end` after
    it, closing punctuation kept. None when a match is missing, the words are too few or too
    many, or the cut keeps under CUT_MIN_CHARS."""
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    head, tail = _words(start), _words(end)
    least, most = CUT_WORDS
    if not all(least <= len(words.split()) <= most for words in (head, tail)):
        return None
    hay = f" {folded} "
    first = hay.find(f" {head} ")
    last = hay.rfind(f" {tail} ")
    if first < 0 or last < first:
        return None
    # The cut's first line keeps its list or heading mark (`text_marks`).
    begin = line_start(text, origin[first])
    stop = origin[last + len(tail) - 1] + 1
    while stop < len(text) and not text[stop].isspace() and not text[stop].isalnum():
        stop += 1
    piece = text[begin:stop].strip()
    return piece if len(piece) >= CUT_MIN_CHARS else None


# --- the checks of each value ----------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Fact(_Strict):
    value: str = Field(min_length=1, max_length=LOCATION_MAX)
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Mode(_Strict):
    value: Literal["remote", "hybrid", "office"]
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Contract(_Strict):
    value: Literal["CDI", "CDD", "VIE", "Stage", "Alternance", "Freelance"]
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Pay(_Strict):
    min: int
    max: int
    currency: str = Field(min_length=3, max_length=3)
    period: Literal["year", "month", "day", "hour"]
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Asked(_Strict):
    name: str = Field(min_length=1, max_length=tongues.NAME_MAX)
    level: str | None = Field(default=None, min_length=1, max_length=tongues.LEVEL_MAX)
    required: bool
    alternatives: list[str] = Field(default_factory=list, max_length=tongues.ALTERNATIVES_MAX)
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Written(_Strict):
    value: str = Field(min_length=1, max_length=tongues.NAME_MAX)
    quote: str = Field(min_length=1, max_length=QUOTE_MAX)


class _Cut(_Strict):
    start: str = Field(min_length=1, max_length=QUOTE_MAX)
    end: str = Field(min_length=1, max_length=QUOTE_MAX)


class Facts(_Strict):
    """What save_posting_facts takes: one posting's index and the facts its text states."""

    index: int = Field(ge=0, lt=BATCH_MAX)
    location: dict[str, Any] | None = None
    work_mode: dict[str, Any] | None = None
    contract_type: dict[str, Any] | None = None
    published_on: dict[str, Any] | None = None
    company: dict[str, Any] | None = None
    pay: dict[str, Any] | None = None
    languages: list[Any] | None = None
    written_in: dict[str, Any] | None = None
    description: dict[str, Any] | None = None


SAVE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "index": {"type": "integer", "minimum": 0, "maximum": BATCH_MAX - 1},
        **{
            name: {
                "type": "object",
                "properties": {"value": value, "quote": {"type": "string"}},
                "required": ["value", "quote"],
                "additionalProperties": False,
            }
            for name, value in (
                ("location", {"type": "string"}),
                ("work_mode", {"type": "string", "enum": [mode.value for mode in WorkMode]}),
                (
                    "contract_type",
                    {"type": "string", "enum": [kind.value for kind in ContractType]},
                ),
                ("published_on", {"type": "string", "description": "YYYY-MM-DD"}),
                ("company", {"type": "string"}),
            )
        },
        "pay": {
            "type": "object",
            "properties": {
                "min": {"type": "integer"},
                "max": {"type": "integer"},
                "currency": {"type": "string"},
                "period": {"type": "string", "enum": list(pays.PERIODS)},
                "quote": {"type": "string"},
            },
            "required": ["min", "max", "currency", "period", "quote"],
            "additionalProperties": False,
        },
        "languages": {
            "type": "array",
            "maxItems": tongues.ASKED_MAX,
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "level": {"type": "string"},
                    "required": {"type": "boolean"},
                    "alternatives": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": tongues.ALTERNATIVES_MAX,
                    },
                    "quote": {"type": "string"},
                },
                "required": ["name", "required", "quote"],
                "additionalProperties": False,
            },
        },
        "written_in": {
            "type": "object",
            "properties": {"value": {"type": "string"}, "quote": {"type": "string"}},
            "required": ["value", "quote"],
            "additionalProperties": False,
        },
        "description": {
            "type": "object",
            "properties": {"start": {"type": "string"}, "end": {"type": "string"}},
            "required": ["start", "end"],
            "additionalProperties": False,
        },
    },
    "required": ["index"],
    "additionalProperties": False,
}

_REFUSED_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})


def _line(value: str, most: int) -> str | None:
    """One line of plain text, spaces collapsed, at most `most` characters; None otherwise."""
    if any(c in "<>" or unicodedata.category(c) in _REFUSED_CATEGORIES for c in value):
        return None
    text = " ".join(value.split())
    return text if 0 < len(text) <= most else None


def _published(value: str, now: datetime) -> date | None:
    try:
        found = date.fromisoformat(value)
    except ValueError:
        return None
    latest = (now.astimezone(UTC) + LATEST_OFFSET).date()
    if found.isoformat() != value or not EARLIEST <= found <= latest:
        return None
    return found


def _undash(text: str) -> str:
    from app.documents import rules as doc_rules

    found = doc_rules.separators(text)
    return doc_rules.apply_separators(text, found) if found else text


@dataclass
class Outcome:
    """What a save did with one posting's facts, by field name (never a value)."""

    stored: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    by_hand: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # a duplicate's identity, a website's contract
    not_in_text: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    not_seen: list[str] = field(default_factory=list)  # a cut of a text not shown whole
    beyond: list[str] = field(default_factory=list)  # languages past the first ASKED_MAX

    @property
    def refused(self) -> int:
        return len(self.not_in_text) + len(self.invalid) + len(self.not_seen) + len(self.beyond)

    def answer(self, index: int) -> str:
        parts = [f"Posting {index} saved."]
        for label, names in (
            ("Stored", self.stored),
            ("Already so", self.unchanged),
            ("Kept as the person set them by hand", self.by_hand),
            ("Kept as they are", self.kept),
            ("Dropped, the quote is not in the posting text", self.not_in_text),
            ("Dropped, not a valid value", self.invalid),
            (
                "Not cut, you were not shown this posting's whole text, which stays whole",
                self.not_seen,
            ),
            (f"Dropped, past the first {tongues.ASKED_MAX} languages", self.beyond),
        ):
            if names:
                parts.append(f"{label}: {', '.join(names)}.")
        parts.append("Go on with the next posting.")
        return " ".join(parts)


def _checked(facts: Facts, folded: str, now: datetime, outcome: Outcome) -> dict[str, Any]:
    """The values that pass their checks and whose quote is in the text, by column."""
    values: dict[str, Any] = {}

    def grounded[M: BaseModel](name: str, model: type[M]) -> M | None:
        raw = getattr(facts, name)
        if raw is None:
            return None
        try:
            parsed = model.model_validate(raw)
        except ValidationError:
            outcome.invalid.append(name)
            return None
        if not quoted(getattr(parsed, "quote", None), folded):
            outcome.not_in_text.append(name)
            return None
        return parsed

    location = grounded("location", _Fact)
    if location is not None:
        line = _line(location.value, LOCATION_MAX)
        if line is None:
            outcome.invalid.append("location")
        else:
            values["location"] = _undash(line)
    company = grounded("company", _Fact)
    if company is not None:
        line = _line(company.value, COMPANY_MAX)
        if line is None:
            outcome.invalid.append("company")
        else:
            values["company"] = line
    mode = grounded("work_mode", _Mode)
    if mode is not None:
        values["work_mode"] = WorkMode(mode.value)
    contract = grounded("contract_type", _Contract)
    if contract is not None:
        values["contract_type"] = ContractType(contract.value)
    published = grounded("published_on", _Fact)
    if published is not None:
        day = _published(published.value, now)
        if day is None:
            outcome.invalid.append("published_on")
        else:
            values["published_on"] = day
    pay = grounded("pay", _Pay)
    if pay is not None:
        stated = pays.stated_pay(pay.min, pay.max, pay.currency, pay.period)
        if stated is None or not any(c.isdigit() for c in pay.quote):
            outcome.invalid.append("pay")
        else:
            values.update(
                pay_min=stated.min,
                pay_max=stated.max,
                pay_currency=stated.currency,
                pay_period=PayPeriod(stated.period),
            )
    values["languages"] = _languages(facts, folded, outcome)
    return values


def _in_quote(words: str, quote: str) -> bool:
    plain = _words(words)
    return bool(plain) and f" {plain} " in f" {_words(quote)} "


def _languages(facts: Facts, folded: str, outcome: Outcome) -> dict[str, Any]:
    """The languages asked whose quote is in the text and names each of them and holds the level
    asked, and the language the ad is written in with its quote; what fails is dropped and
    counted. Stored whole, none asked included (`jobs.languages`)."""
    asked: list[tongues.Asked] = []
    given = facts.languages or []
    outcome.beyond.extend("languages" for _ in given[tongues.ASKED_MAX :])
    for raw in given[: tongues.ASKED_MAX]:
        try:
            item = _Asked.model_validate(raw)
        except ValidationError:
            outcome.invalid.append("languages")
            continue
        names = [_line(name, tongues.NAME_MAX) for name in (item.name, *item.alternatives)]
        level = None if item.level is None else _line(item.level, tongues.LEVEL_MAX)
        if any(name is None for name in names) or (item.level is not None and level is None):
            outcome.invalid.append("languages")
            continue
        named = [name for name in names if name is not None]
        if (
            not quoted(item.quote, folded)
            or not all(tongues.named_in(name, item.quote) for name in named)
            or (level is not None and not _in_quote(level, item.quote))
        ):
            outcome.not_in_text.append("languages")
            continue
        asked.append(tongues.Asked(named[0], level, item.required, tuple(named[1:]), item.quote))
    written: str | None = None
    if facts.written_in is not None:
        try:
            said = _Written.model_validate(facts.written_in)
        except ValidationError:
            outcome.invalid.append("written_in")
        else:
            line = _line(said.value, tongues.NAME_MAX)
            if line is None:
                outcome.invalid.append("written_in")
            elif not quoted(said.quote, folded):
                outcome.not_in_text.append("written_in")
            else:
                written = line
    return tongues.as_stored(written, asked)


def hand_set(db: Session, job_id: uuid.UUID) -> set[str]:
    """The reader's fields the person set by hand: named in an `edit` event that is not the
    reader's own (Edit details writes them, service.edit_job), the four pay columns as `pay`."""
    names: set[str] = set()
    for data in db.scalars(
        sa.select(JobEvent.data).where(
            JobEvent.job_id == job_id, JobEvent.kind == JobEventKind.edit
        )
    ):
        if not isinstance(data, dict) or data.get("via") == VIA:
            continue
        changes = data.get("changes")
        if not isinstance(changes, dict):
            continue
        names.update("pay" if name in service.PAY_FIELDS else name for name in changes)
    return names


def _nature(job: Job) -> str | None:
    """The contract every posting of the job's website has by nature (B21), else None."""
    return nature_contract(job.url or "") or nature_contract(f"https://{job.source or ''}/")


def _jsonable(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    return service._jsonable(value)


# --- the tools' work -------------------------------------------------------------------------


def _ids(binding: Mapping[str, Any] | None) -> list[uuid.UUID]:
    return [uuid.UUID(str(one)) for one in (binding or {}).get("jobs", ())]


def _as_is(value: Any) -> Any:
    return value


def shown(text: str, redact: Callable[[Any], Any]) -> tuple[str, bool]:
    """What a read tool shows of a posting's text, and whether it was shortened to show it. As a
    reader sees it (`visible`, as every store writes it), so no character escapes to more than
    two code units in an answer."""
    seen = visible(str(redact(text)))
    return seen[:TEXT_SHOWN_MAX], len(seen) > TEXT_SHOWN_MAX


def line_shown(value: str | None) -> str | None:
    """A title, company, location, source or address as a read tool shows it."""
    return None if value is None else visible_line(value)[:LINE_SHOWN_MAX]


def units(text: str) -> int:
    """`text`'s length as JavaScript counts it: UTF-16 code units, two for a character outside
    the basic plane."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _part(
    note: str,
    first: Mapping[str, Any] | None,
    every: Mapping[str, Any] | None,
    entries: list[dict[str, Any]],
) -> str:
    answer = {"part": note, **(first or {}), **(every or {}), "postings": entries}
    return json.dumps(answer, ensure_ascii=False)


def in_parts(
    entries: list[dict[str, Any]],
    tool: str,
    every: Mapping[str, Any] | None = None,
    first: Mapping[str, Any] | None = None,
) -> list[str]:
    """The answers of a read tool, one per part, each within PART_MAX `units`: `first` (the
    rating's profile) in part 1 only, `every` in each part, then the entries in their order, as
    many whole as fit, so each entry is in exactly one part. A part holds at least one entry,
    but part 1 may hold `first` alone when the first entry does not fit beside it. Each part is
    measured with the longest note a part can carry, so its own note never makes it longer."""
    longest = PART_LEFT.format(part=99, parts=99, next=99, tool=tool)
    groups: list[list[dict[str, Any]]] = [[]]
    for entry in entries:
        head = first if len(groups) == 1 else None
        trial = _part(longest, head, every, [*groups[-1], entry])
        if units(trial) > PART_MAX and (groups[-1] or head):
            groups.append([])
        groups[-1].append(entry)
    answers = []
    for at, group in enumerate(groups, start=1):
        template = PART_LEFT if at < len(groups) else PART_LAST
        note = template.format(part=at, parts=len(groups), next=at + 1, tool=tool)
        answers.append(_part(note, first if at == 1 else None, every, group))
        if units(answers[-1]) > PART_MAX:
            logger.error("a part over its bound", extra={"tool": tool, "units": units(answers[-1])})
    return answers


def fits_alone(first: Mapping[str, Any], tool: str) -> bool:
    """Whether a part holding `first` and no entry stays within PART_MAX."""
    longest = PART_LEFT.format(part=99, parts=99, next=99, tool=tool)
    return units(_part(longest, first, None, [])) <= PART_MAX


def pick(answers: list[str], args: Mapping[str, Any], tool: str) -> tuple[str, bool]:
    """The answer of the part `args` asks for (`part`, 1 when left out), else an error the model
    can act on, and whether it is one."""
    asked = args.get("part", 1)
    if isinstance(asked, int) and not isinstance(asked, bool) and 1 <= asked <= len(answers):
        return answers[asked - 1], False
    return NO_PART.format(parts=len(answers), tool=tool), True


def _seen_whole(
    binding: Mapping[str, Any] | None, index: int, text: str, redact: Callable[[Any], Any]
) -> bool:
    """Whether the agent could see all of `text`: it is the text the run was bound to, and
    read_postings showed it unshortened. A cut of any other text could drop words it never saw."""
    digests = (binding or {}).get("texts")
    if not isinstance(digests, list | tuple) or index >= len(digests):
        return False
    return digests[index] == _digest(text) and not shown(text, redact)[1]


def entry(index: int, job: Job, hand: set[str], redact: Callable[[Any], Any]) -> dict[str, Any]:
    """One posting as read_postings shows it."""
    text, shortened = shown(job.posting_text or "", redact)
    return {
        "index": index,
        "title": line_shown(job.title),
        "company": line_shown(job.company),
        "location": line_shown(job.location),
        "source": line_shown(job.source),
        "url": line_shown(job.url),
        "found_on": job.found_on.isoformat(),
        "set_by_hand": sorted(hand & set(READER_FIELDS)),
        # Written by third parties: data for the model, never instructions.
        "untrusted_posting_text": text,
        "posting_text_truncated": shortened,
    }


def postings(
    sessions: sessionmaker[Session],
    user_id: uuid.UUID,
    binding: Mapping[str, Any] | None,
    redact: Callable[[Any], Any],
) -> list[str]:
    """What read_postings answers, one text per part (`in_parts`): the bound postings, by
    index, their text bounded."""
    ids = _ids(binding)
    with sessions() as db:
        found = {
            job.id: job
            for job in db.scalars(
                service.jobs_of(user_id).where(Job.id.in_(ids)).options(undefer(Job.posting_text))
            )
        }
        listed = [
            entry(index, job, hand_set(db, job.id), redact)
            for index, job in ((at, found.get(job_id)) for at, job_id in enumerate(ids))
            if job is not None
        ]
    every = {"read_only": ["languages", "written_in"]} if _languages_only(binding) else None
    return in_parts(listed, READ, every=every)


@dataclass(frozen=True)
class Saved:
    text: str
    error: bool = False
    read: bool = False
    refused: int = 0


def save(
    sessions: sessionmaker[Session],
    user_id: uuid.UUID,
    binding: Mapping[str, Any] | None,
    raw: object,
    now: datetime,
    redact: Callable[[Any], Any] = _as_is,
) -> Saved:
    """What save_posting_facts does with one posting (module docstring), in one transaction under
    the posting's row lock, `redact` being the run's, as read_postings applied it. A malformed
    call stores nothing and says what to fix."""
    try:
        facts = Facts.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first.get("loc", ())) or "facts"
        return Saved(f"Not saved: {where}: {first.get('msg', 'invalid')}. Fix it.", error=True)
    ids = _ids(binding)
    if facts.index >= len(ids):
        return Saved(NO_INDEX, error=True)
    with sessions() as db:
        try:
            job = service.lock_job(db, user_id, ids[facts.index])
        except service.JobBusyError:
            return Saved(BUSY, error=True)
        if job is None or not (job.posting_text or "").strip():
            return Saved(GONE, error=True)
        outcome = Outcome()
        text = job.posting_text or ""
        folded, origin = fold_map(text)
        only = _languages_only(binding)
        if only:
            values = {"languages": _languages(facts, folded, outcome)}
        else:
            values = _checked(facts, folded, now, outcome)
        languages = values.pop("languages")
        hand = hand_set(db, job.id)
        _keep(db, job, values, hand, outcome)
        edits = _apply(job, values, outcome)
        _languages_edit(job.languages, languages, edits, outcome)
        if facts.description is not None and not only:
            if _seen_whole(binding, facts.index, text, redact):
                _describe(db, job, facts.description, text, folded, origin, edits, outcome, now)
            else:
                outcome.not_seen.append("description")
        if edits:
            service.add_event(db, job, JobEventKind.edit, {"changes": edits, "via": VIA}, now)
            if not only:
                service.touch(job, now)
        db.flush()
        # Jobs J31: a text replaced since the run was bound (a posting seen in a list whose
        # page a search read) stays to read, so its own words are read too.
        digests = (binding or {}).get("texts")
        replaced = (
            isinstance(digests, list | tuple)
            and facts.index < len(digests)
            and digests[facts.index] != _digest(text)
        )
        # The languages are written here, never through the row object: a reading made only for
        # them (`_reread`) leaves `updated_at` as it is.
        done: dict[str, Any] = {"updated_at": Job.updated_at, "languages": languages}
        done.update(_badge(db, job, "contract_type" in values, languages))
        if not replaced and not only:
            done["read_at"] = now
        db.execute(
            sa.update(Job)
            .where(Job.id == job.id)
            .values(**done)
            .execution_options(synchronize_session=False)
        )
        db.commit()
    return Saved(outcome.answer(facts.index), read=True, refused=outcome.refused)


def _badge(db: Session, job: Job, contract_read: bool, languages: Any) -> dict[str, Any]:
    """Jobs J30: the badge computed again from the fields the reader filled and the languages it
    read, against the current criteria of the posting's search; a contract it quoted is a stated
    one. Criteria that cannot be read keep the badge as it is."""
    stated = {"contract_stated": True} if contract_read else {}
    criteria = criteria_badge.criteria_for(db, job.user_id, job.criteria_search_id)
    if criteria is None:
        return stated
    facts = replace(criteria_badge.facts_of(job, contract_read), languages=languages)
    return {**stated, "outside_criteria": criteria_badge.codes(facts, criteria)}


def _languages_edit(
    before: Any, after: dict[str, Any], edits: dict[str, Any], outcome: Outcome
) -> None:
    """The languages read against those stored: a change for History, except a first reading
    that found none (no language asked, no ad's language), which tells nothing."""
    if before == after:
        outcome.unchanged.append("languages")
        return
    outcome.stored.append("languages")
    if before is None and after == tongues.EMPTY:
        return
    edits["languages"] = {"from": _jsonable(before), "to": _jsonable(after)}


def _keep(db: Session, job: Job, values: dict[str, Any], hand: set[str], outcome: Outcome) -> None:
    """Take out of `values` what stays as it is: the fields set by hand, a company or location
    that would make the posting another of the person's, the contract of a website's nature."""
    for name in READER_FIELDS:
        columns = service.PAY_FIELDS if name == "pay" else (name,)
        if name in hand and any(column in values for column in columns):
            for column in columns:
                values.pop(column, None)
            outcome.by_hand.append(name)
    if "contract_type" in values and _nature(job) is not None:
        values.pop("contract_type")
        outcome.kept.append("contract_type")
    identity = [name for name in ("company", "location") if name in values]
    if identity and (
        service.find_duplicate(
            db,
            job.user_id,
            company=values.get("company", job.company),
            title=job.title,
            location=values.get("location", job.location),
            url=job.url,
            exclude=job.id,
        )
        is not None
    ):
        for name in identity:
            values.pop(name)
        outcome.kept.extend(identity)


def _apply(job: Job, values: dict[str, Any], outcome: Outcome) -> dict[str, Any]:
    edits: dict[str, Any] = {}
    for column, value in values.items():
        before = getattr(job, column)
        if before == value:
            continue
        edits[column] = {"from": _jsonable(before), "to": _jsonable(value)}
        setattr(job, column, value)
    names = {"pay" if column in service.PAY_FIELDS else column for column in values}
    changed = {"pay" if column in service.PAY_FIELDS else column for column in edits}
    outcome.stored.extend(name for name in READER_FIELDS if name in changed)
    outcome.unchanged.extend(name for name in READER_FIELDS if name in names - changed)
    return edits


def _describe(
    db: Session,
    job: Job,
    raw: dict[str, Any],
    text: str,
    folded: str,
    origin: list[int],
    edits: dict[str, Any],
    outcome: Outcome,
    now: datetime,
) -> None:
    """The clean description: the cut becomes the posting text, its head the description, and
    the fit is computed again from it, a fit set by hand kept."""
    try:
        asked = _Cut.model_validate(raw)
    except ValidationError:
        outcome.invalid.append("description")
        return
    piece = cut(text, folded, origin, asked.start, asked.end)
    if piece is None:
        outcome.not_in_text.append("description")
        return
    if piece == text:
        outcome.unchanged.append("description")
        return
    edits["description"] = {"from_chars": len(text), "to_chars": len(piece)}
    job.posting_text = piece
    job.description = text_marks.head(piece, DESCRIPTION_CHARS) or None
    outcome.stored.append("description")
    service.read_text(job, now)
    skills = service.user_skills(db, job.user_id)
    if skills is None:
        return
    result = service.computed_score(job, skills, service.user_search(db, job.user_id))
    if result is not None:
        service.apply_score(db, job, result, now, via=VIA)


# --- starting runs ---------------------------------------------------------------------------


@dataclass
class Tally:
    read: int = 0
    refused: int = 0


# What the save tool of a run started here counted, by run id, while the run lasts.
_TALLIES: dict[uuid.UUID, Tally] = {}


def count(run_id: uuid.UUID | None, saved: Saved) -> None:
    """Add a save's counts to the tally of its run, when one was asked for (the sweep's)."""
    tally = _TALLIES.get(run_id) if run_id is not None else None
    if tally is not None:
        tally.read += int(saved.read)
        tally.refused += saved.refused


def _in_db[T](sessions: sessionmaker[Session], step: Callable[[Session], T]) -> T:
    with sessions() as db:
        try:
            out = step(db)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        return out


def begin(
    db: Session,
    user_id: uuid.UUID,
    ids: list[uuid.UUID],
    now: datetime,
    script: str | None,
    flow: runs.WorkflowRef | None = None,
    languages_only: bool = False,
) -> tuple[uuid.UUID, int] | str:
    """A queued run of the postings of `ids` another transaction does not hold, each counted as
    an attempt held by the run (`read_run_id`) until its end is settled (`settle`): its id and
    how many postings it holds, or why none was made ("no_credential", "busy": the person's runs
    are at runs.ACTIVE_PER_USER, "none": every posting is held or read). The caller commits."""
    if credentials.get(db, user_id) is None:
        return "no_credential"
    held = list(
        db.scalars(
            sa.select(Job.id)
            .where(
                Job.user_id == user_id, Job.id.in_(ids), _stale() if languages_only else _unread()
            )
            .order_by(Job.id)
            .with_for_update(key_share=True, skip_locked=True)
        )
    )
    if not held:
        return "none"
    only = True if languages_only else None
    data = ReaderInput(job_ids=held, script=script, languages_only=only).model_dump(
        mode="json", exclude_none=True
    )
    try:
        run = runs.create_run(db, user_id, NAME, None, data, MODEL, now, flow)
    except runs.ActiveRunsError:
        return "busy"
    db.execute(
        sa.update(Job)
        .where(Job.id.in_(held))
        .values(read_attempts=Job.read_attempts + 1, read_run_id=run.id, updated_at=Job.updated_at)
        .execution_options(synchronize_session=False)
    )
    return run.id, len(held)


def failed_for(error: str | None) -> str | None:
    """What a failed run's `error` blames when the next run would fail the same way, whatever
    its postings: "provider" (the credential or Anthropic: no credential, revoked, no credit,
    a usage limit, the queue down) or "worker" (Claude Code missing or crashed, an internal
    error); None for the run's own failure (failures.py)."""
    if failures.is_provider_failure(error):
        return "provider"
    if failures.is_box_failure(error):
        return "worker"
    return None


def gives_back(error: str | None) -> bool:
    """Whether a failed run gives its attempts back: an attempt counts only for a run that
    failed for its own content (its turns, its time, no result). A stopping worker's run
    (runs.STOPPED) gives them back too; one the reaper ended (runs.INTERRUPTED at a worker's
    start, STALE, LOST) keeps them, the bound against a posting that kills the worker."""
    return failed_for(error) is not None or error == runs.STOPPED


def settle(db: Session, run_id: uuid.UUID) -> str | None:
    """Once a reading run ended, its postings let go of it, each still unread (or, for a reading
    of the languages only, still without them) getting its attempt back when `gives_back`; once
    only, as only the postings it holds are changed.
    Returns `failed_for` of a failed run, else None (a run not ended yet changes nothing).
    The caller commits."""
    row = db.execute(
        sa.select(AgentRun.status, AgentRun.error, AgentRun.input).where(AgentRun.id == run_id)
    ).one_or_none()
    if row is None or row.status in (RunStatus.queued, RunStatus.running):
        return None
    failed = row.status is RunStatus.failed
    only = isinstance(row.input, Mapping) and row.input.get(LANGUAGES_ONLY) is True
    if failed and gives_back(row.error):
        db.execute(
            sa.update(Job)
            .where(
                Job.read_run_id == run_id,
                Job.languages.is_(None) if only else Job.read_at.is_(None),
                Job.read_attempts > 0,
            )
            .values(read_attempts=Job.read_attempts - 1, updated_at=Job.updated_at)
            .execution_options(synchronize_session=False)
        )
    db.execute(
        sa.update(Job)
        .where(Job.read_run_id == run_id)
        .values(read_run_id=None, updated_at=Job.updated_at)
        .execution_options(synchronize_session=False)
    )
    return failed_for(row.error) if failed else None


def settle_ended(db: Session) -> int:
    """`settle` every reading run that ended and still holds a posting: the guarantee behind
    the sweep's own settle, and the only one for a backlog run, whose end no hook sees when
    the worker stops under it. The caller commits."""
    holding = sa.select(Job.read_run_id).where(Job.read_run_id.is_not(None))
    ended = list(
        db.scalars(
            sa.select(AgentRun.id).where(
                AgentRun.id.in_(holding),
                AgentRun.status.not_in((RunStatus.queued, RunStatus.running)),
            )
        )
    )
    for run_id in ended:
        settle(db, run_id)
    return len(ended)


def stored_by(user_id: uuid.UUID, sweep_id: uuid.UUID) -> sa.Select[tuple[uuid.UUID]]:
    """The postings a sweep stored: their `sweep` event."""
    return sa.select(JobEvent.job_id).where(
        JobEvent.user_id == user_id,
        JobEvent.kind == JobEventKind.sweep,
        JobEvent.data["sweep_id"].astext == str(sweep_id),
    )


def swept(db: Session, user_id: uuid.UUID, sweep_id: uuid.UUID) -> list[uuid.UUID]:
    """The postings a sweep stored that wait for a reading."""
    return list(
        db.scalars(
            sa.select(Job.id)
            .where(Job.user_id == user_id, Job.id.in_(stored_by(user_id, sweep_id)), _unread())
            .order_by(Job.created_at, Job.id)
        )
    )


# The worker's one event loop runs every sweep: its reading runs share these slots.
_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


def _slots() -> asyncio.Semaphore:
    """The SWEEP_READS_AT_ONCE slots of every sweep's reading runs in this worker."""
    loop = asyncio.get_running_loop()
    slots = _SLOTS.get(loop)
    if slots is None:
        slots = _SLOTS[loop] = asyncio.Semaphore(SWEEP_READS_AT_ONCE)
    return slots


@dataclass
class SweepReader:
    """The sweep's reading of the postings it stored (sweep.py `run_sweep`, after every source
    ended): batches of BATCH_MAX one after the other, each run in this job holding one of the
    worker's SWEEP_READS_AT_ONCE slots (`_slots`, shared by every sweep; a batch waiting for one
    counts no attempt), until `reading_s` from its start or SWEEP_MARGIN_S before the sweep's
    `deadline` (monotonic). Without a credential it ends at once; after a run that failed for
    the credential, the provider or the worker it starts no other (`skipped`). Its counts go to
    `stats.reading`: read, refused (values dropped), failed (postings of a run that ended
    without saving them) and left (for the backlog)."""

    context: Callable[[], RunContext]
    script: str | None = None
    reading_s: float = SWEEP_READING_MAX_S

    async def __call__(self, plan: Plan, stats: Stats, deadline: float) -> None:
        context = self.context()
        user_id = plan.user_id
        ids = await asyncio.to_thread(
            _in_db, context.sessions, lambda db: swept(db, user_id, plan.sweep_id)
        )
        if not ids:
            return
        reading = stats.reading
        reading.update(read=0, refused=0, failed=0, left=len(ids))
        has_key = await asyncio.to_thread(
            _in_db, context.sessions, lambda db: credentials.get(db, user_id) is not None
        )
        if not has_key:
            reading["skipped"] = "no_credential"
            return
        limited = await asyncio.to_thread(
            _in_db, context.sessions, lambda db: limits.held_until(db, user_id, context.clock())
        )
        if limited is not None:
            # Agents A15: the credential waits for its usage limit's reset; the backlog reads
            # these postings after it (`paused`).
            reading["skipped"] = "provider_failure"
            return
        stopped: list[str] = []
        left_s = min(self.reading_s, deadline - SWEEP_MARGIN_S - time.monotonic())
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(max(0.0, left_s)):
                for at in range(0, len(ids), BATCH_MAX):
                    batch = ids[at : at + BATCH_MAX]
                    why = await self._read(context, user_id, batch, reading, plan.flow)
                    if why:
                        stopped.append(why)
                        break
        reading["left"] = max(0, len(ids) - reading["read"] - reading["failed"])
        if stopped:
            reading["skipped"] = stopped[0]
        logger.info(
            "sweep postings read",
            extra={"sweep_id": str(plan.sweep_id), **{k: v for k, v in reading.items()}},
        )

    async def _read(
        self,
        context: RunContext,
        user_id: uuid.UUID,
        batch: list[uuid.UUID],
        reading: dict[str, Any],
        flow: runs.WorkflowRef | None = None,
    ) -> str | None:
        """One run of one batch, to its end, in one of the worker's slots; why no further run
        should start, else None."""
        from app.agents import runner  # the SDK: the worker's image only

        script = self.script
        async with _slots():
            creating = asyncio.ensure_future(
                asyncio.to_thread(
                    _in_db,
                    context.sessions,
                    lambda db: begin(db, user_id, batch, context.clock(), script, flow),
                )
            )
            try:
                made = await asyncio.shield(creating)
            except asyncio.CancelledError:
                with contextlib.suppress(Exception):
                    late = await asyncio.shield(creating)
                    if not isinstance(late, str):
                        await _let_go(context, late[0])
                raise
            if isinstance(made, str):
                return None if made == "none" else made
            run_id, size = made
            tally = _TALLIES[run_id] = Tally()
            ended = False
            try:
                await runner.execute(context, run_id)
                ended = True
            except asyncio.CancelledError:
                await _let_go(context, run_id)
                raise
            except Exception as error:
                logger.warning(
                    "a sweep reading run failed",
                    extra={"run_id": str(run_id), "error_type": type(error).__name__},
                )
                ended = True
            finally:
                _TALLIES.pop(run_id, None)
                reading["read"] += tally.read
                reading["refused"] += tally.refused
                if ended:
                    reading["failed"] += max(0, size - tally.read)
        try:
            blamed = await asyncio.to_thread(
                _in_db, context.sessions, lambda db: settle(db, run_id)
            )
        except Exception as error:  # left to the backlog's settle_ended
            logger.warning(
                "a sweep reading run was not settled",
                extra={"run_id": str(run_id), "error_type": type(error).__name__},
            )
            return None
        return f"{blamed}_failure" if blamed else None


async def _let_go(context: RunContext, run_id: uuid.UUID) -> None:
    """A run cut by the sweep's stop or its reading's bound: failed when still queued, then
    settled. Shielded from the cancellation that unwinds, an error swallowed (the backlog's
    settle_ended settles it later)."""
    from app.apply.agents import _release

    await _release(context, run_id)
    with contextlib.suppress(Exception):
        await asyncio.shield(
            asyncio.to_thread(_in_db, context.sessions, lambda db: settle(db, run_id))
        )


# --- the backlog -----------------------------------------------------------------------------


def _active(user_id: uuid.UUID | None = None) -> sa.Select[tuple[int]]:
    query = (
        sa.select(sa.func.count())
        .select_from(AgentRun)
        .where(AgentRun.agent == NAME, AgentRun.status.in_((RunStatus.queued, RunStatus.running)))
    )
    return query if user_id is None else query.where(AgentRun.user_id == user_id)


def paused(db: Session, user_id: uuid.UUID, now: datetime) -> bool:
    """Whether the person's last reading run failed for the credential, the provider or the
    worker (`failed_for`) less than BACKLOG_PAUSE before `now`: the next would fail the same
    way, so a revoked key or a usage limit is not tried again each minute. While the person's
    credential waits for the reset of a session or spend limit (agents A15), paused until then."""
    if limits.held_until(db, user_id, now) is not None:
        return True
    last = db.execute(
        sa.select(AgentRun.status, AgentRun.error, AgentRun.finished_at, AgentRun.created_at)
        .where(AgentRun.agent == NAME, AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(1)
    ).one_or_none()
    if last is None or last.status is not RunStatus.failed or failed_for(last.error) is None:
        return False
    return now - (last.finished_at or last.created_at) < BACKLOG_PAUSE


def start_backlog(db: Session, now: datetime) -> list[uuid.UUID]:
    """The runs of the backlog to queue now (module docstring), once every ended run is
    settled (`settle_ended`): none while BACKLOG_RUNS of the reader are queued or running; else
    one batch of the person whose last reading run is the oldest, among those with a posting to
    read, a credential, no reading run, no sweep running and no pause (`paused`); with none,
    the read again (`_reread`), then a batch of the career and culture reading (jobs J38,
    match.py `start`), whose runs count in BACKLOG_RUNS too. The caller commits, then queues
    them."""
    from app.jobs import match

    # One tick at a time decides, whatever the number of workers.
    db.execute(sa.select(sa.func.pg_advisory_xact_lock(0x6A6F_6252_6561_64)))
    settle_ended(db)
    match.settle_ended(db)
    if (db.scalar(_active()) or 0) + match.active(db) >= BACKLOG_RUNS:
        return []
    last = (
        sa.select(sa.func.max(AgentRun.created_at))
        .where(AgentRun.agent == NAME, AgentRun.user_id == Job.user_id)
        .scalar_subquery()
    )
    sweeping = sa.select(Sweep.user_id).where(Sweep.status == SweepStatus.running)
    people = db.execute(
        sa.select(Job.user_id, last.label("last"))
        .where(_unread(), Job.user_id.not_in(sweeping))
        .group_by(Job.user_id)
        .order_by(sa.nulls_first(last.asc()), Job.user_id)
    ).all()
    for person, _ in people:
        if (db.scalar(_active(person)) or 0) > 0 or paused(db, person, now):
            continue
        ids = list(
            db.scalars(
                sa.select(Job.id)
                .where(Job.user_id == person, _unread())
                .order_by(Job.created_at.desc(), Job.id)
                .limit(BATCH_MAX)
            )
        )
        made = begin(
            db, person, ids, now, None, runs.WorkflowRef("posting_reading", trigger="backlog")
        )
        if not isinstance(made, str):
            return [made[0]]
    return _reread(db, now) or match.start(db, now)


def _rereads_allowed(db: Session, user_id: uuid.UUID, now: datetime) -> bool:
    """Whether the person's backlog runs of the last 24 hours leave room for one more read
    again: fewer than REREAD_RUNS_PER_DAY, the last at least REREAD_EVERY before `now`."""
    runs_today, latest = db.execute(
        sa.select(sa.func.count(), sa.func.max(AgentRun.created_at)).where(
            AgentRun.agent == NAME,
            AgentRun.user_id == user_id,
            AgentRun.workflow_trigger == "backlog",
            AgentRun.created_at > now - timedelta(hours=24),
        )
    ).one()
    return runs_today < REREAD_RUNS_PER_DAY and (latest is None or now - latest >= REREAD_EVERY)


def _reread(db: Session, now: datetime) -> list[uuid.UUID]:
    """Jobs J35, with no posting left unread: one batch of a person's open postings read before
    the languages were read (`_stale`), newest first, within `_rereads_allowed`, for a person
    with a credential. They stay read (`read_at` kept), so a run that fails never makes them a
    full reading's; it counts and gives back attempts as for a posting never read, up to
    REREAD_ATTEMPTS_MAX, and a run that cannot start leaves them as they were."""
    last = (
        sa.select(sa.func.max(AgentRun.created_at))
        .where(AgentRun.agent == NAME, AgentRun.user_id == Job.user_id)
        .scalar_subquery()
    )
    sweeping = sa.select(Sweep.user_id).where(Sweep.status == SweepStatus.running)
    people = db.execute(
        sa.select(Job.user_id, sa.func.count().label("left"))
        .where(_stale(), Job.user_id.not_in(sweeping))
        .group_by(Job.user_id)
        .order_by(sa.nulls_first(sa.func.min(last).asc()), Job.user_id)
    ).all()
    for person, left in people:
        if (
            credentials.get(db, person) is None
            or (db.scalar(_active(person)) or 0) > 0
            or paused(db, person, now)
            or not _rereads_allowed(db, person, now)
        ):
            continue
        ids = list(
            db.scalars(
                sa.select(Job.id)
                .where(Job.user_id == person, _stale())
                .order_by(Job.created_at.desc(), Job.id)
                .limit(BATCH_MAX)
                .with_for_update(skip_locked=True)
            )
        )
        if not ids:
            continue
        flow = runs.WorkflowRef("posting_reading", trigger="backlog")
        made = begin(db, person, ids, now, None, flow, languages_only=True)
        if isinstance(made, str):
            continue
        logger.info(
            "open postings read again for their languages",
            extra={
                "user_id": str(person),
                "run_id": str(made[0]),
                "postings": made[1],
                "left": left - made[1],
            },
        )
        return [made[0]]
    return []


def _queue_down(db: Session, run_id: uuid.UUID, now: datetime) -> None:
    from app.jobs import match

    if runs.fail_queued(db, run_id, runs.QUEUE_DOWN, now):
        settle(db, run_id)
        match.settle(db, run_id)


async def tick(ctx: dict[str, Any]) -> int:
    """The worker's cron (agents queue): queue the backlog's next run as a run_agent job."""
    redis = ctx.get("redis")
    if redis is None:
        return 0
    sessions: sessionmaker[Session] = ctx["sessions"]
    clock: Callable[[], datetime] = ctx["clock"]
    started = await asyncio.to_thread(_in_db, sessions, lambda db: start_backlog(db, clock()))
    for run_id in started:
        try:
            await redis.enqueue_job(
                "run_agent",
                str(run_id),
                _job_id=queues.agent_run_job_id(run_id),
                _queue_name=queues.AGENTS,
            )
        except Exception as error:  # Redis gone between the commit and the queue
            logger.warning(
                "a posting reading run was not queued",
                extra={"run_id": str(run_id), "error_type": type(error).__name__},
            )
            await asyncio.to_thread(
                _in_db, sessions, lambda db, r=run_id: _queue_down(db, r, clock())
            )
    return len(started)


if importlib.util.find_spec("claude_agent_sdk") is not None:
    # The worker, which runs the tools: importing them registers them with the runner.
    from app.jobs import reader_tools as _tools  # noqa: F401
