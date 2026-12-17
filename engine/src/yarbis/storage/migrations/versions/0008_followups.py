"""Seguimientos por conversacion (Yarbis vuelve a un chat cuando toca).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "followups",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "conversation_id",
            sa.String(32),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("repeat_minutes", sa.Integer(), nullable=True),
        sa.Column("until_at", sa.DateTime(), nullable=True),
        sa.Column("until_done", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(10), nullable=False, server_default="user"),
        sa.Column("status", sa.String(10), nullable=False, server_default="active"),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_result", sa.String(10), nullable=True),
        sa.Column("runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_followups_conversation_id", "followups", ["conversation_id"])
    op.create_index("ix_followups_status_due", "followups", ["status", "due_at"])


def downgrade() -> None:
    op.drop_index("ix_followups_status_due", "followups")
    op.drop_index("ix_followups_conversation_id", "followups")
    op.drop_table("followups")
