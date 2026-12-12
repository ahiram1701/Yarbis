"""Acceso a datos: conversaciones, mensajes, ajustes y auditoria encadenada."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from yarbis.core.messages import ContentBlock, Message
from yarbis.storage.models import AuditRow, ConversationRow, MemoryRow, MessageRow, SettingRow, utcnow

_BLOCKS = TypeAdapter(list[ContentBlock])
GENESIS_HASH = "0" * 64


class ConversationInfo(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    archived: bool = False
    settings: dict[str, Any] = {}


class MemoryEntry(BaseModel):
    id: int
    content: str
    tags: list[str] = []
    source: str = "agent"
    created_at: datetime


def _memory(row: MemoryRow) -> MemoryEntry:
    tags = [t for t in row.tags.split(",") if t]
    return MemoryEntry(
        id=row.id, content=row.content, tags=tags, source=row.source, created_at=row.created_at
    )


def _fts_query(query: str) -> str:
    """Convierte texto libre en una consulta FTS5 segura (terminos entre comillas, OR)."""
    terms = [t.replace('"', "") for t in query.split() if t.strip('"')]
    return " OR ".join(f'"{t}"*' for t in terms)


class AuditEntry(BaseModel):
    id: int
    created_at: datetime
    kind: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str


def _info(row: ConversationRow) -> ConversationInfo:
    return ConversationInfo(
        id=row.id,
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
        archived=row.archived,
        settings=json.loads(row.settings_json or "{}"),
    )


def _audit_hash(prev_hash: str, kind: str, payload_json: str) -> str:
    return hashlib.sha256(f"{prev_hash}|{kind}|{payload_json}".encode()).hexdigest()


class Store:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._session = async_sessionmaker(engine, expire_on_commit=False)

    async def close(self) -> None:
        await self.engine.dispose()

    # ----------------------------------------------------------- conversaciones

    async def create_conversation(
        self, title: str = "Nueva conversacion", **settings: Any
    ) -> ConversationInfo:
        row = ConversationRow(id=uuid.uuid4().hex, title=title[:200], settings_json=json.dumps(settings))
        async with self._session.begin() as session:
            session.add(row)
        return _info(row)

    async def get_conversation(self, conversation_id: str) -> ConversationInfo | None:
        async with self._session() as session:
            row = await session.get(ConversationRow, conversation_id)
            return _info(row) if row else None

    async def list_conversations(
        self, *, include_archived: bool = False, limit: int = 200
    ) -> list[ConversationInfo]:
        query = select(ConversationRow).order_by(ConversationRow.updated_at.desc()).limit(limit)
        if not include_archived:
            query = query.where(ConversationRow.archived.is_(False))
        async with self._session() as session:
            return [_info(row) for row in (await session.scalars(query)).all()]

    async def update_conversation(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        archived: bool | None = None,
        settings: dict[str, Any] | None = None,
    ) -> ConversationInfo | None:
        async with self._session.begin() as session:
            row = await session.get(ConversationRow, conversation_id)
            if row is None:
                return None
            if title is not None:
                row.title = title[:200]
            if archived is not None:
                row.archived = archived
            if settings is not None:
                merged = json.loads(row.settings_json or "{}") | settings
                row.settings_json = json.dumps(merged)
            row.updated_at = utcnow()
            return _info(row)

    async def delete_conversation(self, conversation_id: str) -> bool:
        async with self._session.begin() as session:
            await session.execute(delete(MessageRow).where(MessageRow.conversation_id == conversation_id))
            result = await session.execute(
                delete(ConversationRow).where(ConversationRow.id == conversation_id)
            )
            return bool(result.rowcount)  # type: ignore[attr-defined]

    # ---------------------------------------------------------------- mensajes

    async def load_messages(self, conversation_id: str) -> list[Message]:
        query = (
            select(MessageRow).where(MessageRow.conversation_id == conversation_id).order_by(MessageRow.seq)
        )
        async with self._session() as session:
            rows = (await session.scalars(query)).all()
        return [
            Message(role=row.role, content=_BLOCKS.validate_json(row.content_json))  # type: ignore[arg-type]
            for row in rows
        ]

    async def append_message(self, conversation_id: str, message: Message, run_id: str | None = None) -> None:
        content = _BLOCKS.dump_json(message.content).decode()
        async with self._session.begin() as session:
            next_seq = await session.scalar(
                select(func.coalesce(func.max(MessageRow.seq), 0) + 1).where(
                    MessageRow.conversation_id == conversation_id
                )
            )
            session.add(
                MessageRow(
                    conversation_id=conversation_id,
                    seq=int(next_seq or 1),
                    run_id=run_id,
                    role=message.role,
                    content_json=content,
                )
            )
            await session.execute(
                update(ConversationRow)
                .where(ConversationRow.id == conversation_id)
                .values(updated_at=utcnow())
            )

    # ----------------------------------------------------------------- ajustes

    async def get_setting(self, key: str, default: Any = None) -> Any:
        async with self._session() as session:
            row = await session.get(SettingRow, key)
            return json.loads(row.value_json) if row else default

    async def set_setting(self, key: str, value: Any) -> None:
        async with self._session.begin() as session:
            row = await session.get(SettingRow, key)
            payload = json.dumps(value, ensure_ascii=False)
            if row is None:
                session.add(SettingRow(key=key, value_json=payload))
            else:
                row.value_json = payload

    # --------------------------------------------------------------- auditoria

    # ---------------------------------------------------------------- memoria

    async def add_memory(
        self, content: str, tags: list[str] | None = None, source: str = "agent"
    ) -> MemoryEntry:
        clean_tags = ",".join(sorted({t.strip().lower() for t in tags or [] if t.strip()}))
        async with self._session.begin() as session:
            row = MemoryRow(content=content.strip(), tags=clean_tags, source=source)
            session.add(row)
            await session.flush()
            return _memory(row)

    async def search_memories(self, query: str, limit: int = 10) -> list[MemoryEntry]:
        fts = _fts_query(query)
        async with self._session() as session:
            if not fts:
                rows = await session.scalars(select(MemoryRow).order_by(MemoryRow.id.desc()).limit(limit))
                return [_memory(r) for r in rows]
            ids = [
                r[0]
                for r in await session.execute(
                    text("SELECT rowid FROM memories_fts WHERE memories_fts MATCH :q ORDER BY rank LIMIT :n"),
                    {"q": fts, "n": limit},
                )
            ]
            if not ids:
                return []
            rows = {r.id: r for r in await session.scalars(select(MemoryRow).where(MemoryRow.id.in_(ids)))}
            return [_memory(rows[i]) for i in ids if i in rows]

    async def list_memories(self, limit: int = 200) -> list[MemoryEntry]:
        return await self.search_memories("", limit)

    async def delete_memory(self, memory_id: int) -> bool:
        async with self._session.begin() as session:
            result = await session.execute(delete(MemoryRow).where(MemoryRow.id == memory_id))
            return bool(result.rowcount)  # type: ignore[attr-defined]

    async def audit(self, kind: str, payload: dict[str, Any]) -> AuditEntry:
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        async with self._session.begin() as session:
            last = await session.scalar(select(AuditRow).order_by(AuditRow.id.desc()).limit(1))
            prev = last.hash if last else GENESIS_HASH
            row = AuditRow(
                kind=kind,
                payload_json=payload_json,
                prev_hash=prev,
                hash=_audit_hash(prev, kind, payload_json),
            )
            session.add(row)
            await session.flush()
            return AuditEntry(
                id=row.id,
                created_at=row.created_at,
                kind=kind,
                payload=payload,
                prev_hash=prev,
                hash=row.hash,
            )

    async def audit_entries(self, limit: int = 200) -> list[AuditEntry]:
        async with self._session() as session:
            rows = (await session.scalars(select(AuditRow).order_by(AuditRow.id.desc()).limit(limit))).all()
        return [
            AuditEntry(
                id=r.id,
                created_at=r.created_at,
                kind=r.kind,
                payload=json.loads(r.payload_json),
                prev_hash=r.prev_hash,
                hash=r.hash,
            )
            for r in rows
        ]

    async def verify_audit_chain(self) -> bool:
        async with self._session() as session:
            rows = (await session.scalars(select(AuditRow).order_by(AuditRow.id))).all()
        prev = GENESIS_HASH
        for row in rows:
            if row.prev_hash != prev or row.hash != _audit_hash(prev, row.kind, row.payload_json):
                return False
            prev = row.hash
        return True
