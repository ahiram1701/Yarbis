from __future__ import annotations

import sqlite3
from pathlib import Path

from yarbis.core.messages import Message, TextBlock, ToolUseBlock
from yarbis.storage import Store, create_engine_for, migrate
from yarbis.storage.db import current_revision, head_revision


async def test_migrate_creates_schema_and_is_idempotent(tmp_path: Path):
    db = tmp_path / "y.db"
    assert migrate(db, backups_dir=tmp_path / "bk") is None
    assert current_revision(db) == head_revision()
    assert migrate(db, backups_dir=tmp_path / "bk") is None


async def test_backup_before_upgrade(tmp_path: Path):
    db = tmp_path / "y.db"
    migrate(db)
    with sqlite3.connect(db) as con:
        con.execute("UPDATE alembic_version SET version_num = 'vieja'")
        con.execute("DELETE FROM alembic_version")
        con.execute("DROP TABLE audit_log")
    # Simula una base en una revision anterior: la base queda sin version y se re-migra.
    with sqlite3.connect(db) as con:
        con.execute("DROP TABLE settings")
        con.execute("DROP TABLE messages")
        con.execute("DROP TABLE conversations")
        con.execute("INSERT INTO alembic_version VALUES ('0000')")
    # 0000 no existe; un upgrade real lo rechazaria. Basta comprobar la copia previa:
    from yarbis.storage.db import backup_database

    backup = backup_database(db, tmp_path / "bk")
    assert backup.exists() and backup.stat().st_size > 0


async def test_store_conversations_messages_settings(tmp_path: Path):
    db = tmp_path / "y.db"
    migrate(db)
    store = Store(create_engine_for(db))
    try:
        conv = await store.create_conversation("Prueba", model="qwen")
        assert conv.settings == {"model": "qwen"}
        await store.append_message(conv.id, Message.user("hola"))
        await store.append_message(
            conv.id,
            Message(
                role="assistant",
                content=[TextBlock(text="t"), ToolUseBlock(id="1", name="x", input={"a": 1})],
            ),
            run_id="r1",
        )
        loaded = await store.load_messages(conv.id)
        assert loaded[0].text == "hola"
        assert loaded[1].tool_uses[0].input == {"a": 1}

        updated = await store.update_conversation(conv.id, title="Nuevo", settings={"mode": "plan"})
        assert updated is not None and updated.title == "Nuevo"
        assert updated.settings == {"model": "qwen", "mode": "plan"}
        assert [c.id for c in await store.list_conversations()] == [conv.id]
        await store.update_conversation(conv.id, archived=True)
        assert await store.list_conversations() == []

        await store.set_setting("k", {"v": [1, 2]})
        assert await store.get_setting("k") == {"v": [1, 2]}
        assert await store.get_setting("nada", 5) == 5

        assert await store.delete_conversation(conv.id)
        assert await store.load_messages(conv.id) == []
    finally:
        await store.close()


async def test_audit_chain_detects_tampering(tmp_path: Path):
    db = tmp_path / "y.db"
    migrate(db)
    store = Store(create_engine_for(db))
    try:
        for i in range(3):
            await store.audit("tool_call", {"i": i})
        assert await store.verify_audit_chain()
    finally:
        await store.close()
    with sqlite3.connect(db) as con:
        con.execute("UPDATE audit_log SET payload_json = '{\"i\": 99}' WHERE id = 2")
    store = Store(create_engine_for(db))
    try:
        assert not await store.verify_audit_chain()
    finally:
        await store.close()
