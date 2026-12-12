"""Memoria a largo plazo con busqueda de texto completo (FTS5).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memories",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tags", sa.String(400), nullable=False, server_default=""),
        sa.Column("source", sa.String(50), nullable=False, server_default="agent"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    # Indice FTS5 "external content" sincronizado con triggers.
    op.execute(
        "CREATE VIRTUAL TABLE memories_fts USING fts5("
        "content, tags, content='memories', content_rowid='id', tokenize='unicode61 remove_diacritics 2')"
    )
    op.execute(
        "CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN "
        "INSERT INTO memories_fts(rowid, content, tags) VALUES (new.id, new.content, new.tags); END"
    )
    op.execute(
        "CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN "
        "INSERT INTO memories_fts(memories_fts, rowid, content, tags) "
        "VALUES ('delete', old.id, old.content, old.tags); END"
    )
    op.execute(
        "CREATE TRIGGER memories_au AFTER UPDATE ON memories BEGIN "
        "INSERT INTO memories_fts(memories_fts, rowid, content, tags) "
        "VALUES ('delete', old.id, old.content, old.tags); "
        "INSERT INTO memories_fts(rowid, content, tags) VALUES (new.id, new.content, new.tags); END"
    )


def downgrade() -> None:
    for trigger in ("memories_ai", "memories_ad", "memories_au"):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    op.execute("DROP TABLE IF EXISTS memories_fts")
    op.drop_table("memories")
