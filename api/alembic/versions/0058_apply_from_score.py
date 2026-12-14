"""Apply: "Apply by itself from a combined score" (apply A48, issue #1021; SPEC-apply.md, "Modes").

`apply_settings` gains `score_apply_from` (the threshold), `score_apply_since` (set while the
setting is on, null when off: off for every account) and `score_due_at` (a search or a rating
asks the next apply tick to look). `apply_score_starts` keeps one row per posting the path looked
at, so a posting starts at most once by it. `apply_authorisation_kind` gains `full_auto_score`.

Expand only: nullable columns, a new table and a new enum value (IF NOT EXISTS), which the
release before this one neither reads nor writes. The downgrade deletes the rows of the new kind
and makes the type again without it (Postgres cannot drop an enum value), as 0030 did.

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

VALUE = "full_auto_score"
CHECK = "ck_apply_authorisations_kind_matches_subject"


def upgrade() -> None:
    op.execute(f"ALTER TYPE apply_authorisation_kind ADD VALUE IF NOT EXISTS '{VALUE}'")
    op.add_column("apply_settings", sa.Column("score_apply_from", sa.SmallInteger(), nullable=True))
    op.add_column(
        "apply_settings",
        sa.Column("score_apply_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "apply_settings", sa.Column("score_due_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_apply_settings_score_apply_from_range",
        "apply_settings",
        "score_apply_from IS NULL OR score_apply_from BETWEEN 0 AND 100",
    )
    op.create_table(
        "apply_score_starts",
        sa.Column("user_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("posting_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column("threshold", sa.SmallInteger(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("application_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="ck_apply_score_starts_score_range"),
        sa.CheckConstraint(
            "threshold BETWEEN 0 AND 100", name="ck_apply_score_starts_threshold_range"
        ),
        sa.CheckConstraint("outcome <> ''", name="ck_apply_score_starts_outcome_not_empty"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_apply_score_starts_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["jobs.id"],
            name="fk_apply_score_starts_posting_id_jobs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "posting_id", name="pk_apply_score_starts"),
    )
    op.create_index(
        "ix_apply_score_starts_application_id", "apply_score_starts", ["application_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_apply_score_starts_application_id", table_name="apply_score_starts")
    op.drop_table("apply_score_starts")
    op.drop_constraint("ck_apply_settings_score_apply_from_range", "apply_settings", type_="check")
    op.drop_column("apply_settings", "score_due_at")
    op.drop_column("apply_settings", "score_apply_since")
    op.drop_column("apply_settings", "score_apply_from")
    kept = [
        label
        for label in op.get_bind()
        .execute(
            sa.text(
                "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                "WHERE t.typname = 'apply_authorisation_kind' ORDER BY e.enumsortorder"
            )
        )
        .scalars()
        if label != VALUE
    ]
    op.execute("DELETE FROM apply_authorisations WHERE kind::text = 'full_auto_score'")
    op.execute(f"ALTER TABLE apply_authorisations DROP CONSTRAINT {CHECK}")
    op.execute("ALTER TYPE apply_authorisation_kind RENAME TO apply_authorisation_kind_0058")
    labels = ", ".join(f"'{label}'" for label in kept)
    op.execute(f"CREATE TYPE apply_authorisation_kind AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE apply_authorisations ALTER COLUMN kind TYPE apply_authorisation_kind "
        "USING kind::text::apply_authorisation_kind"
    )
    op.execute("DROP TYPE apply_authorisation_kind_0058")
    op.execute(
        f"ALTER TABLE apply_authorisations ADD CONSTRAINT {CHECK} "
        "CHECK ((kind = 'profile_section') = (site_run_id IS NOT NULL))"
    )
