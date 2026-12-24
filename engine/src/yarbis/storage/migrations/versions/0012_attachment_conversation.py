"""Chat temporal al que se subio cada adjunto: se borra con el aunque no llegara a enviarse.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("temporary_in", sa.String(32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("attachments") as batch:
        batch.drop_column("temporary_in")
