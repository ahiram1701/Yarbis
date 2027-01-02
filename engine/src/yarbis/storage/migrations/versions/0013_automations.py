"""Automatizaciones por eventos: las reglas y la cola de lo que ha pasado.

Revision ID: 0013
Revises: 0012
Create Date: 2027-01-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "automations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("spec_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(10), nullable=False, server_default="user"),
        sa.Column("conversation_id", sa.String(32), nullable=True),
        sa.Column("cursor_json", sa.Text(), nullable=True),
        sa.Column("secret_hash", sa.String(64), nullable=True),
        sa.Column("next_check_at", sa.DateTime(), nullable=True),
        sa.Column("last_fired_at", sa.DateTime(), nullable=True),
        sa.Column("last_result", sa.String(20), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "automation_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "automation_id",
            sa.String(32),
            sa.ForeignKey("automations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("summary", sa.String(300), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("batch", sa.String(32), nullable=True),
        sa.Column("run_id", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_automation_events_key", "automation_events", ["automation_id", "dedupe_key"], unique=True
    )
    op.create_index("ix_automation_events_status", "automation_events", ["status"])


def downgrade() -> None:
    op.drop_index("ix_automation_events_status", "automation_events")
    op.drop_index("ix_automation_events_key", "automation_events")
    op.drop_table("automation_events")
    op.drop_table("automations")
