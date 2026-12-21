<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from "vue";
import { consultarEnVivo, type EventoSSE } from "./sse";

interface Fuente {
  cita: string;
  url: string;
}

interface Turno {
  pregunta: string;
  respuesta: string;
  etapas: string[];
  fuentes: Fuente[];
  borrador: string | null;
  estado: "pensando" | "listo" | "error";
  error?: string;
}

const NOMBRES_ETAPA: Record<string, string> = {
  supervisor: "Supervisor",
  investigador: "Investigador",
  redactor: "Redactor",
  respuesta: "Respuesta",
};

const EJEMPLOS = [
  "¿Qué dice la Constitución sobre la inviolabilidad del domicilio?",
  "¿Puedo alegar que no conocía la ley?",
  "Redactá un escrito de amparo por un acto ilegítimo",
];

interface Usuario {
  usuario: string;
  nombre: string;
  despacho: string;
}

// Con BFF: la sesión vive en el servidor y el despacho sale del inicio de sesión.
// Sin BFF (API sola, para desarrollo): el despacho se elige a mano.
const modo = ref<"cargando" | "bff" | "login" | "directo">("cargando");
const usuario = ref<Usuario | null>(null);
const despacho = ref("despacho-demo");

onMounted(async () => {
  const r = await fetch("/auth/me", { credentials: "same-origin" });
  if (r.ok) {
    usuario.value = (await r.json()) as Usuario;
    despacho.value = usuario.value.despacho;
    modo.value = "bff";
  } else {
    modo.value = r.status === 401 ? "login" : "directo";
  }
});

async function cerrarSesion() {
  await fetch("/auth/logout", { method: "POST", credentials: "same-origin" });
  window.location.reload();
}
const consulta = ref("");
const turnos = reactive<Turno[]>([]);
const conversacionId = ref<string | null>(null);
const ocupado = ref(false);
const lista = ref<HTMLElement | null>(null);

function aplicar(turno: Turno, e: EventoSSE) {
  const d = e.datos as Record<string, unknown>;
  switch (e.evento) {
    case "inicio":
      conversacionId.value = d.conversacion_id as string;
      break;
    case "etapa": {
      const etapa = d.etapa as string;
      if (turno.etapas.at(-1) !== etapa) turno.etapas.push(etapa);
      break;
    }
    case "fuentes":
      turno.fuentes = d.fuentes as Fuente[];
      break;
    case "token":
      turno.respuesta += d.texto as string;
      break;
    case "fin":
      turno.borrador = (d.borrador as string | null) ?? null;
      turno.estado = "listo";
      break;
    case "error":
      turno.estado = "error";
      turno.error = "El asistente no pudo responder. Probá de nuevo.";
      break;
  }
}

async function enviar(texto = consulta.value) {
  const pregunta = texto.trim();
  if (pregunta.length < 3 || ocupado.value) return;
  consulta.value = "";
  ocupado.value = true;
  turnos.push({ pregunta, respuesta: "", etapas: [], fuentes: [], borrador: null, estado: "pensando" });
  const turno = turnos[turnos.length - 1];
  try {
    const conBff = modo.value === "bff";
    await consultarEnVivo(
      conBff ? "/api/v1/consultas/stream" : "/v1/consultas/stream",
      { consulta: pregunta, ...(conversacionId.value ? { conversacion_id: conversacionId.value } : {}) },
      conBff ? { "X-BFF": "1" } : { "X-Tenant-Id": despacho.value },
      (e) => {
        aplicar(turno, e);
        nextTick(() => lista.value?.scrollTo({ top: lista.value.scrollHeight }));
      },
    );
    if (turno.estado === "pensando") turno.estado = "listo";
  } catch (err) {
    turno.estado = "error";
    turno.error = err instanceof Error ? err.message : "Error de red";
  } finally {
    ocupado.value = false;
  }
}

function nuevaConversacion() {
  turnos.splice(0);
  conversacionId.value = null;
}
</script>

