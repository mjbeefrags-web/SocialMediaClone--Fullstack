"""original tables

Creates users, posts and votes when they don't exist yet. Databases made by earlier versions of the
app already have them and are left as they are.

Revision ID: 2b2b307dfb67
Revises:
Create Date: 2026-05-31 17:07:54.109017
"""
import sqlalchemy as sa
from alembic import op

revision = "2b2b307dfb67"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    now = sa.text("now()")
    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("email", sa.String, nullable=False, unique=True),
            sa.Column("password", sa.String, nullable=False),
            sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=now),
        )
    if "posts" not in existing:
        op.create_table(
            "posts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("title", sa.String, nullable=False),
            sa.Column("content", sa.String, nullable=False),
            sa.Column("published", sa.Boolean, nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=now),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE")),
        )
    if "votes" not in existing:
        op.create_table(
            "votes",
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("post_id", sa.Integer, sa.ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
        )


def downgrade() -> None:
    raise NotImplementedError("This is the first version of the database.")
