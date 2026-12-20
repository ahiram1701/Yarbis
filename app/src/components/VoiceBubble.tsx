import { useEffect, useState } from "react";
import type { ApiClient } from "../api/client";
import { useAppearance } from "../hooks/useAppearance";
import { useChat } from "../hooks/useChat";
import { closeVoiceBubble, openInMain, takeBubbleFirst } from "../lib/desktop";
import { FOLLOW_UP_MS, handsFreeConversation } from "./HandsFree";
import { VoiceMode } from "./VoiceMode";

/**
 * La burbuja flotante de la PC: «Oye Yarbis» con la ventana cerrada. Conversa en la misma
 * conversacion «Manos libres» del dia y se cierra sola cuando dejas de hablarle.
 */
export function VoiceBubble({ api }: { api: ApiClient }) {
  const appearance = useAppearance();
  const [session, setSession] = useState<{ conversationId: string; first: string } | null>(null);
  const chat = useChat(api, session?.conversationId ?? null);

  useEffect(() => {
    // Fondo transparente: solo se ve la pastilla.
    document.documentElement.classList.add("voice-bubble");
    const first = takeBubbleFirst();
    handsFreeConversation(api)
      .then((conversationId) => setSession({ conversationId, first }))
      .catch(() => void closeVoiceBubble());
  }, [api]);

  // Si no llega a estar lista (motor sin responder...), se cierra: una burbuja vacia e
  // invisible dejaria a la ventana principal sin escuchar.
  const ready = !!session && chat.conversation?.id === session.conversationId;
  useEffect(() => {
    if (ready) return;
    const timer = setTimeout(() => void closeVoiceBubble(), 15_000);
    return () => clearTimeout(timer);
  }, [ready]);

  if (!ready || !session) return null;
  return (
    <VoiceMode
      api={api}
      chat={chat}
      assistantName={appearance.assistant_name}
      variant="compact"
      firstMessage={session.first}
      idleCloseMs={FOLLOW_UP_MS}
      onExpand={() => void openInMain(session.conversationId)}
      onClose={() => void closeVoiceBubble()}
    />
  );
}
