import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type ApiClient } from "../api/client";
import type { RunEvent } from "../api/types";
import { useChat } from "../hooks/useChat";

const message = { role: "user", content: [{ type: "text", text: "no me pierdas" }] };
const queued = { type: "message.queued", run_id: "r1", queued_id: "q1", message };
const returned = { type: "message.unqueued", run_id: "r1", queued_id: "q1", reason: "returned" };
const delivered = { type: "message.delivered", run_id: "r1", queued_id: "q1", message };
const failed = { type: "run.failed", run_id: "r1", error: "sin conexion" };

const fakeApi = (followRun: (run: string, on: (e: RunEvent) => void) => Promise<void>) =>
  ({
    getConversation: async (id: string) => ({ conversation: { id, settings: {} }, messages: [], active_run_id: null }),
    onEngineEvent: () => () => {},
    getChanges: async () => [],
    followRun: vi.fn(followRun),
  }) as unknown as ApiClient;
const replay = (events: object[]) => async (_: string, on: (e: RunEvent) => void) => events.forEach((e) => on(e as RunEvent));

describe("lo que quedo en espera sin tener la conversacion abierta", () => {
  beforeEach(() => sessionStorage.setItem("yarbis.queued", JSON.stringify([{ id: "q1", run: "r1", conversation: "a" }])));

  it("vuelve al cuadro una sola vez si la ejecucion fallo", async () => {
    const api = fakeApi(replay([queued, returned, failed]));
    const back = vi.fn();
    const { rerender } = renderHook(({ id }) => useChat(api, id, undefined, back), { initialProps: { id: "b" } });
    await act(async () => {});
    expect(api.followRun).not.toHaveBeenCalled(); // es de otra conversacion
    rerender({ id: "a" });
    await waitFor(() => expect(back).toHaveBeenCalledWith([{ text: "no me pierdas", attachments: [] }]));
    rerender({ id: "b" });
    rerender({ id: "a" });
    await act(async () => {});
    expect(back).toHaveBeenCalledOnce();
  });

  it("no vuelve si se entrego, y se olvida si el motor ya no recuerda la ejecucion", async () => {
    for (const follow of [replay([queued, delivered]), async () => Promise.reject(new ApiError(404, "no"))]) {
      sessionStorage.setItem("yarbis.queued", JSON.stringify([{ id: "q1", run: "r1", conversation: "a" }]));
      const api = fakeApi(follow);
      const back = vi.fn();
      const { unmount } = renderHook(() => useChat(api, "a", undefined, back));
      await waitFor(() => expect(sessionStorage.getItem("yarbis.queued")).toBe("[]"));
      expect(back).not.toHaveBeenCalled();
      unmount();
    }
  });
});
