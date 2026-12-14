"""Color y emoji de cada proyecto (se ven en la barra lateral y en el chat).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("color", sa.String(7), nullable=False, server_default=""))
        batch.add_column(sa.Column("emoji", sa.String(16), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("emoji")
        batch.drop_column("color")
