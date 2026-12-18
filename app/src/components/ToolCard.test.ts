import { describe, expect, it } from "vitest";
import { producedFiles } from "./ToolCard";

describe("ficheros de python_exec", () => {
  it("lee las lineas [fichero] de la salida", () => {
    const out = "total 42\n[fichero] abc123 image/png grafica_1.png\n[fichero] def456 application/vnd.ms-excel datos/ventas.xlsx\n(adjuntos en la carpeta: datos.csv)";
    expect(producedFiles(out)).toEqual([
      { id: "abc123", media: "image/png", name: "grafica_1.png" },
      { id: "def456", media: "application/vnd.ms-excel", name: "datos/ventas.xlsx" },
    ]);
    expect(producedFiles(undefined)).toEqual([]);
  });
});
