"""Consultas de las automatizaciones (mezcla de `Store`)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from yarbis.automation_specs import AutomationEventInfo, AutomationInfo, AutomationSpec, EventState
from yarbis.storage.models import AutomationEventRow, AutomationRow, utcnow

KEEP_EVENTS = 300  # historial por regla
_UNSET: Any = object()
_FIELDS = frozenset(
    {"conversation_id", "next_check_at", "last_fired_at", "last_result", "last_error", "failures"}
)


@dataclass(frozen=True)
class NewEvent:
    """Algo que ha pasado. `key` lo identifica: el mismo no entra dos veces en una regla."""

    key: str
    summary: str
    payload: str = ""
    status: EventState = "pending"
    test: bool = False


def _rule(row: AutomationRow) -> AutomationInfo:
    return AutomationInfo(
        **json.loads(row.spec_json),
        id=row.id,
        status=row.status,  # type: ignore[arg-type]
        version=row.version,
        created_by=row.created_by,  # type: ignore[arg-type]
        conversation_id=row.conversation_id,
        next_check_at=row.next_check_at,
        last_fired_at=row.last_fired_at,
        last_result=row.last_result,
        last_error=row.last_error,
        failures=row.failures,
        has_secret=row.secret_hash is not None,
        created_at=row.created_at,
    )


class AutomationQueries:
    _session: async_sessionmaker[AsyncSession]

    def _changed(self, type_: str, **ids: Any) -> None:
        raise NotImplementedError

    # ------------------------------------------------------------------ reglas

    async def add_automation(
        self, spec: AutomationSpec, *, created_by: Literal["user", "yarbis"] = "user"
    ) -> AutomationInfo:
        row = AutomationRow(
            id=uuid.uuid4().hex,
            spec_json=spec.model_dump_json(include=set(AutomationSpec.model_fields)),
            status="proposed",
            version=1,
            created_by=created_by,
            failures=0,
        )
        async with self._session.begin() as session:
            session.add(row)
            await session.flush()
            info = _rule(row)
        self._changed("automation.changed")
        return info

    async def get_automation(self, automation_id: str) -> AutomationInfo | None:
        async with self._session() as session:
            row = await session.get(AutomationRow, automation_id)
            return _rule(row) if row else None

    async def list_automations(self, status: str | None = None) -> list[AutomationInfo]:
        query = select(AutomationRow).order_by(AutomationRow.created_at)
        if status is not None:
            query = query.where(AutomationRow.status == status)
        async with self._session() as session:
            return [_rule(r) for r in await session.scalars(query)]

    async def replace_automation(self, automation_id: str, spec: AutomationSpec) -> AutomationInfo | None:
        """Cambia la regla: vuelve a propuesta (hay que activarla otra vez) y empieza de cero."""
        async with self._session.begin() as session:
            row = await session.get(AutomationRow, automation_id)
            if row is None:
                return None
            row.spec_json = spec.model_dump_json(include=set(AutomationSpec.model_fields))
            row.version += 1
            row.conversation_id = None  # otra carpeta u otro tema: no arrastra lo anterior
            self._reset(row, "proposed")
            await self._skip_pending(session, automation_id, "La regla cambió")
            info = _rule(row)
        self._changed("automation.changed")
        return info

    async def set_automation_status(
        self,
        automation_id: str,
        status: Literal["active", "paused"],
        *,
        version: int | None = None,
        reason: str | None = None,
    ) -> AutomationInfo | None:
        """None si no existe o si ya no es la version esperada."""
        async with self._session.begin() as session:
            row = await session.get(AutomationRow, automation_id)
            if row is None or (version is not None and row.version != version):
                return None
            if row.status != status:
                self._reset(row, status)
                await self._skip_pending(session, automation_id, "La regla estaba en pausa")
            if reason is not None:
                row.last_error = reason
            info = _rule(row)
        self._changed("automation.changed")
        return info

    @staticmethod
    def _reset(row: AutomationRow, status: str) -> None:
        row.status = status
        row.cursor_json = None
        row.next_check_at = None
        row.last_error = None
        row.failures = 0

    @staticmethod
    async def _skip_pending(session: AsyncSession, automation_id: str, detail: str) -> None:
        await session.execute(
            update(AutomationEventRow)
            .where(AutomationEventRow.automation_id == automation_id, AutomationEventRow.status == "pending")
            .values(status="skipped", detail=detail, finished_at=utcnow())
        )

    async def update_automation(self, automation_id: str, **fields: Any) -> None:
        unknown = set(fields) - _FIELDS
        if unknown:
            raise ValueError(f"Campos desconocidos: {sorted(unknown)}")
        async with self._session.begin() as session:
            await session.execute(
                update(AutomationRow).where(AutomationRow.id == automation_id).values(**fields)
            )
        self._changed("automation.changed")

    async def delete_automation(self, automation_id: str) -> None:
        async with self._session.begin() as session:
            await session.execute(
                delete(AutomationEventRow).where(AutomationEventRow.automation_id == automation_id)
            )
            await session.execute(delete(AutomationRow).where(AutomationRow.id == automation_id))
        self._changed("automation.changed")

    async def set_automation_secret(self, automation_id: str, digest: str) -> None:
        async with self._session.begin() as session:
            await session.execute(
                update(AutomationRow).where(AutomationRow.id == automation_id).values(secret_hash=digest)
            )
        self._changed("automation.changed")

    async def automation_secret(self, automation_id: str) -> str | None:
        async with self._session() as session:
            row = await session.get(AutomationRow, automation_id)
            return row.secret_hash if row else None

    async def automation_cursor(self, automation_id: str) -> Any:
        async with self._session() as session:
            row = await session.get(AutomationRow, automation_id)
            return json.loads(row.cursor_json) if row and row.cursor_json else None

    # ------------------------------------------------------------------ eventos

    async def add_automation_events(
        self,
        automation_id: str,
        events: Iterable[NewEvent],
        *,
        version: int | None = None,
        cursor: Any = _UNSET,
        next_check_at: datetime | None = None,
    ) -> list[int]:
        """Anota lo que ha pasado y hasta donde se ha leido, todo o nada.

        Con `version`, no hace nada si la regla cambio o se pauso mientras se consultaba."""
        added: list[int] = []
        async with self._session.begin() as session:
            row = await session.get(AutomationRow, automation_id)
            if row is None or (version is not None and (row.version != version or row.status != "active")):
                return []
            for event in events:
                key = event.key[:200]
                known = await session.scalar(
                    select(AutomationEventRow.id).where(
                        AutomationEventRow.automation_id == automation_id,
                        AutomationEventRow.dedupe_key == key,
                    )
                )
                if known is not None:
                    continue
                item = AutomationEventRow(
                    automation_id=automation_id,
                    dedupe_key=key,
                    summary=event.summary[:300],
                    payload=event.payload,
                    status=event.status,
                    detail="No cumple la condición" if event.status == "skipped" else "",
                    test=event.test,
                )
                session.add(item)
                await session.flush()
                added.append(item.id)
            if cursor is not _UNSET:
                row.cursor_json = json.dumps(cursor, ensure_ascii=False)
                row.last_error = None
            if next_check_at is not None:
                row.next_check_at = next_check_at
        if added:
            self._changed("automation.changed")
        return added

    async def waiting_automations(self) -> list[str]:
        query = (
            select(AutomationEventRow.automation_id).where(AutomationEventRow.status == "pending").distinct()
        )
        async with self._session() as session:
            return list(await session.scalars(query))

    async def count_automation_events(self, automation_id: str, status: str) -> int:
        query = select(func.count()).where(
            AutomationEventRow.automation_id == automation_id, AutomationEventRow.status == status
        )
        async with self._session() as session:
            return int(await session.scalar(query) or 0)

    async def claim_automation_events(
        self, automation_id: str, batch: str, now: datetime, *, limit: int, only_tests: bool = False
    ) -> list[AutomationEventInfo]:
        """Marca como en marcha los pendientes mas antiguos, antes de actuar."""
        query = (
            select(AutomationEventRow)
            .where(AutomationEventRow.automation_id == automation_id, AutomationEventRow.status == "pending")
            .order_by(AutomationEventRow.id)
            .limit(limit)
        )
        if only_tests:
            query = query.where(AutomationEventRow.test.is_(True))
        async with self._session.begin() as session:
            rows = list(await session.scalars(query))
            for row in rows:
                row.status, row.batch, row.started_at = "running", batch, now
            return [AutomationEventInfo.model_validate(r, from_attributes=True) for r in rows]

    async def release_automation_events(self, batch: str) -> None:
        """No llego a empezar: vuelven a esperar."""
        async with self._session.begin() as session:
            await session.execute(
                update(AutomationEventRow)
                .where(AutomationEventRow.batch == batch)
                .values(status="pending", batch=None, started_at=None)
            )

    async def finish_automation_events(
        self, batch: str, status: EventState, *, detail: str = "", run_id: str | None = None
    ) -> None:
        async with self._session.begin() as session:
            await session.execute(
                update(AutomationEventRow)
                .where(AutomationEventRow.batch == batch)
                .values(status=status, detail=detail[:1000], run_id=run_id, finished_at=utcnow())
            )
            automation_id = await session.scalar(
                select(AutomationEventRow.automation_id).where(AutomationEventRow.batch == batch).limit(1)
            )
            old = (
                select(AutomationEventRow.id)
                .where(AutomationEventRow.automation_id == automation_id)
                .order_by(AutomationEventRow.id.desc())
                .offset(KEEP_EVENTS)
            )
            await session.execute(
                delete(AutomationEventRow).where(
                    AutomationEventRow.id.in_(old), AutomationEventRow.status.not_in(("pending", "running"))
                )
            )
        self._changed("automation.changed")

    async def automation_batches_since(self, automation_id: str, since: datetime) -> int:
        """Cuantas veces ha actuado la regla desde entonces."""
        query = select(func.count(AutomationEventRow.batch.distinct())).where(
            AutomationEventRow.automation_id == automation_id, AutomationEventRow.started_at > since
        )
        async with self._session() as session:
            return int(await session.scalar(query) or 0)

    async def interrupt_automation_events(self) -> list[str]:
        """Lo que quedo a medias al cerrarse Yarbis: no se repite solo. Devuelve las reglas."""
        async with self._session.begin() as session:
            running = AutomationEventRow.status == "running"
            ids = list(
                await session.scalars(select(AutomationEventRow.automation_id).where(running).distinct())
            )
            if ids:
                await session.execute(
                    update(AutomationEventRow)
                    .where(running)
                    .values(
                        status="interrupted",
                        detail="Yarbis se cerró a mitad; no se repite solo",
                        finished_at=utcnow(),
                    )
                )
        return ids

    async def list_automation_events(self, automation_id: str, limit: int = 50) -> list[AutomationEventInfo]:
        query = (
            select(AutomationEventRow)
            .where(AutomationEventRow.automation_id == automation_id)
            .order_by(AutomationEventRow.id.desc())
            .limit(limit)
        )
        async with self._session() as session:
            return [
                AutomationEventInfo.model_validate(r, from_attributes=True)
                for r in await session.scalars(query)
            ]
