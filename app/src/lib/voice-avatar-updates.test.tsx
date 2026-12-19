import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { UpdateStatus } from "../api/types";
import { RemoteUpdateSection, UpdateBanner } from "../components/UpdateBanner";
import { VoiceAvatar } from "../components/VoiceAvatar";
import { DEFAULT_APPEARANCE, applyAppearance } from "./appearance";

describe("modo voz con tu avatar", () => {
  afterEach(() => act(() => applyAppearance(DEFAULT_APPEARANCE)));

  it("muestra el avatar elegido (emoji o vivo) y su estado", () => {
    act(() => applyAppearance({ ...DEFAULT_APPEARANCE, assistant_avatar: "🦊" }));
    const { rerender } = render(<VoiceAvatar state="listening" micLevel={0.3} speakerLevel={() => 0} />);
    expect(screen.getByTestId("voice-avatar")).toHaveAttribute("data-voice-state", "listening");
    expect(screen.getByText("🦊")).toBeInTheDocument();

    act(() => applyAppearance({ ...DEFAULT_APPEARANCE, assistant_avatar: "live:ondas" }));
    rerender(<VoiceAvatar state="speaking" micLevel={0} speakerLevel={() => 0.5} />);
    expect(screen.getByTestId("live-avatar")).toHaveAttribute("data-state", "speaking");
  });
});

function fakeApi(status: UpdateStatus) {
  let listener: (event: { type: string }) => void = () => {};
  const api = {
    appUpdate: vi.fn(async () => status),
    installAppUpdate: vi.fn(async () => ({ ...status })),
    checkAppUpdate: vi.fn(async () => ({ ...status, checking: true })),
    onEngineEvent: (fn: typeof listener) => {
      listener = fn;
      return () => {};
    },
  };
  return { api: api as unknown as ApiClient, raw: api, emit: (type: string) => listener({ type }) };
}

const BASE: UpdateStatus = { current: "2.16.0", available: "2.17.0", notes: null, state: "idle", error: null, desktop_connected: true, install_requested: false, checking: false };

describe("actualizar desde la PWA", () => {
  afterEach(cleanup);
  it("ofrece la version nueva y se la pide a la computadora", async () => {
    const { api, raw } = fakeApi(BASE);
    render(<UpdateBanner api={api} />);
    expect(await screen.findByText(/versión nueva de Yarbis: 2.17.0/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Actualizar" }));
    expect(await screen.findByText("Pedido a tu computadora…")).toBeInTheDocument();
    expect(raw.installAppUpdate).toHaveBeenCalledOnce();
  });

  it("sin la computadora conectada explica que hay que abrirla", async () => {
    const { api } = fakeApi({ ...BASE, desktop_connected: false });
    render(<UpdateBanner api={api} />);
    expect(await screen.findByText(/Abre Yarbis en tu computadora/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Actualizar" })).toBeNull();
  });

  it("muestra el paso en que va y se refresca con los eventos del motor", async () => {
    const { api, raw, emit } = fakeApi(BASE);
    render(<UpdateBanner api={api} />);
    await screen.findByText(/2.17.0/);
    raw.appUpdate.mockResolvedValue({ ...BASE, state: "installing" });
    await act(async () => emit("app.update.changed"));
    expect(await screen.findByText(/Instalando/)).toBeInTheDocument();
  });

  it("al dia: no hay banner", async () => {
    const { api, raw } = fakeApi({ ...BASE, available: null });
    render(<UpdateBanner api={api} />);
    await act(async () => {});
    expect(raw.appUpdate).toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("«Buscar actualizaciones» espera a la computadora y muestra lo que encontró", async () => {
    const { api, raw, emit } = fakeApi({ ...BASE, available: null });
    render(<RemoteUpdateSection api={api} />);
    const button = await screen.findByRole("button", { name: /Buscar actualizaciones/ });
    // Como el motor real: mientras el escritorio no contesta, el estado dice «buscando».
    raw.appUpdate.mockImplementation(async () => ({ ...BASE, available: null, checking: true }));
    fireEvent.click(button);
    expect(await screen.findByRole("button", { name: /Buscando/ })).toBeDisabled();
    expect(raw.checkAppUpdate).toHaveBeenCalledOnce();
    // La computadora busco y contesto: hay una nueva.
    raw.appUpdate.mockResolvedValue({ ...BASE, checking: false });
    await act(async () => emit("app.update.changed"));
    expect(await screen.findByRole("button", { name: "Actualizar Yarbis" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Buscar actualizaciones/ })).toBeEnabled();
  });

  it("sin novedades dice que acaba de buscar", async () => {
    const { api, raw, emit } = fakeApi({ ...BASE, available: null });
    render(<RemoteUpdateSection api={api} />);
    const button = await screen.findByRole("button", { name: /Buscar actualizaciones/ });
    raw.appUpdate.mockImplementation(async () => ({ ...BASE, available: null, checking: true }));
    fireEvent.click(button);
    await screen.findByRole("button", { name: /Buscando/ });
    raw.appUpdate.mockResolvedValue({ ...BASE, available: null, checking: false });
    await act(async () => emit("app.update.changed"));
    expect(await screen.findByText(/Acabo de buscar/)).toBeInTheDocument();
  });

  it("si la computadora contesta antes que el pedido, no se queda «Buscando…»", async () => {
    const { api, raw, emit } = fakeApi({ ...BASE, available: null });
    // El informe del escritorio llega primero; la respuesta del pedido (checking) despues.
    raw.checkAppUpdate.mockImplementation(async () => {
      // Como fetch: cada lectura es un objeto nuevo.
      raw.appUpdate.mockImplementation(async () => ({ ...BASE, checking: false }));
      await act(async () => emit("app.update.changed"));
      return { ...BASE, available: null, checking: true };
    });
    render(<RemoteUpdateSection api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: /Buscar actualizaciones/ }));
    expect(await screen.findByRole("button", { name: "Actualizar Yarbis" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Buscar actualizaciones/ })).toBeEnabled();
  });
});
