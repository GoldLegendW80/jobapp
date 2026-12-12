"""The right to work a posting requires, read against the person's profile (jobs J47, issue #986;
SPEC-jobs.md, "The right to work"). `barrier` is pure: no database, no model, no clock.

A posting stands in the person's way (`barrier`) when it requires the right to work in a place and
offers no sponsorship, and the profile does not say the person may work there without it:

- a place is required by the posting's own signals (`signals.read`, `work_permit`: a requirement
  never sponsored nor arranged by the employer) or by the career and culture reading
  (`match.Permit`: the place, with a quote of the posting's text that names it, checked when
  stored), when that reading is of the posting's text now. The places of one quoted sentence are
  alternatives ("the right to work in the UK or the EU"): the person meets it with any of them;
- sponsorship is offered only when the signals hold `sponsorship` and no `no_sponsorship`: a
  silent or contradictory posting offers none;
- the person may work there when their entry for the place (an EU member state without one: the
  EU's, as `notices._entry` reads it) says `needs_sponsorship` false. No entry, or an entry that
  does not say, is not a yes: the posting waits for the person, never for a guess.

A posting that only says it does not sponsor visas stands in the way where the profile says the
person needs sponsorship in a country its location names (as the notice of `notices` warns); a
missing entry is not read there, since the location is not a requirement the posting states.

Full auto and the item a Full auto Like makes read it before the click (`app.apply.full_auto`,
`work_permit`); the posting's page names it first among the reading's gaps. The fit is not
changed: the person still sees, sorts and applies to the posting.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.apply.answers import posting_countries
from app.jobs import match, notices
from app.jobs import signals as texts
from app.jobs.models import Job


@dataclass(frozen=True)
class Barrier:
    place: str
    line: str  # the gap, one plain line written to the person


def _required(said: Iterable[texts.Signal], quoted: str | None) -> list[tuple[str, ...]]:
    """The requirements, each the places one sentence accepts, in the posting's order."""
    by_quote: dict[str, list[str]] = {}
    for signal in said:
        if signal.code == "work_permit" and signal.value:
            by_quote.setdefault(signal.quote, []).append(signal.value)
    found = [tuple(dict.fromkeys(places)) for places in by_quote.values()]
    # A place the signals read already keeps the alternatives of its sentence.
    if quoted and not any(quoted in places for places in found):
        found.append((quoted,))
    return found


def _may_work(person: notices.Person, place: str) -> bool:
    entry = notices._entry(person, place)
    return entry is not None and entry.needs_sponsorship is False


def _lacking(person: notices.Person, place: str) -> Barrier:
    entry = notices._entry(person, place)
    where = notices._place(place)
    if entry is None or entry.needs_sponsorship is None:
        line = f"Asks for the right to work in {where}, which your profile does not say you have"
    else:
        line = f"Asks for the right to work in {where} and offers no sponsorship, which you need"
    return Barrier(place, line)


def barrier(
    said: Iterable[texts.Signal],
    quoted: str | None,
    location: str | None,
    person: notices.Person,
) -> Barrier | None:
    """What stands in the way (module docstring), or None. `said` is the posting's signals,
    `quoted` the place the current reading quoted (None when it holds none or is not current)."""
    said = list(said)
    codes = {s.code for s in said}
    if "sponsorship" in codes and "no_sponsorship" not in codes:
        return None
    for places in _required(said, quoted):
        if not any(_may_work(person, place) for place in places):
            return _lacking(person, places[0])
    if "no_sponsorship" in codes:
        needs = notices._needs_sponsorship(person, posting_countries(location))
        if needs is not None:
            return Barrier(
                needs, f"Sponsors no visa, and you need sponsorship in {notices._place(needs)}"
            )
    return None


def of_job(job: Job, person: notices.Person) -> Barrier | None:
    """`barrier` of a posting as stored: its signals and the place its current reading quoted."""
    said, _ = notices._reading(job)
    read = match.reading(job.match)
    current = read is not None and match.is_current(read, job.posting_text)
    place = read.permit.place if current and read and read.permit else None
    return barrier(said, place, job.location, person)
