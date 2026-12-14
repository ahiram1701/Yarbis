import { describe, expect, it } from "vitest";
import { dateGroup, groupByDate, normalize, parseEngineDate, relativeTime } from "./dates";

const now = new Date(2026, 11, 13, 10, 0);
const at = (y: number, m: number, d: number, h = 12) => new Date(y, m, d, h).toISOString();

describe("dateGroup", () => {
  it("clasifica por dias naturales, no por horas", () => {
    expect(dateGroup(at(2026, 11, 13, 0), now)).toBe("Hoy");
    expect(dateGroup(at(2026, 11, 12, 23), now)).toBe("Ayer");
    expect(dateGroup(at(2026, 11, 8), now)).toBe("Últimos 7 días");
    expect(dateGroup(at(2026, 10, 20), now)).toBe("Últimos 30 días");
    expect(dateGroup(at(2025, 0, 1), now)).toBe("Más antiguas");
  });

  it("trata fechas futuras o invalidas sin romper", () => {
    expect(dateGroup(at(2026, 11, 14), now)).toBe("Hoy");
    expect(dateGroup("no-es-fecha", now)).toBe("Más antiguas");
  });
});

describe("groupByDate", () => {
  it("conserva el orden y omite grupos vacios", () => {
    const items = [
      { id: "a", updated_at: at(2026, 11, 13) },
      { id: "b", updated_at: at(2025, 0, 1) },
      { id: "c", updated_at: at(2026, 11, 13, 8) },
    ];
    expect(groupByDate(items, now)).toEqual([
      { group: "Hoy", items: [items[0], items[2]] },
      { group: "Más antiguas", items: [items[1]] },
    ]);
  });
});

describe("normalize", () => {
  it("ignora tildes y mayusculas", () => {
    expect(normalize("Canción ÁRBOL")).toBe("cancion arbol");
  });
});

describe("fechas del motor", () => {
  it("sin zona se leen como UTC (SQLite pierde la zona)", () => {
    expect(parseEngineDate("2026-12-13T10:00:00").toISOString()).toBe("2026-12-13T10:00:00.000Z");
    expect(parseEngineDate("2026-12-13T10:00:00+00:00").toISOString()).toBe("2026-12-13T10:00:00.000Z");
  });

  it("tiempo relativo", () => {
    const base = new Date(2026, 11, 13, 10, 0);
    const ago = (ms: number) => new Date(base.getTime() - ms).toISOString();
    expect(relativeTime(ago(20_000), base)).toBe("ahora");
    expect(relativeTime(ago(5 * 60_000), base)).toBe("hace 5 min");
    expect(relativeTime(ago(3 * 3600_000), base)).toBe("hace 3 h");
    expect(relativeTime(new Date(2026, 11, 12, 22).toISOString(), base)).toBe("ayer");
  });
});
