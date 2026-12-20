import { describe, expect, it } from "vitest";
import { clampOffset, coverScale } from "../components/AvatarCropper";
import { findMatches, fold } from "../components/ChatSearch";
import { greeting } from "../components/ChatView";
import { normalize } from "./appearance";
import { addUserMessage, dayKey, dayLabel, editLastTurn, timeLabel, emptyChat, fromMessages, type ChatItem } from "./chat-state";
import { wantsHaptic, wantsSound } from "./sounds";

describe("respuesta al enviar y recibir", () => {
  it("cada modo decide sonido y vibracion", () => {
    expect([wantsSound("off"), wantsHaptic("off")]).toEqual([false, false]);
    expect([wantsSound("sound"), wantsHaptic("sound")]).toEqual([true, false]);
    expect([wantsSound("sound_always"), wantsHaptic("sound_always")]).toEqual([true, false]);
    expect([wantsSound("haptic"), wantsHaptic("haptic")]).toEqual([false, true]);
    expect([wantsSound("both"), wantsHaptic("both")]).toEqual([true, true]);
  });

  it("migra el interruptor de sonidos de la 2.9", () => {
    expect(normalize({ ui_sounds: true } as never).ui_feedback).toBe("sound");
    expect(normalize({ ui_sounds: false } as never).ui_feedback).toBe("off");
    expect("ui_sounds" in normalize({ ui_sounds: true } as never)).toBe(false);
    expect(normalize({}).ui_feedback).toBe("off");
  });
});

describe("horas y dias de los mensajes", () => {
  const now = new Date(2026, 11, 15, 18, 0);
  it("etiqueta Hoy, Ayer, dia de la semana y fecha", () => {
    expect(dayLabel(new Date(2026, 11, 15, 9).toISOString(), now)).toBe("Hoy");
    expect(dayLabel(new Date(2026, 11, 14, 23).toISOString(), now)).toBe("Ayer");
    expect(dayLabel(new Date(2026, 11, 11, 10).toISOString(), now)).toMatch(/^[A-ZÁÉÍÓÚ]/);
    expect(dayLabel(new Date(2026, 10, 2).toISOString(), now)).toMatch(/2/);
    expect(dayLabel(new Date(2025, 10, 2).toISOString(), now)).toMatch(/2025/);
    expect(timeLabel(new Date(2026, 11, 15, 9, 5).toISOString(), now)).toMatch(/^Hoy · 0?9:05$/);
    expect(timeLabel(new Date(2026, 11, 14, 23, 40).toISOString(), now)).toMatch(/^Ayer · 23:40$/);
    expect(timeLabel(new Date(2026, 10, 2, 8).toISOString(), now)).toMatch(/^2 nov\.? · 0?8:00$/);
    expect(timeLabel(new Date(2025, 10, 2, 8).toISOString(), now)).toMatch(/2025 · 0?8:00$/);
  });

  it("dos horas del mismo dia comparten clave", () => {
    expect(dayKey(new Date(2026, 0, 1, 1).toISOString())).toBe(dayKey(new Date(2026, 0, 1, 23).toISOString()));
  });

  it("fromMessages reparte las horas por mensaje", () => {
    const items = fromMessages(
      [
        { role: "user", content: [{ type: "text", text: "hola" }] },
        { role: "assistant", content: [{ type: "text", text: "buenas" }] },
      ],
      ["2026-12-15T10:00:00Z", "2026-12-15T10:00:05Z"],
    );
    expect(items.map((i) => (i.kind === "notice" ? null : i.at))).toEqual(["2026-12-15T10:00:00Z", "2026-12-15T10:00:05Z"]);
  });

  it("editar el ultimo turno cambia el texto y quita la respuesta", () => {
    let state = addUserMessage(emptyChat, "uno");
    state = { ...state, items: [...state.items, { kind: "assistant", key: "a", text: "r", thinking: "", tools: [], streaming: false }] };
    const edited = editLastTurn(state, "dos");
    expect(edited.items.map((i) => i.kind)).toEqual(["user"]);
    expect((edited.items[0] as Extract<ChatItem, { kind: "user" }>).text).toBe("dos");
  });

  it("saluda segun la hora", () => {
    expect(greeting(new Date(2026, 0, 1, 8))).toBe("Buenos días");
    expect(greeting(new Date(2026, 0, 1, 15))).toBe("Buenas tardes");
    expect(greeting(new Date(2026, 0, 1, 22))).toBe("Buenas noches");
    expect(greeting(new Date(2026, 0, 1, 3))).toBe("Buenas noches");
  });
});

describe("buscar en la conversacion", () => {
  const items: ChatItem[] = [
    { kind: "user", key: "u1", text: "¿Qué es la Canción de Rolando?" },
    { kind: "assistant", key: "a1", text: "Un cantar de gesta.", thinking: "", tools: [], streaming: false },
    { kind: "notice", key: "n1", tone: "info", text: "cancion" },
    { kind: "user", key: "u2", text: "otra CANCION" },
  ];
  it("ignora tildes y mayusculas, y salta los avisos", () => {
    expect(fold("Canción")).toBe("cancion");
    expect(findMatches(items, "cancion")).toEqual([0, 3]);
    expect(findMatches(items, "c")).toEqual([]);
  });
});

describe("recorte del avatar", () => {
  it("la imagen cubre el recuadro y no deja huecos", () => {
    expect(coverScale(480, 960, 240)).toBe(0.5);
    expect(clampOffset(500, 300, 240)).toBe(30);
    expect(clampOffset(-500, 300, 240)).toBe(-30);
    expect(clampOffset(10, 240, 240)).toBe(0);
  });
});

describe("buscar texto dentro de la conversacion", () => {
  it("encuentra cada aparicion sin importar tildes ni mayusculas y da posiciones del original", async () => {
    const { findInText, foldMap } = await import("./text-search");
    expect(findInText("Canción y CANCION, cancion", "cancion")).toEqual([
      [0, 7],
      [10, 17],
      [19, 26],
    ]);
    expect(findInText("hola", "h")).toEqual([]);
    // Una ligadura se separa al quitar tildes: las posiciones siguen apuntando al original.
    const { folded, map } = foldMap("ﬁn ñu");
    expect(folded).toBe("fin nu");
    expect(map[3]).toBe(2);
    expect(findInText("el ﬁn", "fin")).toEqual([[3, 5]]);
  });

  it("une nodos de texto: encuentra palabras partidas por negritas", async () => {
    const { findRanges } = await import("./text-search");
    const root = document.createElement("div");
    root.innerHTML = "hola <b>equi</b>dna y equidna";
    const ranges = findRanges(root, "equidna");
    expect(ranges.map((r) => r.toString())).toEqual(["equidna", "equidna"]);
    expect(ranges[0]!.startContainer.textContent).toBe("equi");
  });
});
