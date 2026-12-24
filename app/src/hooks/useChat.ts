import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { toast } from "../lib/toast";
import type { ConversationInfo, FileChange, Message, RunEvent } from "../api/types";
import { addUserMessage, applyEvent, dropLastTurn, editLastTurn, emptyChat, fromMessages, userContent, type ChatState, type UserAttachment } from "../lib/chat-state";

type Action =
  | { type: "reset"; state: ChatState }
  | { type: "event"; event: RunEvent }
  | { type: "user"; text: string; attachments?: UserAttachment[] }
  | { type: "running"; runId: string }
  | { type: "drop-last-turn" }
  | { type: "edit-last-turn"; text: string };

function reducer(state: ChatState, action: Action): ChatState {
  switch (action.type) {
    case "reset":
      return action.state;
    case "event":
      return applyEvent(state, action.event);
    case "user":
      return addUserMessage(state, action.text, action.attachments);
    case "running":
      return { ...state, runId: action.runId };
    case "drop-last-turn":
      return dropLastTurn(state);
    case "edit-last-turn":
      return editLastTurn(state, action.text);
  }
}

/** Un mensaje que vuelve al cuadro de texto porque no llego a leerse. */
export interface ReturnedMessage {
  text: string;
  attachments: { id: string; view: UserAttachment }[];
}

// Mensajes en espera que mando esta ventana (sobrevive a recargar): si la ejecucion se
// detiene, vuelven a este cuadro de texto y no al de los demas dispositivos.
const SENT_KEY = "yarbis.queued";
interface Sent {
  id: string;
  run: string;
  conversation: string;
}
function sentHere(): Sent[] {
  try {
    return JSON.parse(sessionStorage.getItem(SENT_KEY) ?? "[]") as Sent[];
  } catch {
    return [];
  }
}
function storeSent(list: Sent[]): void {
  try {
    sessionStorage.setItem(SENT_KEY, JSON.stringify(list.slice(-50)));
  } catch {
    // Sin almacenamiento: solo se pierde el volver al cuadro tras recargar.
  }
}

/** Sigue los mensajes en espera de una ejecucion y devuelve los que mando esta ventana y no se leyeron. */
function watchReturned(giveBack: (message: ReturnedMessage) => void): (event: RunEvent) => void {
  const waiting = new Map<string, Message>();
  return (event) => {
    if (event.type === "message.queued") waiting.set(event.queued_id, event.message as Message);
    if (event.type !== "message.delivered" && event.type !== "message.unqueued") return;
    const mine = sentHere();
    if (!mine.some((s) => s.id === event.queued_id)) return;
    storeSent(mine.filter((s) => s.id !== event.queued_id));
    const message = waiting.get(event.queued_id);
    if (event.type === "message.unqueued" && event.reason === "returned" && message) giveBack(toReturned(message));
  };
}

function toReturned(message: Message): ReturnedMessage {
  const { text, attachments } = userContent(message);
  const ids = message.content.flatMap((b) => (b.type === "document" || b.type === "image" ? [b.attachment_id ?? null] : []));
  return { text, attachments: attachments.flatMap((view, i) => (ids[i] ? [{ id: ids[i], view }] : [])) };
}

