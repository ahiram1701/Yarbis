/** Lo escrito sin enviar en cada conversacion: no se pierde al cambiar de una a otra. */
const key = (conversationId: string) => `yarbis.draft.${conversationId}`;

export function loadDraft(conversationId: string): string {
  try {
    return sessionStorage.getItem(key(conversationId)) ?? "";
  } catch {
    return "";
  }
}

export function saveDraft(conversationId: string, text: string): void {
  try {
    if (text.trim()) sessionStorage.setItem(key(conversationId), text);
    else sessionStorage.removeItem(key(conversationId));
  } catch {
    // Sin almacenamiento (o lleno): el borrador vive solo en pantalla.
  }
}