<template>
  <div class="pagina">
    <header>
      <div>
        <h1>Asistente jurídico</h1>
        <p class="sub">Demo de portafolio · normativa paraguaya pública (fichas de resumen de la BACN)</p>
      </div>
      <div v-if="modo === 'bff' || modo === 'directo'" class="controles">
        <div v-if="usuario" class="usuario">
          <strong>{{ usuario.nombre || usuario.usuario }}</strong>
          <span>{{ usuario.despacho }}</span>
        </div>
        <label v-else>
          Despacho
          <input v-model="despacho" :disabled="ocupado" aria-label="Despacho" />
        </label>
        <button class="secundario" :disabled="ocupado" @click="nuevaConversacion">Nueva conversación</button>
        <button v-if="usuario" class="secundario" @click="cerrarSesion">Salir</button>
      </div>
    </header>

    <section v-if="modo === 'login'" class="login">
      <p>Ingresá con la cuenta de tu despacho para usar el asistente.</p>
      <a class="boton" href="/auth/login">Iniciar sesión</a>
    </section>

    <main v-else-if="modo !== 'cargando'" ref="lista">
      <section v-if="turnos.length === 0" class="vacio">
        <p>Hacé una consulta. La respuesta llega en vivo, con las etapas de los agentes y las fuentes citadas.</p>
        <div class="ejemplos">
          <button v-for="ej in EJEMPLOS" :key="ej" class="ejemplo" @click="enviar(ej)">{{ ej }}</button>
        </div>
      </section>

      <article v-for="(t, i) in turnos" :key="i" class="turno">
        <p class="pregunta">{{ t.pregunta }}</p>

        <ol class="etapas" aria-label="Etapas">
          <li v-for="(et, j) in t.etapas" :key="j" :class="{ activa: t.estado === 'pensando' && j === t.etapas.length - 1 }">
            {{ NOMBRES_ETAPA[et] ?? et }}
          </li>
        </ol>

        <div class="respuesta" :aria-busy="t.estado === 'pensando'">
          <p v-if="t.respuesta === '' && t.estado === 'pensando'" class="espera">Pensando…</p>
          <p v-else class="texto">{{ t.respuesta }}</p>
          <p v-if="t.estado === 'error'" class="error">{{ t.error }}</p>
        </div>

        <details v-if="t.borrador" class="borrador" open>
          <summary>Borrador del escrito</summary>
          <pre>{{ t.borrador }}</pre>
        </details>

        <div v-if="t.fuentes.length" class="fuentes">
          <span>Fuentes:</span>
          <a v-for="f in t.fuentes" :key="f.cita" :href="f.url" target="_blank" rel="noopener">{{ f.cita }}</a>
        </div>
      </article>
    </main>

    <form v-if="modo === 'bff' || modo === 'directo'" class="entrada" @submit.prevent="enviar()">
      <textarea
        v-model="consulta"
        rows="2"
        maxlength="4000"
        placeholder="Escribí tu consulta jurídica…"
        aria-label="Consulta"
        @keydown.enter.exact.prevent="enviar()"
      />
      <button type="submit" :disabled="ocupado || consulta.trim().length < 3">Consultar</button>
    </form>
    <p class="aviso">Orientación general. No reemplaza el criterio de un abogado.</p>
  </div>
</template>

<style>
:root {
  --tinta: #1f2328;
  --suave: #59636e;
  --borde: #d0d7de;
  --fondo: #f6f8fa;
  --acento: #1f5f8b;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: var(--tinta);
}
body { margin: 0; background: #fff; }
.pagina { max-width: 860px; margin: 0 auto; height: 100vh; display: flex; flex-direction: column; padding: 0 16px; box-sizing: border-box; }
header { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; padding: 20px 0 12px; border-bottom: 1px solid var(--borde); flex-wrap: wrap; }
h1 { margin: 0; font-size: 22px; }
.sub { margin: 4px 0 0; color: var(--suave); font-size: 13px; }
.controles { display: flex; gap: 8px; align-items: flex-end; }
label { font-size: 12px; color: var(--suave); display: flex; flex-direction: column; gap: 4px; }
input, textarea { font: inherit; border: 1px solid var(--borde); border-radius: 8px; padding: 8px 10px; }
button { font: inherit; border: 0; border-radius: 8px; padding: 9px 16px; background: var(--acento); color: #fff; cursor: pointer; }
button:disabled { opacity: 0.5; cursor: default; }
button.secundario { background: var(--fondo); color: var(--tinta); border: 1px solid var(--borde); }
main { flex: 1; overflow-y: auto; padding: 16px 0; }
.vacio p { color: var(--suave); }
.ejemplos { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
.ejemplo { background: var(--fondo); color: var(--tinta); border: 1px solid var(--borde); text-align: left; }
.turno { margin-bottom: 24px; }
.pregunta { font-weight: 600; margin: 0 0 8px; }
.etapas { list-style: none; display: flex; gap: 6px; padding: 0; margin: 0 0 8px; flex-wrap: wrap; }
.etapas li { font-size: 12px; padding: 2px 10px; border-radius: 999px; background: var(--fondo); border: 1px solid var(--borde); color: var(--suave); }
.etapas li.activa { border-color: var(--acento); color: var(--acento); font-weight: 600; }
.respuesta { background: var(--fondo); border-radius: 8px; padding: 12px 14px; }
.texto { white-space: pre-wrap; margin: 0; line-height: 1.5; }
.espera { color: var(--suave); margin: 0; }
.error { color: #b42318; margin: 8px 0 0; }
.borrador { margin-top: 8px; border: 1px solid var(--borde); border-radius: 8px; padding: 8px 12px; }
.borrador pre { white-space: pre-wrap; font-family: inherit; margin: 8px 0 0; }
.fuentes { margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap; font-size: 13px; color: var(--suave); }
.fuentes a { color: var(--acento); }
.entrada { display: flex; gap: 8px; padding-top: 12px; border-top: 1px solid var(--borde); }
.entrada textarea { flex: 1; resize: none; }
.usuario { display: flex; flex-direction: column; font-size: 13px; text-align: right; }
.usuario span { color: var(--suave); font-size: 12px; }
.login { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; color: var(--suave); }
a.boton { background: var(--acento); color: #fff; padding: 10px 20px; border-radius: 8px; text-decoration: none; }
.aviso { font-size: 12px; color: var(--suave); margin: 6px 0 14px; }
</style>
