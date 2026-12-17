"""Indice de texto de los adjuntos largos (para buscar y leer por partes).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-17
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE VIRTUAL TABLE attachment_fts USING fts5("
        "chunk, attachment_id UNINDEXED, pos UNINDEXED, tokenize='unicode61 remove_diacritics 2')"
    )


def downgrade() -> None:
    op.execute("DROP TABLE attachment_fts")
