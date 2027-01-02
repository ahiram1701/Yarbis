import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { AutomationInfo } from "../api/types";
import { MessageView } from "../components/MessageView";
import { ToolCard } from "../components/ToolCard";
import { describeAccess, describeTrigger, everyLabel, newTrigger, parseAutomation, proposedId, specOf } from "./automations";

const ID = "0123456789abcdef0123456789abcdef";
const RULE: AutomationInfo = {
  id: ID,
  name: "Precio",
  trigger: { kind: "watch", source: "web", url: "https://x.test", tool: "", args: {}, every_minutes: 120, match_line: "Precio" },
  condition: { op: "below", value: "100" },
  action: { kind: "agent", prompt: "Dime el precio", tools: [] },
  status: "proposed",
  version: 3,
  created_by: "yarbis",
  conversation_id: null,
  next_check_at: null,
  last_fired_at: null,
  last_result: null,
  last_error: null,
  failures: 0,
  has_secret: false,
  created_at: "2027-01-02T10:00:00Z",
};
const PROMPT = "[Automatización «Precio», 2027-01-02 10:00]\nDime el precio\n\n(Disparo automático: …)\n\n<evento-1>\nx\n</evento-1>";

describe("automatizaciones", () => {
  it("dice entero lo que se va a aprobar", () => {
    expect(describeTrigger(RULE)).toBe("Cuando cambie https://x.test, mirando cada 2 h, solo las líneas con «Precio», si baja de 100.");
    expect(describeTrigger({ trigger: { ...newTrigger("mcp"), tool: "mcp__gmail__search", args: { query: "is:unread" } } as never })).toContain(
      'mcp__gmail__search con {"query":"is:unread"}',
    );
    expect(describeAccess({ trigger: { kind: "hook" }, action: { kind: "agent", prompt: "x", tools: ["mcp__gmail__get"] } })).toContain("mcp__gmail__get");
    expect([everyLabel(5), everyLabel(1440), everyLabel(2880)]).toEqual(["cada 5 min", "cada día", "cada 2 días"]);
    expect(Object.keys(specOf(RULE))).toEqual(["name", "trigger", "condition", "action"]);
  });

  it("reconoce el disparo y la propuesta del motor", () => {
    expect(parseAutomation(PROMPT)).toEqual({ name: "Precio", instruction: "Dime el precio" });
    expect(parseAutomation("hola")).toBeNull();
    expect(proposedId(`Automatizacion propuesta (id=${ID}): «Precio».`)).toBe(ID);
    expect(proposedId("No pude")).toBeNull();
  });

  it("el disparo se pinta como marca, sin los datos crudos", () => {
    render(<MessageView item={{ kind: "user", key: "u", text: PROMPT }} />);
    expect(screen.getByTestId("followup-marker").textContent).toContain("Dime el precio");
    expect(screen.queryByText(/evento-1/)).toBeNull();
  });

  it("la propuesta del chat se activa con la version que se ve", async () => {
    let rule = RULE;
    const activateAutomation = vi.fn(async () => (rule = { ...rule, status: "active" }));
    const api = { listAutomations: async () => [rule], onEngineEvent: () => () => {}, activateAutomation } as unknown as ApiClient;
    render(
      <ToolCard
        api={api}
        tool={{ id: "t", name: "automation_propose", input: {}, status: "done", output: `Automatizacion propuesta (id=${ID})` } as never}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Activar" }));
    await waitFor(() => expect(screen.getByTestId("automation-card").textContent).toContain("Activa"));
    expect(activateAutomation).toHaveBeenCalledWith(ID, 3);
    expect(screen.queryByRole("button", { name: "Activar" })).toBeNull();
  });

  it("un webhook activado solo ofrece crear su secreto", async () => {
    const rule = { ...RULE, status: "active", trigger: { kind: "hook" } };
    const automationSecret = vi.fn(async () => ({ url: "http://127.0.0.1:8767/hooks/x", secret: "s3cr3t" }));
    const api = { listAutomations: async () => [rule], onEngineEvent: () => () => {}, automationSecret } as unknown as ApiClient;
    const output = `Automatizacion activada (id=${ID}): «Precio».`;
    render(<ToolCard api={api} tool={{ id: "t", name: "automation_propose", input: {}, status: "done", output } as never} />);
    fireEvent.click(await screen.findByRole("button", { name: "Crear secreto" }));
    expect((await screen.findByTestId("automation-secret")).textContent).toContain("s3cr3t");
    expect(automationSecret).toHaveBeenCalledWith(ID);
  });
});
