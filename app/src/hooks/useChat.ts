import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ApiError, type ApiClient } from "../api/client";
import { toast } from "../lib/toast";
import type { ConversationInfo, FileChange, Message, RunEvent } from "../api/types";
import { addUserMessage, applyEvent, dropLastTurn, editLastTurn, emptyChat, fromMessages, type ChatState, type UserAttachment } from "../lib/chat-state";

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

export function untilLastUserText(messages: Message[]): Message[] {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (m?.role === "user" && m.content.some((b) => b.type === "text")) return messages.slice(0, i + 1);
  }
  return messages;
}

export function useChat(api: ApiClient, conversationId: string | null, onActivity?: () => void) {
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

  const followRun = useCallback(
    (runId: string) => {
      follow.current?.abort();
      const controller = new AbortController();
      follow.current = controller;
      followed.current.add(runId);
      dispatch({ type: "running", runId });
      setChanges(null);
      api
        // Tras abortar (cambio de conversacion) puede llegar aun un trozo ya leido: se descarta.
        .followRun(runId, (event) => !controller.signal.aborted && dispatch({ type: "event", event }), controller.signal)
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
    api
      .getConversation(conversationId)
      .then((detail) => {
        if (cancelled) return;
        setConversation(detail.conversation);
        // Con una ejecucion en curso, lo persistido tras su mensaje de usuario
        // lo reconstruye la reproduccion SSE (desde el evento 0).
        const messages = detail.active_run_id ? untilLastUserText(detail.messages) : detail.messages;
        dispatch({ type: "reset", state: { ...emptyChat, items: fromMessages(messages, detail.message_times ?? []) } });
        if (detail.active_run_id) followRun(detail.active_run_id);
      })
      .catch((e: unknown) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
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
      if (!conversationId || sending.current || runIdRef.current) return false;
      setError(null);
      dispatch({ type: "user", text, attachments: attachments.map((a) => a.view) });
      sending.current = true;
      setStarting(true);
      try {
        const { run_id } = await api.sendMessage(conversationId, text, attachments.map((a) => a.id), opts);
        followRun(run_id);
        activity.current?.();
      } catch (e) {
        setError(String(e));
      } finally {
        sending.current = false;
        setStarting(false);
      }
      return true;
    },
    [api, conversationId, followRun],
  );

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
    regenerate,
    edit,
    cancel,
    decide,
    revert,
    updateConversation,
    running: state.runId !== null,
    /** Ejecutando o a punto de empezar: no se puede enviar otro mensaje. */
    busy: state.runId !== null || starting,
  };
}
