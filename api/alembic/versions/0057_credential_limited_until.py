"""Agents: a credential's Claude session or spend limit (agents A15, issue #982; SPEC-agents.md,
"A15"). `model_credentials.limited_until` is when the limit the provider announced resets (or the
end of the app's own back off when it announced none), `limited_backoff_s` the back off used, null
after an announced reset. Expand only: two nullable columns the release before this one neither
reads nor writes. No backfill: the next limit a run meets writes them.

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_credentials", sa.Column("limited_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("model_credentials", sa.Column("limited_backoff_s", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("model_credentials", "limited_backoff_s")
    op.drop_column("model_credentials", "limited_until")
