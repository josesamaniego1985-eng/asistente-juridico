// Lector de eventos SSE para una petición POST (EventSource solo admite GET).

export interface EventoSSE {
  evento: string;
  datos: unknown;
}

/** Separa un bloque de texto en eventos completos y devuelve lo que sobra para el próximo trozo. */
export function separarEventos(buffer: string): { eventos: EventoSSE[]; resto: string } {
  const normalizado = buffer.replace(/\r\n/g, "\n");
  const bloques = normalizado.split("\n\n");
  const resto = bloques.pop() ?? "";
  const eventos: EventoSSE[] = [];
  for (const bloque of bloques) {
    let evento = "message";
    const datos: string[] = [];
    for (const linea of bloque.split("\n")) {
      if (linea.startsWith("event:")) evento = linea.slice(6).trim();
      else if (linea.startsWith("data:")) datos.push(linea.slice(5).trimStart());
    }
    if (datos.length === 0) continue; // comentarios o pings
    eventos.push({ evento, datos: JSON.parse(datos.join("\n")) });
  }
  return { eventos, resto };
}

/** Envía la consulta y llama a `alRecibir` por cada evento, en el orden en que llegan. */
export async function consultarEnVivo(
  url: string,
  cuerpo: object,
  cabeceras: Record<string, string>,
  alRecibir: (e: EventoSSE) => void,
  senal?: AbortSignal,
): Promise<void> {
  const respuesta = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...cabeceras },
    body: JSON.stringify(cuerpo),
    signal: senal,
  });
  if (!respuesta.ok || !respuesta.body) {
    throw new Error(respuesta.status === 403 ? "Despacho no habilitado" : `Error ${respuesta.status}`);
  }
  const lector = respuesta.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) break;
    const { eventos, resto } = separarEventos(buffer + value);
    buffer = resto;
    eventos.forEach(alRecibir);
  }
  separarEventos(buffer + "\n\n").eventos.forEach(alRecibir);
}
