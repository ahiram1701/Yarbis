"""Acceso a datos: conversaciones, mensajes, ajustes y auditoria encadenada."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import CursorResult, delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from yarbis.core.messages import ContentBlock, Message
from yarbis.storage.automations import AutomationQueries
from yarbis.storage.models import (
    ArtifactDataRow,
    ArtifactRow,
    ArtifactVersionRow,
    AttachmentRow,
    AuditRow,
    ConversationRow,
    FollowupRow,
    MemoryRow,
    MemoryVectorRow,
    MessageRow,
    NotificationRow,
    ProjectFileRow,
    ProjectRow,
    SettingRow,
    SummaryRow,
    utcnow,
)

_BLOCKS = TypeAdapter(list[ContentBlock])
GENESIS_HASH = "0" * 64


class ConversationInfo(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    archived: bool = False
    settings: dict[str, Any] = {}
    preview: str = ""
    """Comienzo del ultimo mensaje con texto (solo en el listado)."""
    running: bool = False
    """Hay una ejecucion en curso (solo en el listado)."""
    next_followup_at: datetime | None = None
    """Proximo seguimiento activo (solo en el listado)."""


PREVIEW_CHARS = 90


_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_MARKS = re.compile(r"(\*\*|__|~~|`{1,3}|^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+)", re.MULTILINE)


def _plain_markdown(text: str) -> str:
    """Markdown basico a texto plano (enlaces, negritas, codigo, titulos y listas)."""
    return _MD_MARKS.sub("", _MD_LINK.sub(r"\1", text))


class SearchHit(BaseModel):
    """Resultado de busqueda: una conversacion y, si coincide un mensaje, un fragmento."""

    conversation_id: str
    title: str
    role: str | None = None
    snippet: str = ""
    archived: bool = False


SNIPPET_CHARS = 120


def _fold(text: str) -> str:
    """Minusculas y sin tildes, para buscar sin importar acentos ni mayusculas."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _snippet(text: str, query: str) -> str | None:
    """Fragmento de `text` alrededor de la primera coincidencia de `query` (None si no hay)."""
    flat = " ".join(_plain_markdown(text).split())
    # Se pliega caracter a caracter (uno por uno) para que las posiciones coincidan con `flat`.
    folded = "".join((_fold(c) or c)[:1] for c in flat)
    at = folded.find(_fold(query))
    if at < 0:
        return None
    start = max(0, at - SNIPPET_CHARS // 3)
    # Empezar en una palabra entera (no a media palabra).
    space = flat.rfind(" ", 0, start)
    if start and space >= 0 and start - space < 20:
        start = space + 1
    elif start and space < 0:
        start = 0
    end = min(len(flat), start + SNIPPET_CHARS)
    return ("…" if start else "") + flat[start:end].strip() + ("…" if end < len(flat) else "")


_TRIGGER = re.compile(
    r"^\[Seguimiento #\d+ · ([^\]]+)\] (.*?)(?:\n\n\(Seguimiento automatico:.*)?$", re.DOTALL
)


def _preview(content_json: str) -> str:
    try:
        blocks = _BLOCKS.validate_json(content_json)
    except ValueError:
        return ""
    raw = " ".join(b.text for b in blocks if b.type == "text")
    trigger = _TRIGGER.match(raw)
    if trigger:  # mensaje disparador de un seguimiento: solo lo que importa
        raw = f"Seguimiento · {trigger.group(1)}: {trigger.group(2)}"
    text = _plain_markdown(raw)
    text = " ".join(text.split())
    return text if len(text) <= PREVIEW_CHARS else text[: PREVIEW_CHARS - 1].rstrip() + "…"


FollowupKind = Literal["remind", "check", "continue"]
FOLLOWUP_FIELDS = frozenset(
    {
        "instruction",
        "kind",
        "due_at",
        "repeat_minutes",
        "until_at",
        "until_done",
        "status",
        "last_run_at",
        "last_result",
        "runs",
    }
)


class FollowupInfo(BaseModel):
    """Seguimiento de una conversacion (ver yarbis.followups)."""

    id: int
    conversation_id: str
    instruction: str
    kind: FollowupKind
    due_at: datetime
    repeat_minutes: int | None = None
    until_at: datetime | None = None
    until_done: bool = False
    created_by: Literal["user", "yarbis"] = "user"
    status: Literal["active", "done", "cancelled"] = "active"
    last_run_at: datetime | None = None
    last_result: Literal["reported", "silent", "failed"] | None = None
    runs: int = 0
    created_at: datetime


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


class NotificationInfo(BaseModel):
    id: int
    kind: str
    title: str
    body: str
    conversation_id: str | None
    run_id: str | None
    request_id: str | None
    read: bool
    created_at: datetime


class ArtifactInfo(BaseModel):
    id: str
    conversation_id: str
    title: str
    kind: str
    version: int
    updated_at: datetime
    pinned: bool = False
    shared: bool = False
    ai_allowed: bool = False
    conversation_title: str | None = None


class ArtifactDetail(ArtifactInfo):
    content: str
    versions: list[int]


class AttachmentInfo(BaseModel):
    id: str
    sha256: str
    name: str
    media_type: str
    size: int
    text_chars: int | None = None
    created_at: datetime


class ProjectInfo(BaseModel):
    id: str
    name: str
    instructions: str = ""
    workspace: str | None = None
    color: str = ""
    emoji: str = ""
    created_at: datetime
    updated_at: datetime
    files: list[AttachmentInfo] = []


class KnowledgeHit(BaseModel):
    text: str
    attachment_id: str
    name: str


class AttachmentHit(BaseModel):
    text: str
    pos: int


def _attachment(row: AttachmentRow) -> AttachmentInfo:
    return AttachmentInfo(
        id=row.id,
        sha256=row.sha256,
        name=row.name,
        media_type=row.media_type,
        size=row.size,
        text_chars=row.text_chars,
        created_at=row.created_at,
    )


def _project(row: ProjectRow, files: list[AttachmentInfo]) -> ProjectInfo:
    return ProjectInfo(
        id=row.id,
        name=row.name,
        instructions=row.instructions,
        workspace=row.workspace,
        color=row.color or "",
        emoji=row.emoji or "",
        created_at=row.created_at,
        updated_at=row.updated_at,
        files=files,
    )


def _artifact_info(row: ArtifactRow, version: int, conversation_title: str | None = None) -> ArtifactInfo:
    return ArtifactInfo(
        id=row.id,
        conversation_id=row.conversation_id,
        title=row.title,
        kind=row.kind,
        version=version,
        updated_at=row.updated_at,
        pinned=bool(row.pinned),
        shared=row.share_token is not None,
        ai_allowed=bool(row.ai_allowed),
        conversation_title=conversation_title,
    )


MAX_ARTIFACT_DATA_BYTES = 5 * 1024 * 1024


class ForkError(ValueError):
    pass


def _is_turn(content_json: str) -> bool:
    """Un mensaje de usuario con texto empieza turno (los resultados de herramientas no)."""
    return any(b.type == "text" and b.text for b in _BLOCKS.validate_json(content_json))


# Los chats temporales no salen en listas, busquedas ni galeria.
_NOT_TEMPORARY = func.coalesce(func.json_extract(ConversationRow.settings_json, "$.temporary"), 0) == 0


class ArtifactDataError(ValueError):
    pass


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


class Store(AutomationQueries):
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self._session = async_sessionmaker(engine, expire_on_commit=False)
        # Aviso de cambios (lo conecta el runtime al bus de eventos): tipo + ids.
        self.on_change: Callable[..., None] | None = None

    def _changed(self, type_: str, **ids: Any) -> None:
        if self.on_change is not None:
            try:
                self.on_change(type_, **ids)
            except Exception:  # un oyente roto nunca rompe la escritura
                logging.getLogger(__name__).exception("Fallo el aviso de cambio %s", type_)

    async def close(self) -> None:
        await self.engine.dispose()

    # ----------------------------------------------------------- conversaciones

    async def create_conversation(
        self, title: str = "Nueva conversación", **settings: Any
    ) -> ConversationInfo:
        row = ConversationRow(id=uuid.uuid4().hex, title=title[:200], settings_json=json.dumps(settings))
        async with self._session.begin() as session:
            session.add(row)
        self._changed("conversation.created", conversation_id=row.id)
        return _info(row)

    async def get_conversation(self, conversation_id: str) -> ConversationInfo | None:
        async with self._session() as session:
            row = await session.get(ConversationRow, conversation_id)
            return _info(row) if row else None

    async def list_conversations(
        self, *, include_archived: bool = False, limit: int = 200
    ) -> list[ConversationInfo]:
        query = (
            select(ConversationRow)
            .where(_NOT_TEMPORARY)
            .order_by(ConversationRow.updated_at.desc())
            .limit(limit)
        )
        if not include_archived:
            query = query.where(ConversationRow.archived.is_(False))
        async with self._session() as session:
            infos = [_info(row) for row in (await session.scalars(query)).all()]
            if infos:
                # Ultimo mensaje con texto de cada conversacion, en una sola consulta.
                last = (
                    select(
                        MessageRow.conversation_id,
                        MessageRow.content_json,
                        func.row_number()
                        .over(partition_by=MessageRow.conversation_id, order_by=MessageRow.seq.desc())
                        .label("rn"),
                    )
                    .where(MessageRow.conversation_id.in_([i.id for i in infos]))
                    .where(MessageRow.content_json.like('%"type":"text"%'))
                    .subquery()
                )
                rows = await session.execute(
                    select(last.c.conversation_id, last.c.content_json).where(last.c.rn == 1)
                )
                previews = {cid: _preview(content) for cid, content in rows.all()}
                for info in infos:
                    info.preview = previews.get(info.id, "")
        if infos:
            upcoming = await self.next_followups()
            for info in infos:
                info.next_followup_at = upcoming.get(info.id)
        return infos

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
            # Fijar no es actividad: no la sube en la lista por fecha.
            if title is not None or archived is not None or set(settings or {}) - {"pinned"}:
                row.updated_at = utcnow()
            info = _info(row)
        self._changed("conversation.updated", conversation_id=conversation_id)
        return info

    async def fork_conversation(
        self, conversation_id: str, *, turn: int | None = None, text: str | None = None
    ) -> ConversationInfo | None:
        """Copia la conversacion hasta el final de un turno (None: entera) en una nueva.

        `turn` cuenta tus mensajes desde 1. `text` es el de ese mensaje: si no coincide (la
        pantalla se quedo atras) manda el texto, para no ramificar por otro sitio."""
        async with self._session.begin() as session:
            source = await session.get(ConversationRow, conversation_id)
            if source is None:
                return None
            rows = (
                await session.scalars(
                    select(MessageRow)
                    .where(MessageRow.conversation_id == conversation_id)
                    .order_by(MessageRow.seq)
                )
            ).all()
            if turn is not None:
                starts = [i for i, r in enumerate(rows) if r.role == "user" and _is_turn(r.content_json)]
                index = turn - 1 if 0 < turn <= len(starts) else None
                if text is not None:
                    texts = [
                        "".join(
                            b.text for b in _BLOCKS.validate_json(rows[i].content_json) if b.type == "text"
                        )
                        for i in starts
                    ]
                    if index is None or texts[index] != text:
                        index = next((i for i in reversed(range(len(texts))) if texts[i] == text), None)
                if index is None:
                    raise ForkError("Ese mensaje ya no esta en la conversacion")
                if index + 1 < len(starts):
                    rows = rows[: starts[index + 1]]
            settings = json.loads(source.settings_json or "{}")
            for key in ("pinned", "origin"):
                settings.pop(key, None)
            title = source.title if source.title.startswith("Rama de ") else f"Rama de {source.title}"
            row = ConversationRow(id=uuid.uuid4().hex, title=title[:200], settings_json=json.dumps(settings))
            session.add(row)
            await session.flush()
            for m in rows:
                session.add(
                    MessageRow(
                        conversation_id=row.id,
                        seq=m.seq,
                        role=m.role,
                        content_json=m.content_json,
                        created_at=m.created_at,
                    )
                )
            summary = await session.get(SummaryRow, conversation_id)
            if summary is not None and rows and summary.upto_seq <= rows[-1].seq:
                session.add(
                    SummaryRow(conversation_id=row.id, upto_seq=summary.upto_seq, summary=summary.summary)
                )
        self._changed("conversation.created", conversation_id=row.id)
        return _info(row)

    async def temporary_conversations(self) -> list[str]:
        async with self._session() as session:
            return list((await session.scalars(select(ConversationRow.id).where(~_NOT_TEMPORARY))).all())

    async def forget_attachments_of(self, conversation_id: str) -> list[str]:
        """Borra los adjuntos que solo usa esta conversacion. Devuelve los hashes de los
        ficheros que ya no necesita nadie."""
        only_here = text(
            "SELECT a.id, a.sha256 FROM attachments a WHERE (a.temporary_in = :c OR EXISTS (SELECT 1 "
            "FROM messages m WHERE m.conversation_id = :c AND instr(m.content_json, a.id) > 0)) "
            "AND NOT EXISTS (SELECT 1 FROM messages m "
            "WHERE m.conversation_id != :c AND instr(m.content_json, a.id) > 0) "
            "AND NOT EXISTS (SELECT 1 FROM project_files p WHERE p.attachment_id = a.id)"
        )
        async with self._session.begin() as session:
            found = (await session.execute(only_here, {"c": conversation_id})).all()
            for attachment_id, _ in found:
                await session.execute(
                    text("DELETE FROM attachment_fts WHERE attachment_id = :a"), {"a": attachment_id}
                )
                await session.execute(delete(AttachmentRow).where(AttachmentRow.id == attachment_id))
            hashes = {sha for _, sha in found}
            used = set(
                (
                    await session.scalars(
                        select(AttachmentRow.sha256).where(AttachmentRow.sha256.in_(hashes))
                    )
                ).all()
            )
        return sorted(hashes - used)

    async def delete_setting(self, key: str) -> None:
        async with self._session.begin() as session:
            await session.execute(delete(SettingRow).where(SettingRow.key == key))

    async def delete_conversation(self, conversation_id: str) -> bool:
        async with self._session.begin() as session:
            await session.execute(delete(MessageRow).where(MessageRow.conversation_id == conversation_id))
            await session.execute(delete(FollowupRow).where(FollowupRow.conversation_id == conversation_id))
            await session.execute(delete(SummaryRow).where(SummaryRow.conversation_id == conversation_id))
            result = await session.execute(
                delete(ConversationRow).where(ConversationRow.id == conversation_id)
            )
            deleted = bool(result.rowcount)  # type: ignore[attr-defined]
        if deleted:
            self._changed("conversation.deleted", conversation_id=conversation_id)
        return deleted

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

    async def message_times(self, conversation_id: str) -> list[datetime]:
        """Hora de cada mensaje, en el mismo orden que load_messages."""
        query = (
            select(MessageRow.created_at)
            .where(MessageRow.conversation_id == conversation_id)
            .order_by(MessageRow.seq)
        )
        async with self._session() as session:
            return list((await session.scalars(query)).all())

    async def search(self, query: str, *, limit: int = 30, per_conversation: int = 3) -> list[SearchHit]:
        """Busca en titulos y en el texto de los mensajes (sin importar tildes ni mayusculas).

        SQLite filtra primero con LIKE (rapido pero sensible a tildes), y aqui se confirma
        la coincidencia y se recorta el fragmento. Primero las conversaciones mas recientes."""
        needle = _fold(query.strip())
        if len(needle) < 2:
            return []
        hits: list[SearchHit] = []
        counts: dict[str, int] = {}
        seen: set[tuple[str, str]] = set()
        async with self._session() as session:
            conversations = (
                await session.execute(
                    select(ConversationRow.id, ConversationRow.title, ConversationRow.archived)
                    .where(_NOT_TEMPORARY)
                    .order_by(ConversationRow.updated_at.desc())
                )
            ).all()
            for cid, title, archived in conversations:
                if needle in _fold(title):
                    hits.append(SearchHit(conversation_id=cid, title=title, archived=bool(archived)))
            titles = {cid: (title, bool(archived)) for cid, title, archived in conversations}
            # Palabra mas larga de la consulta, sin tildes, para el filtro grueso de SQLite.
            word = max(needle.split(), key=len)
            ascii_word = "".join(c for c in word if c.isascii())
            pattern = f"%{ascii_word}%" if len(ascii_word) >= 2 else "%"
            rows = (
                await session.execute(
                    select(MessageRow.conversation_id, MessageRow.role, MessageRow.content_json)
                    .join(ConversationRow, ConversationRow.id == MessageRow.conversation_id)
                    .where(_NOT_TEMPORARY)
                    .where(MessageRow.role.in_(["user", "assistant"]))
                    .where(MessageRow.content_json.like('%"type":"text"%'))
                    .where(MessageRow.content_json.like(pattern))
                    .order_by(ConversationRow.updated_at.desc(), MessageRow.seq.desc())
                    .limit(2000)
                )
            ).all()
        for cid, role, content_json in rows:
            if len(hits) >= limit:
                break
            if counts.get(cid, 0) >= per_conversation:
                continue
            try:
                blocks = _BLOCKS.validate_json(content_json)
            except ValueError:
                continue
            snippet = _snippet(" ".join(b.text for b in blocks if b.type == "text"), query.strip())
            if snippet is None or (cid, snippet) in seen:
                continue
            seen.add((cid, snippet))
            counts[cid] = counts.get(cid, 0) + 1
            title, archived = titles[cid]
            hits.append(
                SearchHit(conversation_id=cid, title=title, role=role, snippet=snippet, archived=archived)
            )
        return hits[:limit]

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
        self._changed("message.created", conversation_id=conversation_id, run_id=run_id)

    async def pop_last_turn(self, conversation_id: str) -> Message | None:
        """Quita el ultimo turno (el ultimo mensaje de usuario con texto y todo lo posterior)
        y devuelve ese mensaje, para volver a ejecutarlo. None si no hay ninguno.

        Los resultados de herramientas tambien son mensajes de usuario, pero sin texto:
        no cuentan como inicio de turno."""
        query = (
            select(MessageRow)
            .where(MessageRow.conversation_id == conversation_id, MessageRow.role == "user")
            .order_by(MessageRow.seq.desc())
        )
        async with self._session.begin() as session:
            for row in (await session.scalars(query)).all():
                blocks = _BLOCKS.validate_json(row.content_json)
                if any(block.type == "text" for block in blocks):
                    await session.execute(
                        delete(MessageRow).where(
                            MessageRow.conversation_id == conversation_id, MessageRow.seq >= row.seq
                        )
                    )
                    await self._forget_summary(session, conversation_id, row.seq)
                    message = Message(role="user", content=blocks)
                    break
            else:
                return None
        self._changed("conversation.updated", conversation_id=conversation_id)
        return message

    async def delete_run_messages(self, conversation_id: str, run_id: str) -> int:
        """Borra los mensajes de una ejecucion concreta (p. ej. un seguimiento sin novedades)."""
        async with self._session.begin() as session:
            first = await session.scalar(
                select(func.min(MessageRow.seq)).where(
                    MessageRow.conversation_id == conversation_id, MessageRow.run_id == run_id
                )
            )
            if first is not None:
                await self._forget_summary(session, conversation_id, first)
            result = cast(
                "CursorResult[Any]",
                await session.execute(
                    delete(MessageRow).where(
                        MessageRow.conversation_id == conversation_id, MessageRow.run_id == run_id
                    )
                ),
            )
            removed = result.rowcount or 0
        if removed:
            self._changed("conversation.updated", conversation_id=conversation_id)
        return removed

    @staticmethod
    async def _forget_summary(session: AsyncSession, conversation_id: str, seq: int) -> None:
        """El resumen deja de valer si se borra algo de lo que resume."""
        await session.execute(
            delete(SummaryRow).where(
                SummaryRow.conversation_id == conversation_id, SummaryRow.upto_seq >= seq
            )
        )

    async def get_summary(self, conversation_id: str) -> tuple[int, str] | None:
        """(cuantos mensajes resume, texto), o None si la conversacion no tiene resumen."""
        async with self._session() as session:
            row = await session.get(SummaryRow, conversation_id)
            if row is None:
                return None
            count = await session.scalar(
                select(func.count())
                .select_from(MessageRow)
                .where(MessageRow.conversation_id == conversation_id, MessageRow.seq <= row.upto_seq)
            )
            return int(count or 0), row.summary

    async def save_summary(self, conversation_id: str, count: int, summary: str) -> None:
        """Guarda el resumen de los primeros `count` mensajes (sustituye al anterior)."""
        query = (
            select(MessageRow.seq)
            .where(MessageRow.conversation_id == conversation_id)
            .order_by(MessageRow.seq)
            .offset(count - 1)
            .limit(1)
        )
        async with self._session.begin() as session:
            seq = await session.scalar(query) if count > 0 else None
            if seq is not None:
                await session.merge(
                    SummaryRow(conversation_id=conversation_id, upto_seq=seq, summary=summary)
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

    # ---------------------------------------------------------- notificaciones

    async def add_notification(
        self,
        kind: str,
        title: str,
        body: str,
        *,
        conversation_id: str | None = None,
        run_id: str | None = None,
        request_id: str | None = None,
    ) -> NotificationInfo:
        async with self._session.begin() as session:
            row = NotificationRow(
                kind=kind,
                title=title[:200],
                body=body,
                conversation_id=conversation_id,
                run_id=run_id,
                request_id=request_id,
                read=False,
            )
            session.add(row)
            await session.flush()
            info = NotificationInfo.model_validate(row, from_attributes=True)
        self._changed("notification.created", notification_id=info.id, conversation_id=conversation_id)
        return info

    async def list_notifications(self, limit: int = 50) -> list[NotificationInfo]:
        async with self._session() as session:
            rows = await session.scalars(
                select(NotificationRow).order_by(NotificationRow.id.desc()).limit(limit)
            )
            return [NotificationInfo.model_validate(r, from_attributes=True) for r in rows]

    async def mark_notifications_read(
        self,
        ids: list[int] | None = None,
        *,
        request_id: str | None = None,
        conversation_id: str | None = None,
    ) -> int:
        """Marca como leidas (todas, unas concretas, las de un permiso o de una conversacion)."""
        async with self._session.begin() as session:
            query = update(NotificationRow).where(NotificationRow.read.is_(False)).values(read=True)
            if ids is not None:
                query = query.where(NotificationRow.id.in_(ids))
            if request_id is not None:
                query = query.where(NotificationRow.request_id == request_id)
            if conversation_id is not None:
                query = query.where(NotificationRow.conversation_id == conversation_id)
            result = cast("CursorResult[Any]", await session.execute(query))
            changed = result.rowcount or 0
        if changed:
            self._changed("notification.read", conversation_id=conversation_id)
        return changed

    async def clear_notifications(self) -> None:
        async with self._session.begin() as session:
            await session.execute(delete(NotificationRow))
        self._changed("notification.read")

    # ------------------------------------------------------------ seguimientos

    async def add_followup(
        self,
        conversation_id: str,
        instruction: str,
        kind: FollowupKind,
        due_at: datetime,
        *,
        repeat_minutes: int | None = None,
        until_at: datetime | None = None,
        until_done: bool = False,
        created_by: str = "user",
    ) -> FollowupInfo:
        async with self._session.begin() as session:
            row = FollowupRow(
                conversation_id=conversation_id,
                instruction=instruction,
                kind=kind,
                due_at=due_at,
                repeat_minutes=repeat_minutes,
                until_at=until_at,
                until_done=until_done,
                created_by=created_by,
                status="active",
                runs=0,
            )
            session.add(row)
            await session.flush()
            info = FollowupInfo.model_validate(row, from_attributes=True)
        self._changed("followup.changed", conversation_id=conversation_id)
        return info

    async def get_followup(self, followup_id: int) -> FollowupInfo | None:
        async with self._session() as session:
            row = await session.get(FollowupRow, followup_id)
            return FollowupInfo.model_validate(row, from_attributes=True) if row else None

    async def list_followups(
        self, conversation_id: str | None = None, *, active_only: bool = True
    ) -> list[FollowupInfo]:
        query = select(FollowupRow).order_by(FollowupRow.due_at)
        if conversation_id is not None:
            query = query.where(FollowupRow.conversation_id == conversation_id)
        if active_only:
            query = query.where(FollowupRow.status == "active")
        async with self._session() as session:
            rows = await session.scalars(query)
            return [FollowupInfo.model_validate(r, from_attributes=True) for r in rows]

    async def due_followups(self, now: datetime) -> list[FollowupInfo]:
        query = (
            select(FollowupRow)
            .where(FollowupRow.status == "active", FollowupRow.due_at <= now)
            .order_by(FollowupRow.due_at)
        )
        async with self._session() as session:
            return [
                FollowupInfo.model_validate(r, from_attributes=True) for r in await session.scalars(query)
            ]

    async def update_followup(self, followup_id: int, **fields: Any) -> FollowupInfo | None:
        unknown = set(fields) - FOLLOWUP_FIELDS
        if unknown:
            raise ValueError(f"Campos desconocidos: {sorted(unknown)}")
        async with self._session.begin() as session:
            row = await session.get(FollowupRow, followup_id)
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            info = FollowupInfo.model_validate(row, from_attributes=True)
        self._changed("followup.changed", conversation_id=info.conversation_id)
        return info

    async def next_followups(self) -> dict[str, datetime]:
        """Proximo seguimiento activo de cada conversacion."""
        query = (
            select(FollowupRow.conversation_id, func.min(FollowupRow.due_at))
            .where(FollowupRow.status == "active")
            .group_by(FollowupRow.conversation_id)
        )
        async with self._session() as session:
            rows = (await session.execute(query)).all()
        # min() conserva el tipo de la columna: vuelve en UTC con zona.
        return {cid: when for cid, when in rows}

    # -------------------------------------------------------------- artefactos

    async def save_artifact(
        self,
        *,
        conversation_id: str,
        content: str,
        artifact_id: str | None = None,
        title: str | None = None,
        kind: str | None = None,
        run_id: str | None = None,
    ) -> ArtifactInfo:
        """Crea un artefacto (sin id) o anade una version nueva al existente."""
        async with self._session.begin() as session:
            if artifact_id is None:
                row = ArtifactRow(
                    id=uuid.uuid4().hex,
                    conversation_id=conversation_id,
                    title=(title or "Sin titulo")[:200],
                    kind=kind or "markdown",
                )
                session.add(row)
                version = 1
            else:
                found = await session.get(ArtifactRow, artifact_id)
                if found is None or found.conversation_id != conversation_id:
                    raise KeyError(artifact_id)
                row = found
                if title:
                    row.title = title[:200]
                row.updated_at = utcnow()
                last = await session.scalar(
                    select(func.max(ArtifactVersionRow.version)).where(
                        ArtifactVersionRow.artifact_id == row.id
                    )
                )
                version = (last or 0) + 1
            session.add(
                ArtifactVersionRow(artifact_id=row.id, version=version, content=content, run_id=run_id)
            )
            await session.flush()
            return _artifact_info(row, version)

    async def list_artifacts(self, conversation_id: str) -> list[ArtifactInfo]:
        async with self._session() as session:
            rows = await session.execute(
                select(ArtifactRow, func.max(ArtifactVersionRow.version))
                .join(ArtifactVersionRow, ArtifactVersionRow.artifact_id == ArtifactRow.id)
                .where(ArtifactRow.conversation_id == conversation_id)
                .group_by(ArtifactRow.id)
                .order_by(ArtifactRow.created_at)
            )
            return [_artifact_info(a, v) for a, v in rows]

    async def get_artifact(self, artifact_id: str, version: int | None = None) -> ArtifactDetail | None:
        async with self._session() as session:
            row = await session.get(ArtifactRow, artifact_id)
            if row is None:
                return None
            versions = (
                await session.scalars(
                    select(ArtifactVersionRow)
                    .where(ArtifactVersionRow.artifact_id == artifact_id)
                    .order_by(ArtifactVersionRow.version)
                )
            ).all()
            chosen = next((v for v in versions if v.version == version), None) if version else versions[-1]
            if chosen is None:
                return None
            return ArtifactDetail(
                **_artifact_info(row, chosen.version).model_dump(),
                content=chosen.content,
                versions=[v.version for v in versions],
            )

    async def all_artifacts(self, query: str = "", limit: int = 500) -> list[ArtifactInfo]:
        """Galeria: los artefactos de todas las conversaciones (fijados primero, luego recientes)."""
        async with self._session() as session:
            stmt = (
                select(ArtifactRow, func.max(ArtifactVersionRow.version), ConversationRow.title)
                .join(ArtifactVersionRow, ArtifactVersionRow.artifact_id == ArtifactRow.id)
                .join(ConversationRow, ConversationRow.id == ArtifactRow.conversation_id)
                .where(_NOT_TEMPORARY)
                .group_by(ArtifactRow.id)
                .order_by(ArtifactRow.pinned.desc(), ArtifactRow.updated_at.desc())
                .limit(limit)
            )
            if query.strip():
                like = f"%{query.strip()}%"
                stmt = stmt.where(ArtifactRow.title.ilike(like) | ConversationRow.title.ilike(like))
            rows = await session.execute(stmt)
            return [_artifact_info(a, v, t) for a, v, t in rows]

    async def update_artifact(
        self,
        artifact_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
        ai_allowed: bool | None = None,
    ) -> bool:
        async with self._session.begin() as session:
            row = await session.get(ArtifactRow, artifact_id)
            if row is None:
                return False
            if title is not None and title.strip():
                row.title = title.strip()[:200]
            if pinned is not None:
                row.pinned = pinned
            if ai_allowed is not None:
                row.ai_allowed = ai_allowed
            return True

    async def delete_artifact(self, artifact_id: str) -> bool:
        async with self._session.begin() as session:
            row = await session.get(ArtifactRow, artifact_id)
            if row is None:
                return False
            await session.execute(delete(ArtifactDataRow).where(ArtifactDataRow.artifact_id == artifact_id))
            await session.execute(
                delete(ArtifactVersionRow).where(ArtifactVersionRow.artifact_id == artifact_id)
            )
            await session.delete(row)
            return True

    async def set_artifact_share(self, artifact_id: str, enabled: bool) -> str | None:
        """Crea (o reutiliza) el token del enlace publico, o lo revoca. None si no existe."""
        async with self._session.begin() as session:
            row = await session.get(ArtifactRow, artifact_id)
            if row is None:
                return None
            if not enabled:
                row.share_token = None
                return ""
            if row.share_token is None:
                row.share_token = secrets.token_urlsafe(24)
            return row.share_token

    async def artifact_by_share(self, token: str) -> ArtifactDetail | None:
        if not token:
            return None
        async with self._session() as session:
            artifact_id = await session.scalar(select(ArtifactRow.id).where(ArtifactRow.share_token == token))
        return await self.get_artifact(artifact_id) if artifact_id else None

    async def artifact_data_keys(self, artifact_id: str) -> list[str]:
        async with self._session() as session:
            rows = await session.scalars(
                select(ArtifactDataRow.key)
                .where(ArtifactDataRow.artifact_id == artifact_id)
                .order_by(ArtifactDataRow.key)
            )
            return list(rows)

    async def get_artifact_data(self, artifact_id: str, key: str) -> str | None:
        async with self._session() as session:
            row = await session.get(ArtifactDataRow, (artifact_id, key))
            return row.value if row else None

    async def put_artifact_data(self, artifact_id: str, key: str, value: str) -> None:
        """Guarda un valor JSON; el total por artefacto no pasa de MAX_ARTIFACT_DATA_BYTES."""
        async with self._session.begin() as session:
            if await session.get(ArtifactRow, artifact_id) is None:
                raise KeyError(artifact_id)
            used = await session.scalar(
                select(func.coalesce(func.sum(func.length(ArtifactDataRow.value)), 0)).where(
                    ArtifactDataRow.artifact_id == artifact_id, ArtifactDataRow.key != key
                )
            )
            if int(used or 0) + len(value) > MAX_ARTIFACT_DATA_BYTES:
                raise ArtifactDataError("La app supera los 5 MB de datos guardados")
            row = await session.get(ArtifactDataRow, (artifact_id, key))
            if row is None:
                session.add(ArtifactDataRow(artifact_id=artifact_id, key=key, value=value))
            else:
                row.value = value
                row.updated_at = utcnow()

    async def delete_artifact_data(self, artifact_id: str, key: str) -> bool:
        async with self._session.begin() as session:
            row = await session.get(ArtifactDataRow, (artifact_id, key))
            if row is None:
                return False
            await session.delete(row)
            return True

    # ---------------------------------------------------------------- adjuntos

    async def add_attachment(
        self, *, sha256: str, name: str, media_type: str, size: int, text_chars: int | None
    ) -> AttachmentInfo:
        row = AttachmentRow(
            id=uuid.uuid4().hex,
            sha256=sha256,
            name=name[:300],
            media_type=media_type[:150],
            size=size,
            text_chars=text_chars,
        )
        async with self._session.begin() as session:
            session.add(row)
        return _attachment(row)

    async def attachment_belongs_to(self, attachment_id: str, conversation_id: str) -> None:
        """Lo subieron en ese chat temporal: se ira con el."""
        async with self._session.begin() as session:
            row = await session.get(AttachmentRow, attachment_id)
            if row is not None:
                row.temporary_in = conversation_id

    async def get_attachment(self, attachment_id: str) -> AttachmentInfo | None:
        async with self._session() as session:
            row = await session.get(AttachmentRow, attachment_id)
            return _attachment(row) if row else None

    # --------------------------------------------------------------- proyectos

    async def create_project(
        self,
        name: str,
        instructions: str = "",
        workspace: str | None = None,
        *,
        color: str = "",
        emoji: str = "",
    ) -> ProjectInfo:
        row = ProjectRow(
            id=uuid.uuid4().hex,
            name=name[:200],
            instructions=instructions,
            workspace=workspace,
            color=color,
            emoji=emoji,
        )
        async with self._session.begin() as session:
            session.add(row)
        return _project(row, [])

    async def list_projects(self) -> list[ProjectInfo]:
        async with self._session() as session:
            rows = (await session.scalars(select(ProjectRow).order_by(ProjectRow.updated_at.desc()))).all()
        return [_project(r, []) for r in rows]

    async def get_project(self, project_id: str) -> ProjectInfo | None:
        async with self._session() as session:
            row = await session.get(ProjectRow, project_id)
            if row is None:
                return None
            files = (
                await session.scalars(
                    select(AttachmentRow)
                    .join(ProjectFileRow, ProjectFileRow.attachment_id == AttachmentRow.id)
                    .where(ProjectFileRow.project_id == project_id)
                    .order_by(ProjectFileRow.created_at)
                )
            ).all()
            return _project(row, [_attachment(f) for f in files])

    async def update_project(self, project_id: str, **fields: Any) -> ProjectInfo | None:
        async with self._session.begin() as session:
            row = await session.get(ProjectRow, project_id)
            if row is None:
                return None
            for key in ("name", "instructions", "workspace", "color", "emoji"):
                if key in fields and fields[key] is not None:
                    setattr(row, key, fields[key] or None if key == "workspace" else fields[key])
            row.updated_at = utcnow()
        return await self.get_project(project_id)

    async def delete_project(self, project_id: str) -> bool:
        async with self._session.begin() as session:
            await session.execute(text("DELETE FROM knowledge_fts WHERE project_id = :p"), {"p": project_id})
            await session.execute(delete(ProjectFileRow).where(ProjectFileRow.project_id == project_id))
            result = await session.execute(delete(ProjectRow).where(ProjectRow.id == project_id))
            return bool(result.rowcount)  # type: ignore[attr-defined]

    async def add_project_file(self, project_id: str, attachment_id: str, chunks: list[str]) -> None:
        async with self._session.begin() as session:
            exists = await session.get(ProjectFileRow, (project_id, attachment_id))
            if exists is None:
                session.add(ProjectFileRow(project_id=project_id, attachment_id=attachment_id))
            await session.execute(
                text("DELETE FROM knowledge_fts WHERE project_id = :p AND attachment_id = :a"),
                {"p": project_id, "a": attachment_id},
            )
            for chunk in chunks:
                await session.execute(
                    text("INSERT INTO knowledge_fts (chunk, project_id, attachment_id) VALUES (:c, :p, :a)"),
                    {"c": chunk, "p": project_id, "a": attachment_id},
                )

    async def remove_project_file(self, project_id: str, attachment_id: str) -> bool:
        async with self._session.begin() as session:
            await session.execute(
                text("DELETE FROM knowledge_fts WHERE project_id = :p AND attachment_id = :a"),
                {"p": project_id, "a": attachment_id},
            )
            result = await session.execute(
                delete(ProjectFileRow).where(
                    ProjectFileRow.project_id == project_id, ProjectFileRow.attachment_id == attachment_id
                )
            )
            return bool(result.rowcount)  # type: ignore[attr-defined]

    async def search_knowledge(self, project_id: str, query: str, limit: int = 6) -> list[KnowledgeHit]:
        fts = _fts_query(query)
        if not fts:
            return []
        async with self._session() as session:
            rows = await session.execute(
                text(
                    "SELECT k.chunk, k.attachment_id, a.name FROM knowledge_fts k "
                    "JOIN attachments a ON a.id = k.attachment_id "
                    "WHERE knowledge_fts MATCH :q AND k.project_id = :p ORDER BY rank LIMIT :n"
                ),
                {"q": fts, "p": project_id, "n": limit},
            )
            return [KnowledgeHit(text=r[0], attachment_id=r[1], name=r[2]) for r in rows]

    async def index_attachment(self, attachment_id: str, chunks: Iterable[tuple[int, str]]) -> None:
        """Indexa el texto de un adjunto largo: (posicion en el texto, trozo), por lotes."""
        insert = text("INSERT INTO attachment_fts (chunk, attachment_id, pos) VALUES (:c, :a, :p)")
        async with self._session.begin() as session:
            await session.execute(
                text("DELETE FROM attachment_fts WHERE attachment_id = :a"), {"a": attachment_id}
            )
            batch: list[dict[str, object]] = []
            for pos, chunk in chunks:
                batch.append({"c": chunk, "a": attachment_id, "p": pos})
                if len(batch) >= 500:
                    await session.execute(insert, batch)
                    batch = []
            if batch:
                await session.execute(insert, batch)

    async def attachment_indexed(self, attachment_id: str) -> bool:
        async with self._session() as session:
            found = await session.execute(
                text("SELECT 1 FROM attachment_fts WHERE attachment_id = :a LIMIT 1"), {"a": attachment_id}
            )
            return found.first() is not None

    async def search_attachment(self, attachment_id: str, query: str, limit: int = 6) -> list[AttachmentHit]:
        fts = _fts_query(query)
        if not fts:
            return []
        async with self._session() as session:
            rows = await session.execute(
                text(
                    "SELECT chunk, pos FROM attachment_fts "
                    "WHERE attachment_fts MATCH :q AND attachment_id = :a ORDER BY rank LIMIT :n"
                ),
                {"q": fts, "a": attachment_id, "n": limit},
            )
            return [AttachmentHit(text=r[0], pos=int(r[1])) for r in rows]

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

    async def get_memories(self, ids: list[int]) -> list[MemoryEntry]:
        if not ids:
            return []
        async with self._session() as session:
            rows = {r.id: r for r in await session.scalars(select(MemoryRow).where(MemoryRow.id.in_(ids)))}
            return [_memory(rows[i]) for i in ids if i in rows]

    async def set_memory_vector(self, memory_id: int, model: str, vector: bytes) -> None:
        async with self._session.begin() as session:
            await session.merge(MemoryVectorRow(memory_id=memory_id, model=model, vector=vector))

    async def memory_vectors(self, model: str) -> list[tuple[int, bytes]]:
        async with self._session() as session:
            rows = await session.execute(
                select(MemoryVectorRow.memory_id, MemoryVectorRow.vector).where(
                    MemoryVectorRow.model == model
                )
            )
            return [(memory_id, vector) for memory_id, vector in rows]

    async def memories_without_vector(self, model: str, limit: int) -> list[MemoryEntry]:
        async with self._session() as session:
            indexed = select(MemoryVectorRow.memory_id).where(MemoryVectorRow.model == model)
            rows = await session.scalars(
                select(MemoryRow).where(MemoryRow.id.not_in(indexed)).order_by(MemoryRow.id).limit(limit)
            )
            return [_memory(r) for r in rows]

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
