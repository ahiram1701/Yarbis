"""Telegram: conversar con Yarbis, recibir avisos y aprobar acciones con botones.

Long polling con httpx (sin webhooks: no hace falta exponer nada a internet). Solo
el chat emparejado puede hablar con Yarbis: se empareja enviando al bot
`/start <codigo>`, con el codigo que muestra la app (caduca en 10 minutos).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import time
from typing import TYPE_CHECKING, Any

import httpx

from yarbis.core.events import MessageDelivered, MessageUnqueued, RunFailed, RunFinished
from yarbis.core.messages import Message
from yarbis.core.run_manager import RunState
from yarbis.search import wants_research
from yarbis.storage import NotificationInfo

if TYPE_CHECKING:
    from yarbis.runtime import Runtime

log = logging.getLogger(__name__)

TOKEN_SECRET = "telegram-bot-token"  # noqa: S105 - nombre de la entrada en keyring
API = "https://api.telegram.org"
CONVERSATION_KEY = "telegram_conversation"
PAIRING_SECONDS = 600
MAX_MESSAGE = 4000


def split_message(text: str, size: int = MAX_MESSAGE) -> list[str]:
    parts: list[str] = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        cut = cut if cut > size // 2 else size
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return [*parts, text] if text else parts or [""]


class TelegramChannel:
    def __init__(self, runtime: Runtime, token: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.runtime = runtime
        self._base = f"{API}/bot{token}"
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10))
        self._offset = 0
        self._task: asyncio.Task[None] | None = None
        self._pairing: tuple[str, float] | None = None
        self._watching: set[str] = set()
        self._queued: dict[str, str] = {}  # mensajes «Anotado» que aun no ha leido

    # ------------------------------------------------------------------ API

    async def call(self, method: str, **payload: Any) -> Any:
        response = await self._client.post(f"{self._base}/{method}", json=payload)
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description', response.status_code)}")
        return data["result"]

    async def send(
        self, text: str, *, silent: bool = False, buttons: list[list[dict[str, str]]] | None = None
    ) -> None:
        chat_id = self.runtime.settings.telegram.chat_id
        if chat_id is None:
            return
        chunks = split_message(text)
        for index, chunk in enumerate(chunks):
            payload: dict[str, Any] = {"chat_id": chat_id, "text": chunk, "disable_notification": silent}
            if buttons and index == len(chunks) - 1:
                payload["reply_markup"] = {"inline_keyboard": buttons}
            await self.call("sendMessage", **payload)

    # ------------------------------------------------------------ emparejado

    def new_pairing_code(self) -> str:
        code = f"{secrets.randbelow(1_000_000):06d}"
        self._pairing = (code, time.monotonic() + PAIRING_SECONDS)
        return code

    async def _pair(self, chat_id: int, code: str) -> bool:
        if self._pairing is None:
            return False
        expected, expires = self._pairing
        if time.monotonic() > expires or not secrets.compare_digest(code.strip(), expected):
            return False
        self._pairing = None
        settings = self.runtime.settings.model_copy(deep=True)
        settings.telegram.chat_id = chat_id
        await self.runtime.save_settings(settings)
        return True

    # --------------------------------------------------------------- entrada

    async def poll_once(self, wait_seconds: int = 30) -> None:
        updates = await self.call(
            "getUpdates",
            offset=self._offset,
            timeout=wait_seconds,
            allowed_updates=["message", "callback_query"],
        )
        for update in updates:
            self._offset = max(self._offset, update["update_id"] + 1)
            try:
                await self.handle(update)
            except Exception:
                log.exception("Fallo al procesar un mensaje de Telegram")

    async def handle(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            await self._on_button(update["callback_query"])
            return
        message = update.get("message") or {}
        chat_id = message.get("chat", {}).get("id")
        text = (message.get("text") or "").strip()
        if chat_id is None or not text:
            return
        paired = self.runtime.settings.telegram.chat_id
        if text.startswith("/start"):
            code = text.removeprefix("/start").strip()
            if paired == chat_id:
                await self.call("sendMessage", chat_id=chat_id, text="Ya estamos emparejados.")
            elif code and await self._pair(chat_id, code):
                await self.call(
                    "sendMessage", chat_id=chat_id, text="Emparejado. Ya puedes hablar con Yarbis."
                )
            else:
                await self.call(
                    "sendMessage", chat_id=chat_id, text="Codigo invalido o caducado. Genera uno en la app."
                )
            return
        if chat_id != paired:
            return  # nadie mas habla con Yarbis
        if text == "/nueva":
            await self.runtime.store.set_setting(CONVERSATION_KEY, None)
            await self.send("Conversacion nueva.")
            return
        await self._chat(text)

    async def _conversation(self) -> str:
        store = self.runtime.store
        current = await store.get_setting(CONVERSATION_KEY)
        if current and await store.get_conversation(current):
            return current
        conv = await store.create_conversation("Telegram", origin="telegram")
        await store.set_setting(CONVERSATION_KEY, conv.id)
        return conv.id

    async def _chat(self, text: str) -> None:
        conversation_id = await self._conversation()
        hours = self.runtime.settings.proactive.approval_hours
        run_id, queued_id = await self.runtime.runs.submit(
            conversation_id,
            Message.user(text),
            on_moved=self._watching.add,
            approval_timeout=hours * 3600,
            research=wants_research(text),
        )
        if not self.runtime.runs.get(run_id).unattended:
            # Un seguimiento no contesta a esto: la respuesta va en otra ejecucion (on_moved).
            self._watching.add(run_id)
        if queued_id is not None:
            self._queued[queued_id] = text
            await self.send("Anotado: lo leo en cuanto acabe este paso.")
            return
        with contextlib.suppress(Exception):
            await self.call("sendChatAction", chat_id=self.runtime.settings.telegram.chat_id, action="typing")

    async def _on_button(self, query: dict[str, Any]) -> None:
        chat_id = query.get("message", {}).get("chat", {}).get("id")
        data = str(query.get("data", ""))
        answer = "No autorizado"
        if chat_id == self.runtime.settings.telegram.chat_id and data.startswith("perm:"):
            _, run_id, request_id, verdict = data.split(":", 3)
            allowed = verdict == "1"
            try:
                done = self.runtime.runs.resolve_permission(run_id, request_id, allowed=allowed)
            except KeyError:
                done = False
            answer = ("Aprobado" if allowed else "Denegado") if done else "Ya no esta pendiente"
            message = query.get("message", {})
            with contextlib.suppress(Exception):
                await self.call(
                    "editMessageText",
                    chat_id=chat_id,
                    message_id=message.get("message_id"),
                    text=f"{message.get('text', '')}\n\n→ {answer}",
                )
        await self.call("answerCallbackQuery", callback_query_id=query["id"], text=answer)

    # ---------------------------------------------------------------- salida

    async def deliver(self, info: NotificationInfo, quiet: bool) -> None:
        """Destino del Notifier: avisos de tareas y aprobaciones con botones."""
        if info.kind == "approval" and info.run_id and info.request_id:
            buttons = [
                [
                    {"text": "Aprobar", "callback_data": f"perm:{info.run_id}:{info.request_id}:1"},
                    {"text": "Denegar", "callback_data": f"perm:{info.run_id}:{info.request_id}:0"},
                ]
            ]
            await self.send(f"{info.title}\n{info.body}", silent=quiet, buttons=buttons)
        elif info.kind == "task":
            # Las respuestas de la app ("reply") no se reenvian: llegan al escritorio y al movil.
            await self.send(f"{info.title}\n\n{info.body}", silent=quiet)

    async def on_event(self, state: RunState, event: Any) -> None:
        """Responde en Telegram cuando termina una ejecucion que empezo alli."""
        if isinstance(event, MessageDelivered | MessageUnqueued):
            text = self._queued.pop(event.queued_id, None)
            if text is not None and isinstance(event, MessageUnqueued) and event.reason == "returned":
                await self.send(f"Me detuve antes de leer esto; vuelve a enviármelo si aún quieres:\n{text}")
            return
        # Los permisos los envia el Notifier (con botones); aqui solo el final.
        if state.run_id not in self._watching or not isinstance(event, RunFinished | RunFailed):
            return
        self._watching.discard(state.run_id)
        if isinstance(event, RunFailed):
            await self.send(f"Error: {event.error}")
            return
        messages = await self.runtime.store.load_messages(state.conversation_id)
        answer = next((m.text for m in reversed(messages) if m.role == "assistant" and m.text), "")
        await self.send(answer or "(sin respuesta)")

    # ----------------------------------------------------------------- ciclo

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="telegram")

    async def _loop(self) -> None:
        delay = 1.0
        while True:
            try:
                await self.poll_once()
                delay = 1.0
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Telegram no responde: %s", exc)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self._client.aclose()
