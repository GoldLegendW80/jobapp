"""Jobs: the attempts lost while the posting reader and the career and culture rating were shown
no batch (jobs J43, issue #894; SPEC-jobs.md, "Posting reader" and "Career and culture"). Each
read tool answered its whole batch in one text, which Claude Code saves to a file the agent cannot
open once it is longer than 50,000 characters: the model read nothing and its run ended done, so
each posting of the batch used an attempt. Such a run is the defect's mark: every attempt a run
that ended done counted on a posting it did not save comes back, once, with nobody's click:
- an open posting never read (`read_attempts`, the reader's runs that read everything);
- an open posting read before whose reading again for its languages (jobs J35, the reader's runs
  with `languages_only`) stored none (`read_attempts`, which both readings count);
- an open posting whose rating was tried and not stored for its current text (`match.attempts`,
  the rating's runs).
On a posting whose attempts were reset since (a card's page read, a new text to rate), the done
runs before the reset count too, so it may get back more than it lost, never below 0, a failed
run's attempt included.
A posting no longer open, a reading or a rating stored, and a posting a run holds (`read_run_id`,
`match.run`) are left as they are. Data only: no column, no index, so the release before this one
runs on it unchanged, and `downgrade()` gives nothing back again. `CONCERNED` counts the postings
it changes, read only.

Revision ID: 0056
Revises: 0055
Create Date: 2026-11-29
"""

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

OPEN = "jobs.status IN ('found', 'shortlisted')"


def _lost(agent: str, again: bool) -> str:
    """Each posting the runs of `agent` that ended done were given, and how many such runs."""
    languages_only = "= 'true'" if again else "IS DISTINCT FROM 'true'"
    return f"""
        SELECT given.job_id, count(*) AS runs
        FROM agent_runs AS run
        CROSS JOIN LATERAL jsonb_array_elements_text(run.input -> 'job_ids') AS given (job_id)
        WHERE run.agent = '{agent}'
          AND run.status = 'done'
          AND jsonb_typeof(run.input -> 'job_ids') = 'array'
          AND run.input ->> 'languages_only' {languages_only}
        GROUP BY given.job_id
    """  # noqa: S608, built from this file's constants only


UNREAD = (
    _lost("posting_reader", again=False),
    f"""{OPEN} AND jobs.read_run_id IS NULL AND jobs.read_attempts > 0
        AND jobs.read_at IS NULL""",
)
REREAD = (
    _lost("posting_reader", again=True),
    f"""{OPEN} AND jobs.read_run_id IS NULL AND jobs.read_attempts > 0
        AND jobs.read_at IS NOT NULL AND jobs.languages IS NULL""",
)
UNRATED = (
    _lost("jobs_match", again=False),
    f"""{OPEN} AND jsonb_typeof(jobs.match) = 'object' AND jobs.match -> 'run' IS NULL
        AND jsonb_typeof(jobs.match -> 'attempts') = 'number'
        AND (jobs.match ->> 'attempts')::int > 0
        AND jobs.match ->> 'tried' = encode(sha256(convert_to(jobs.posting_text, 'UTF8')), 'hex')
        AND jobs.match ->> 'text' IS DISTINCT FROM jobs.match ->> 'tried'""",
)
READ_BACK = "read_attempts = greatest(jobs.read_attempts - lost.runs, 0)"
RATING_BACK = (
    "match = jsonb_set(jobs.match, '{attempts}', "
    "to_jsonb(greatest((jobs.match ->> 'attempts')::int - lost.runs, 0)))"
)
_ONE = "SELECT jobs.id FROM jobs JOIN ({}) AS lost ON jobs.id::text = lost.job_id WHERE {}"
_ALL = " UNION ".join(_ONE.format(lost, kept) for lost, kept in (UNREAD, REREAD, UNRATED))
CONCERNED = f"SELECT count(*) FROM ({_ALL}) AS concerned"  # noqa: S608, this file's constants


def upgrade() -> None:
    for (lost, kept), back in ((UNREAD, READ_BACK), (REREAD, READ_BACK), (UNRATED, RATING_BACK)):
        op.execute(
            f"UPDATE jobs SET {back} FROM ({lost}) AS lost "  # noqa: S608, this file's constants
            f"WHERE jobs.id::text = lost.job_id AND {kept}"
        )


def downgrade() -> None:
    pass