export function useChat(api: ApiClient, conversationId: string | null, onActivity?: () => void, onReturned?: (messages: ReturnedMessage[]) => void) {
  const [state, dispatch] = useReducer(reducer, emptyChat);
  const [conversation, setConversation] = useState<ConversationInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [changes, setChanges] = useState<{ runId: string; files: FileChange[] } | null>(null);
  // Entre pedir la ejecucion y recibir su id aun no hay runId: sin esto, un segundo Intro
  // rapido mandaba otro mensaje (y el motor lo rechazaba con 409 o se cruzaban respuestas).
  const [starting, setStarting] = useState(false);
  const follow = useRef<AbortController | null>(null);
  // Ref estable: si el callback cambiara en cada render, el efecto de carga
  // se repetiria y reproduciria la ejecucion activa por duplicado.
  const activity = useRef(onActivity);
  activity.current = onActivity;
  const returned = useRef(onReturned);
  returned.current = onReturned;

  const followRun = useCallback(
    (runId: string) => {
      follow.current?.abort();
      const controller = new AbortController();
      follow.current = controller;
      followed.current.add(runId);
      dispatch({ type: "running", runId });
      setChanges(null);
      const watch = watchReturned((message) => returned.current?.([message]));
      const receive = (event: RunEvent) => {
        watch(event);
        dispatch({ type: "event", event });
      };
      api
        // Tras abortar (cambio de conversacion) puede llegar aun un trozo ya leido: se descarta.
        .followRun(runId, (event) => !controller.signal.aborted && receive(event), controller.signal)
        .then(async () => {
          if (controller.signal.aborted) return;
          const files = await api.getChanges(runId).catch(() => []);
          if (files.length) setChanges({ runId, files });
        })
        .catch((e: unknown) => setError(String(e)))
        .finally(() => activity.current?.());
    },
    [api],
  );

  // Recargar desde el motor: al abrir la conversacion o cuando otro dispositivo
  // (el movil, otra ventana) escribe en ella.
  const [reloadKey, setReloadKey] = useState(0);
  const runIdRef = useRef<string | null>(null);
  runIdRef.current = state.runId;
  const sending = useRef(false);
  const followed = useRef(new Set<string>()); // ejecuciones que ya sigue esta ventana

  useEffect(() => {
    follow.current?.abort();
    setError(null);
    if (!conversationId) {
      dispatch({ type: "reset", state: emptyChat });
      setConversation(null);
      return;
    }
    let cancelled = false;
    const recover = new AbortController();
    api
      .getConversation(conversationId)
      .then((detail) => {
        if (cancelled) return;
        setConversation(detail.conversation);
        // Con una ejecucion en curso, lo guardado despues de arrancar lo reconstruye la
        // reproduccion SSE (desde el evento 0).
        const messages = detail.active_run_id ? detail.messages.slice(0, detail.active_run_base ?? undefined) : detail.messages;
        dispatch({ type: "reset", state: { ...emptyChat, items: fromMessages(messages, detail.message_times ?? []) } });
        if (detail.active_run_id) followRun(detail.active_run_id);
        // Lo que dejaste en espera en una ejecucion que se detuvo o fallo sin tener esto abierto.
        const left = sentHere().filter((s) => s.conversation === conversationId && s.run !== detail.active_run_id);
        for (const run of new Set(left.map((s) => s.run))) {
          const watch = watchReturned((message) => returned.current?.([message]));
          api
            .followRun(run, (event) => !cancelled && watch(event), recover.signal)
            .catch(() => storeSent(sentHere().filter((s) => s.run !== run))); // el motor ya no la recuerda
        }
      })
      .catch((e: unknown) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
      recover.abort();
      follow.current?.abort();
    };
  }, [api, conversationId, followRun, reloadKey]);

  useEffect(() => {
    if (!conversationId) return;
    return api.onEngineEvent((event) => {
      if (event.type === "resync") {
        if (!runIdRef.current && !sending.current) setReloadKey((k) => k + 1);
        return;
      }
      if (event.conversation_id !== conversationId) return;
      if (event.type === "conversation.updated") {
        api.getConversation(conversationId).then((d) => setConversation(d.conversation)).catch(() => {});
      } else if (event.type === "run.started" || event.type === "run.finished") {
        // Una ejecucion que no lanzo esta ventana: engancharse (o mostrar su resultado).
        if (sending.current || (event.run_id && followed.current.has(event.run_id))) return;
        setReloadKey((k) => k + 1);
      }
    });
  }, [api, conversationId]);

  const send = useCallback(
    async (text: string, attachments: { id: string; view: UserAttachment }[] = [], opts: { voice?: boolean; research?: boolean } = {}) => {
      if (!conversationId || sending.current) return false;
      setError(null);
      // Trabajando: el mensaje espera en su cola (lo pinta el evento message.queued).
      const working = runIdRef.current;
      if (!working) dispatch({ type: "user", text, attachments: attachments.map((a) => a.view) });
      sending.current = true;
      setStarting(true);
      try {
        const { run_id, queued_id } = await api.sendMessage(conversationId, text, attachments.map((a) => a.id), opts);
        if (queued_id) storeSent([...sentHere(), { id: queued_id, run: run_id, conversation: conversationId }]);
        if (!working && !queued_id) followRun(run_id);
        // Justo termino al enviarlo, o ya trabajaba por otro dispositivo: el motor manda.
        else if (run_id !== working) setReloadKey((k) => k + 1);
        activity.current?.();
      } catch (e) {
        setError(String(e));
        // No llego a ninguna parte: que no haya que volver a escribirlo.
        if (working) returned.current?.([{ text, attachments }]);
      } finally {
        sending.current = false;
        setStarting(false);
      }
      return true;
    },
    [api, conversationId, followRun],
  );

  const unqueue = useCallback(
    async (queuedId: string) => {
      const runId = runIdRef.current;
      if (!runId) return;
      await api.unqueueMessage(runId, queuedId).catch((e: unknown) => {
        // 404: lo acaba de leer. Aparecera en la conversacion.
        if (e instanceof ApiError && e.status === 404) toast("Yarbis ya lo ha leído.");
        else setError(String(e));
      });
    },
    [api],
  );

  /** Detiene lo que hace y atiende ya lo que espera. */
  const sendNow = useCallback(async () => {
    const runId = runIdRef.current;
    if (!runId || sending.current) return;
    sending.current = true;
    try {
      await api.sendQueueNow(runId);
      setReloadKey((k) => k + 1);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) setError(String(e));
    } finally {
      sending.current = false;
    }
  }, [api]);

  const regenerate = useCallback(async () => {
    if (!conversationId || sending.current || runIdRef.current) return;
    setError(null);
    sending.current = true;
    setStarting(true);
    try {
      const { run_id } = await api.regenerate(conversationId);
      dispatch({ type: "drop-last-turn" });
      followRun(run_id);
      activity.current?.();
    } catch (e) {
      setError(String(e));
    } finally {
      sending.current = false;
      setStarting(false);
    }
  }, [api, conversationId, followRun]);

  /** Cambia el texto de tu ultimo mensaje y vuelve a pedir la respuesta. */
  const edit = useCallback(
    async (text: string) => {
      if (!conversationId || sending.current || runIdRef.current || !text.trim()) return;
      setError(null);
      sending.current = true;
      setStarting(true);
      try {
        const { run_id } = await api.editMessage(conversationId, text.trim());
        dispatch({ type: "edit-last-turn", text: text.trim() });
        followRun(run_id);
        activity.current?.();
      } catch (e) {
        setError(String(e));
      } finally {
        sending.current = false;
        setStarting(false);
      }
    },
    [api, conversationId, followRun],
  );

  const cancel = useCallback(async () => {
    if (state.runId) await api.cancelRun(state.runId).catch((e: unknown) => setError(String(e)));
  }, [api, state.runId]);

  const decide = useCallback(
    async (requestId: string, allowed: boolean, remember = false) => {
      const runId = state.runId;
      if (!runId) return;
      try {
        await api.decidePermission(runId, requestId, allowed, remember);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) {
          // Vencio o ya se respondio desde otro dispositivo: la tarjeta sobra.
          dispatch({ type: "event", event: { type: "permission.resolved", run_id: runId, request_id: requestId, allowed: false, remember: false } });
          toast("Esa solicitud ya no estaba pendiente (venció o se respondió desde otro dispositivo).");
          return;
        }
        setError(String(e));
      }
    },
    [api, state.runId],
  );

  const updateConversation = useCallback(
    async (patch: Parameters<ApiClient["patchConversation"]>[1]) => {
      if (!conversationId) return;
      setConversation(await api.patchConversation(conversationId, patch));
      activity.current?.();
    },
    [api, conversationId],
  );

  const revert = useCallback(async () => {
    if (!changes) return;
    try {
      await api.revertRun(changes.runId);
      setChanges(null);
    } catch (e) {
      setError(String(e));
    }
  }, [api, changes]);

  return {
    state,
    conversation,
    error,
    setError,
    changes,
    send,
    unqueue,
    sendNow,
    regenerate,
    edit,
    cancel,
    decide,
    revert,
    updateConversation,
    running: state.runId !== null,
    /** Ejecutando o a punto de empezar (se puede escribir igual: el mensaje espera su turno). */
    busy: state.runId !== null || starting,
  };
}
