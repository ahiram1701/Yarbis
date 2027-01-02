import { act, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { ArtifactPanel } from "../components/ArtifactPanel";

it("al salir de «Todo permitido» con el panel abierto, la app vuelve a pedir permiso para la IA", async () => {
  let allowed = true; // permiso que da el modo, no guardado
  const askFromArtifact = vi.fn(async () => "hola");
  const artifact = { id: "a", conversation_id: "c", title: "App", kind: "html", version: 1, versions: [1], content: "<p>x</p>" };
  const api = { getArtifact: async () => ({ ...artifact, ai_allowed: allowed }), askFromArtifact } as unknown as ApiClient;
  const { container } = render(<ArtifactPanel api={api} artifactId="a" refresh={0} onClose={() => {}} />);
  const frame = await waitFor(() => container.querySelector("iframe")!.contentWindow!);
  const ask = (id: number) =>
    act(async () => {
      window.dispatchEvent(new MessageEvent("message", { source: frame, data: { yarbisCall: id, op: "ask", args: { prompt: "x" } } }));
    });

  await ask(1);
  await waitFor(() => expect(askFromArtifact).toHaveBeenCalledTimes(1));
  expect(screen.queryByText(/quiere usar la IA/)).toBeNull();

  allowed = false;
  await ask(2);
  expect(await screen.findByText(/quiere usar la IA/)).toBeTruthy();
  expect(askFromArtifact).toHaveBeenCalledTimes(1);
});
