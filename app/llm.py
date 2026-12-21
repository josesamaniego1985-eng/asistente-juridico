"""Acceso a modelos a través del gateway LiteLLM.

La app nunca llama directo a OpenAI, Anthropic o Vertex: pide un alias ("juridico-principal",
"juridico-rapido") y el proxy LiteLLM decide el proveedor, aplica cuotas y hace fallback
(ver litellm/config.yaml). Así se cambia de modelo sin tocar código.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from typing import Protocol

Mensajes = list[dict[str, str]]


class Gateway(Protocol):
    async def completar(self, mensajes: Mensajes, modelo: str) -> str: ...

    def transmitir(self, mensajes: Mensajes, modelo: str) -> AsyncIterator[str]: ...

    async def embeber(self, texto: str, modelo: str) -> list[float] | None: ...


class LiteLLMGateway:
    def __init__(self, url: str, api_key: str):
        self.url = url
        self.api_key = api_key

    def _args(self, modelo: str) -> dict:
        return {"model": f"litellm_proxy/{modelo}", "api_base": self.url, "api_key": self.api_key}

    async def completar(self, mensajes: Mensajes, modelo: str) -> str:
        import litellm

        resp = await litellm.acompletion(messages=mensajes, temperature=0, **self._args(modelo))
        return resp.choices[0].message.content or ""

    async def transmitir(self, mensajes: Mensajes, modelo: str) -> AsyncIterator[str]:
        import litellm

        resp = await litellm.acompletion(messages=mensajes, temperature=0, stream=True, **self._args(modelo))
        async for trozo in resp:
            texto = trozo.choices[0].delta.content
            if texto:
                yield texto

    async def embeber(self, texto: str, modelo: str) -> list[float] | None:
        import litellm

        resp = await litellm.aembedding(input=[texto], **self._args(modelo))
        return list(resp.data[0]["embedding"])


class GatewaySimulado:
    """LLM determinista para pruebas y para la demo sin claves.

    Imita el contrato de cada rol: el supervisor devuelve JSON y los demás citan las fichas recibidas.
    """

    PIDE_BORRADOR = re.compile(r"\b(redact|borrador|escrito|nota|correo|carta|modelo de)", re.I)
    CITA = re.compile(r"\[([^\]]+, art\. [0-9]+)\]")

    def __init__(self) -> None:
        self.llamadas: list[tuple[str, Mensajes]] = []

    # Frases de estilo burocrático que el revisor simulado sabe simplificar.
    BUROCRATICAS = {
        "por medio del presente": ("por este escrito", "Fórmula de relleno: se puede decir más simple."),
        "en el día de la fecha": ("hoy", "Redundante."),
        "a los efectos de": ("para", "Locución larga para una preposición simple."),
        "en virtud de lo expuesto": ("por eso", "Conector extenso."),
    }

    def _responder(self, mensajes: Mensajes, modelo: str) -> str:
        self.llamadas.append((modelo, mensajes))
        sistema, usuario = mensajes[0]["content"], mensajes[-1]["content"]
        if sistema.startswith("Sos un revisor editorial"):
            import json

            sugerencias = []
            for frase, (cambio, motivo) in self.BUROCRATICAS.items():
                m = re.search(re.escape(frase), usuario, re.I)
                if m:
                    sugerencias.append({"fragmento": m.group(0), "sugerencia": cambio, "motivo": motivo})
            return json.dumps(sugerencias, ensure_ascii=False)
        if sistema.startswith("Sos el supervisor"):
            if "Fichas recuperadas: 0" in usuario and "Investigación hecha: no" in usuario:
                return '{"siguiente": "investigar"}'
            if self.PIDE_BORRADOR.search(usuario.split("\n")[0]) and "Borrador listo: no" in usuario:
                return '{"siguiente": "redactar"}'
            return '{"siguiente": "responder"}'
        citas = list(dict.fromkeys(self.CITA.findall(usuario)))
        if sistema.startswith("Sos un investigador"):
            if not citas:
                return "Las fichas disponibles no alcanzan para responder; no corresponde inventar normas."
            return "Normas aplicables: " + "; ".join(citas) + "."
        if sistema.startswith("Sos un redactor"):
            return "Señor Juez: [COMPLETAR], por derecho propio, se presenta y dice... Fundamento: " + "; ".join(citas) + "."
        base = "Según el análisis: " + ("; ".join(citas) if citas else "no hay normativa suficiente en la base")
        return base + ". Orientación general; no reemplaza el criterio de un abogado matriculado."

    async def completar(self, mensajes: Mensajes, modelo: str) -> str:
        return self._responder(mensajes, modelo)

    async def transmitir(self, mensajes: Mensajes, modelo: str) -> AsyncIterator[str]:
        for palabra in self._responder(mensajes, modelo).split(" "):
            yield palabra + " "

    async def embeber(self, texto: str, modelo: str) -> list[float] | None:
        return None
