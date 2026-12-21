import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ArtifactInfo } from "../api/types";
import { ConversationArtifacts, popoverStyle } from "../components/ConversationArtifacts";

const item = (id: string, title: string, extra: Partial<ArtifactInfo> = {}): ArtifactInfo =>
  ({
    id,
    conversation_id: "c1",
    title,
    kind: "markdown",
    version: 1,
    updated_at: "2026-12-20T10:00:00Z",
    pinned: false,
    shared: false,
    ...extra,
  }) as ArtifactInfo;

describe("artefactos de la conversación", () => {
  it("no muestra el botón si la conversación no tiene artefactos", async () => {
    const listArtifacts = vi.fn().mockResolvedValue([]);
    render(<ConversationArtifacts api={{ listArtifacts }} conversationId="c1" latest={null} onOpen={() => {}} />);
    await waitFor(() => expect(listArtifacts).toHaveBeenCalledWith("c1"));
    expect(screen.queryByRole("button", { name: /Artefactos de esta conversación/ })).toBeNull();
  });

  it("cuenta, lista y abre el artefacto elegido", async () => {
    const listArtifacts = vi.fn().mockResolvedValue([item("b", "Diagrama", { kind: "mermaid", version: 3 }), item("a", "Informe", { pinned: true })]);
    const onOpen = vi.fn();
    const onOpenGallery = vi.fn();
    render(<ConversationArtifacts api={{ listArtifacts }} conversationId="c1" latest={null} openId="a" onOpen={onOpen} onOpenGallery={onOpenGallery} />);
    const button = await screen.findByRole("button", { name: "Artefactos de esta conversación (2)" });
    fireEvent.click(button);
    const rows = screen.getAllByTestId("conversation-artifact");
    expect(rows.map((r) => r.textContent)).toEqual([expect.stringContaining("Informe"), expect.stringContaining("v3")]);
    expect(rows[0]?.getAttribute("aria-current")).toBe("true");
    fireEvent.click(rows[1]!);
    expect(onOpen).toHaveBeenCalledWith("b");
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(button);
    fireEvent.click(screen.getByRole("button", { name: "Ver todos los artefactos" }));
    expect(onOpenGallery).toHaveBeenCalled();
  });

  it("se recarga cuando Yarbis crea o edita un artefacto", async () => {
    const listArtifacts = vi.fn().mockResolvedValueOnce([]).mockResolvedValue([item("a", "Nuevo")]);
    const { rerender } = render(<ConversationArtifacts api={{ listArtifacts }} conversationId="c1" latest={null} onOpen={() => {}} />);
    await waitFor(() => expect(listArtifacts).toHaveBeenCalledTimes(1));
    rerender(<ConversationArtifacts api={{ listArtifacts }} conversationId="c1" latest={{ id: "a", version: 1 }} onOpen={() => {}} />);
    expect(await screen.findByRole("button", { name: "Artefactos de esta conversación (1)" })).toBeTruthy();
    rerender(<ConversationArtifacts api={{ listArtifacts }} conversationId="c1" latest={{ id: "a", version: 2 }} onOpen={() => {}} />);
    await waitFor(() => expect(listArtifacts).toHaveBeenCalledTimes(3));
  });
});

describe("posición de la lista", () => {
  const rect = (left: number) => ({ left, bottom: 40 }) as DOMRect;
  it("queda dentro de la ventana en PC y a lo ancho en móvil", () => {
    expect(popoverStyle(rect(300), 1024)).toEqual({ top: 46, left: 300, width: 320 });
    expect(popoverStyle(rect(900), 1024)).toEqual({ top: 46, left: 696, width: 320 });
    expect(popoverStyle(rect(2), 1024)).toMatchObject({ left: 8 });
    expect(popoverStyle(rect(200), 375)).toEqual({ top: 46, left: 8, right: 8 });
  });
});
