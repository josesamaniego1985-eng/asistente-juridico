import { describe, expect, it } from "vitest";
import { separarEventos } from "./sse";

describe("separarEventos", () => {
  it("lee eventos completos y guarda el trozo incompleto", () => {
    const { eventos, resto } = separarEventos(
      'event: inicio\ndata: {"conversacion_id":"a1"}\n\nevent: token\ndata: {"texto":"Hol',
    );
    expect(eventos).toEqual([{ evento: "inicio", datos: { conversacion_id: "a1" } }]);
    expect(resto).toBe('event: token\ndata: {"texto":"Hol');
  });

  it("acepta saltos de línea de Windows e ignora los pings", () => {
    const { eventos } = separarEventos(': ping\r\n\r\nevent: fin\r\ndata: {"borrador":null}\r\n\r\n');
    expect(eventos).toEqual([{ evento: "fin", datos: { borrador: null } }]);
  });
});
