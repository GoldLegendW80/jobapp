"""Notifications on the person's devices (UI28): this server's key pair, the devices, each
person's choice, what they were told of, and the messages still to be sent. Expand only: new
tables that nothing older reads or writes.

Revision ID: 0059
Revises: 0058
Create Date: 2027-01-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def _uuid(name: str, **more: object) -> sa.Column:
    return sa.Column(name, pg.UUID(as_uuid=True), nullable=False, **more)


def _at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _goes_with(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{parent}.id"], name=f"fk_{table}_{column}_{parent}", ondelete="CASCADE"
    )


def upgrade() -> None:
    op.create_table(
        "push_keys",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("public_key", pg.BYTEA(), nullable=False),
        sa.Column("private_encrypted", pg.BYTEA(), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        _at("created_at"),
        sa.CheckConstraint("id = 1", name="ck_push_keys_one_row"),
        sa.CheckConstraint("octet_length(public_key) = 65", name="ck_push_keys_public_key_length"),
        sa.PrimaryKeyConstraint("id", name="pk_push_keys"),
    )
    op.create_table(
        "push_devices",
        _uuid("id", server_default=sa.text("gen_random_uuid()")),
        _uuid("user_id"),
        _uuid("session_id"),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", pg.BYTEA(), nullable=False),
        sa.Column("auth", pg.BYTEA(), nullable=False),
        _at("created_at"),
        _at("seen_at"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(endpoint) BETWEEN 1 AND 1024", name="ck_push_devices_endpoint_length"
        ),
        sa.CheckConstraint("octet_length(p256dh) = 65", name="ck_push_devices_p256dh_length"),
        sa.CheckConstraint("octet_length(auth) = 16", name="ck_push_devices_auth_length"),
        _goes_with("push_devices", "user_id", "users"),
        _goes_with("push_devices", "session_id", "sessions"),
        sa.PrimaryKeyConstraint("id", name="pk_push_devices"),
        sa.UniqueConstraint("endpoint", name="uq_push_devices_endpoint"),
    )
    op.create_index("ix_push_devices_user_id", "push_devices", ["user_id"])
    op.create_index("ix_push_devices_session_id", "push_devices", ["session_id"])
    op.create_table(
        "push_settings",
        _uuid("user_id"),
        _at("since"),
        sa.Column("seeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("kinds_off", pg.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'")),
        _goes_with("push_settings", "user_id", "users"),
        sa.PrimaryKeyConstraint("user_id", name="pk_push_settings"),
    )
    op.create_table(
        "push_told",
        _uuid("user_id"),
        sa.Column("key", sa.Text(), nullable=False),
        _at("at"),
        _goes_with("push_told", "user_id", "users"),
        sa.PrimaryKeyConstraint("user_id", "key", name="pk_push_told"),
    )
    op.create_table(
        "push_messages",
        _uuid("id", server_default=sa.text("gen_random_uuid()")),
        _uuid("device_id"),
        sa.Column("tag", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("urgent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("tries", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
        _at("created_at"),
        _at("next_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 1 AND 120", name="ck_push_messages_title_length"
        ),
        sa.CheckConstraint("char_length(body) <= 400", name="ck_push_messages_body_length"),
        sa.CheckConstraint(
            "path LIKE '/%' AND path NOT LIKE '//%'", name="ck_push_messages_path_in_the_app"
        ),
        _goes_with("push_messages", "device_id", "push_devices"),
        sa.PrimaryKeyConstraint("id", name="pk_push_messages"),
    )
    op.create_index("ix_push_messages_next_at", "push_messages", ["next_at"])
    op.create_index("ix_push_messages_device_id", "push_messages", ["device_id"])


def downgrade() -> None:
    op.drop_table("push_messages")
    op.drop_table("push_told")
    op.drop_table("push_settings")
    op.drop_table("push_devices")
    op.drop_table("push_keys")
