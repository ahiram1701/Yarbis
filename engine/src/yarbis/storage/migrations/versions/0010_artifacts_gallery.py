"""Galeria de artefactos: fijar, enlace para compartir, permiso de IA y datos de las apps.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("artifacts") as batch:
        batch.add_column(sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("ai_allowed", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("share_token", sa.String(64), nullable=True))
        batch.create_index("ix_artifacts_share_token", ["share_token"], unique=True)
    op.create_table(
        "artifact_data",
        sa.Column(
            "artifact_id", sa.String(32), sa.ForeignKey("artifacts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("key", sa.String(200), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("artifact_data")
    with op.batch_alter_table("artifacts") as batch:
        batch.drop_index("ix_artifacts_share_token")
        batch.drop_column("share_token")
        batch.drop_column("ai_allowed")
        batch.drop_column("pinned")
