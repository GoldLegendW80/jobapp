"""No second application to the same job (apply A44, issue #985).

Production, 2026-11-29 to 12-09: one job applied to twice under two spellings of its employer
("United Media" and "Unitedmedia"), and the same title at the same employer twice on one day under
two postings, the first still under way. A2's `same_role` reads only a sent one and keeps the
spaces between a name's words; the Like's `same_role_live` read only one under way.

Two postings are the same job when one of their keys is shared (`keys`):
- the name key: the employer (`guardrails.company_key`: case, accents, punctuation and trailing
  legal forms aside) and the title (`guardrails.title_key`: the same, and gender markers aside),
  each with its spaces taken out, so "United Media" is "Unitedmedia" and "Data Engineer (H/F)" is
  "Data engineer"; none when the employer is not stated (empty, or "Employer not stated");
- J25's key of one job across boards (`posting_titles.cross_key`: the employer without its
  generic words, the cleaned title, the same place), when both postings have one.

`other` is the person's application to the same job on another posting, the oldest first: not a
rehearsal, and under way (any state but an end) or sent (`submitted`, `submit_unknown`) in the
last `guardrails.SAME_ROLE_DAYS` days. The caller holds the person's apply lock, so two starts at
once see each other. What it does with one is the start's (`service.plan`): a Like refuses it
(`same_job`, in Full auto and Review first alike), a click of the person (the Apply button, Review
first from it, Apply myself, a relaunch, Apply to the selected postings) is warned and goes on
(owner, 2026-11-29: warn, never add a confirmation).

Declared open points (each toward a second application): one job under two titles ("ML
Engineer" and "Machine Learning Engineer", a French and an English title) unless J25's key links
them; a title or employer written only in another script than Latin (no name key); a posting
whose employer is not stated. The other side: one employer's two openings of one title in two
places are one job, as for A2's `same_role`.
"""

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.apply import guardrails, states
from app.apply.models import ENDED, Application
from app.jobs import posting_titles
from app.jobs.models import Job

CODE = "same_job"

Key = tuple[str, ...]


def name_key(company: str | None, title: str | None) -> Key | None:
    """The employer and the title, spaces aside (module docstring); None when either is empty or
    the employer is not stated."""
    if posting_titles.stated(company) is None:
        return None
    employer = guardrails.company_key(company or "").replace(" ", "")
    role = guardrails.title_key(title or "").replace(" ", "")
    if not employer or not role:
        return None
    return ("name", employer, role)


def keys(company: str | None, title: str | None, location: str | None) -> frozenset[Key]:
    """Every key of a posting (module docstring): two postings sharing one are the same job."""
    found: set[Key] = set()
    named = name_key(company, title)
    if named is not None:
        found.add(named)
    cross = posting_titles.cross_key(company, title or "", location)
    if cross is not None:
        found.add(("j25", *cross))
    return frozenset(found)


def keys_of(posting: Job) -> frozenset[Key]:
    return keys(posting.company, posting.title, posting.location)


def role_keys(company: str | None, title: str | None, location: str | None) -> frozenset[Key]:
    """`keys` and A2's own key of the same role, which also joins two postings whose employer is
    not stated: the Like's `same_role_live` and the bulk's read both, as before A44."""
    a2 = ("role", guardrails.company_key(company or ""), guardrails.title_key(title or ""))
    return keys(company, title, location) | {a2}


def other(db: Session, user_id: uuid.UUID, posting: Job, now: datetime) -> uuid.UUID | None:
    """The person's application to the same job as `posting` on another posting (module
    docstring), or None."""
    mine = keys_of(posting)
    if not mine:
        return None
    since = now - timedelta(days=guardrails.SAME_ROLE_DAYS)
    rows = db.execute(
        sa.select(Application.id, Job.company, Job.title, Job.location)
        .join(Job, sa.and_(Job.id == Application.posting_id, Job.user_id == Application.user_id))
        .where(
            Application.user_id == user_id,
            Application.posting_id != posting.id,
            Application.dry_run.is_(False),
            Application.state.not_in(ENDED),
            sa.or_(
                Application.state.not_in(states.CLICKED),
                Application.submitted_at.is_(None),
                Application.submitted_at >= since,
            ),
        )
        .order_by(Application.created_at, Application.id)
    ).all()
    for application_id, company, title, location in rows:
        if keys(company, title, location) & mine:
            return application_id
    return None
