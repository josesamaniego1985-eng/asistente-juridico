"""Asistente de revisión editorial: revisa un escrito antes de que lo firme el abogado.

Tres controles, de más a menos objetivo:
1. Citas normativas: cada "art. N" de una norma conocida se busca en la base normativa cargada.
   Si no está, se marca para verificar a mano (la base es parcial: no se afirma que no exista).
2. Reglas editoriales deterministas: datos pendientes, oraciones demasiado largas, mayúsculas sostenidas, palabras repetidas.
3. Sugerencias de estilo del LLM (modelo rápido vía LiteLLM), validadas: solo se aceptan si el fragmento existe en el texto.
"""

from __future__ import annotations

import json
import re
import unicodedata

from app.llm import Gateway
from app.prompts import Prompts
from app.retriever import Ficha

# Nombre de la norma como suele escribirse -> nombre corto de las fichas.
NORMAS = {
    "constitucion nacional": "Constitución Nacional",
    "constitucion": "Constitución Nacional",
    "cn": "Constitución Nacional",
    "codigo civil": "Código Civil",
    "cc": "Código Civil",
}
_NORMA = r"(Constituci[oó]n(?:\s+Nacional)?|C\.?\s?N\.?|C[oó]digo\s+Civil|C\.?\s?C\.?)"
_ART = r"(?:art[ií]culos?|arts?\.)\s*(\d+)"
CITA_NORMA_ART = re.compile(_NORMA + r"\s*,?\s*" + _ART, re.I)
CITA_ART_NORMA = re.compile(_ART + r"\s*,?\s*(?:de\s+la|del|de)\s+" + _NORMA, re.I)
MAX_PALABRAS_ORACION = 60


def _clave(norma: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", norma).encode("ascii", "ignore").decode()
    return re.sub(r"[\s.]+", " ", sin_tildes.lower()).strip().replace("c n", "cn").replace("c c", "cc")


def extraer_citas(texto: str) -> list[str]:
    """Citas normalizadas ("Constitución Nacional, art. 33"), sin repetir y en el orden del escrito."""
    encontradas: list[tuple[int, str]] = []
    for m in CITA_NORMA_ART.finditer(texto):
        encontradas.append((m.start(), f"{NORMAS.get(_clave(m.group(1)), m.group(1))}, art. {int(m.group(2))}"))
    for m in CITA_ART_NORMA.finditer(texto):
        encontradas.append((m.start(), f"{NORMAS.get(_clave(m.group(2)), m.group(2))}, art. {int(m.group(1))}"))
    return list(dict.fromkeys(c for _, c in sorted(encontradas)))


def verificar_citas(citas: list[str], fichas: list[Ficha]) -> list[dict]:
    indice = {f.cita: f for f in fichas}
    resultado = []
    for cita in citas:
        ficha = indice.get(cita)
        if ficha:
            resultado.append({"cita": cita, "estado": "verificada", "titulo": ficha.titulo, "url": ficha.fuente_url})
        else:
            resultado.append({"cita": cita, "estado": "verificar a mano", "titulo": None, "url": None})
    return resultado


def observaciones_editoriales(texto: str) -> list[dict]:
    obs = []
    pendientes = texto.count("[COMPLETAR]")
    if pendientes:
        marcas = "Queda 1 marca" if pendientes == 1 else f"Quedan {pendientes} marcas"
        obs.append({"tipo": "datos pendientes", "detalle": f"{marcas} [COMPLETAR] sin reemplazar."})
    for oracion in re.split(r"(?<=[.;:])\s+", texto):
        palabras = oracion.split()
        if len(palabras) > MAX_PALABRAS_ORACION:
            inicio = " ".join(palabras[:8])
            obs.append({"tipo": "oración larga", "detalle": f'"{inicio}…" tiene {len(palabras)} palabras; conviene dividirla.'})
    if re.search(r"\b(?:[A-ZÁÉÍÓÚÑ]{2,}\s+){3,}[A-ZÁÉÍÓÚÑ]{2,}\b", texto):
        obs.append({"tipo": "mayúsculas", "detalle": "Hay frases enteras en mayúsculas; se leen como gritos y cuestan más."})
    for m in re.finditer(r"\b(\w{2,})\s+\1\b", texto, re.I):
        obs.append({"tipo": "palabra repetida", "detalle": f'"{m.group(0)}"'})
    return obs


def _parsear_sugerencias(salida: str, texto: str) -> list[dict]:
    try:
        datos = json.loads(salida[salida.find("[") : salida.rfind("]") + 1])
    except ValueError:
        return []
    validas = []
    for s in datos if isinstance(datos, list) else []:
        if not isinstance(s, dict) or not all(isinstance(s.get(k), str) for k in ("fragmento", "sugerencia", "motivo")):
            continue
        # Solo se muestran sugerencias sobre texto que realmente está en el escrito.
        if s["fragmento"] and s["fragmento"] in texto:
            validas.append({k: s[k] for k in ("fragmento", "sugerencia", "motivo")})
    return validas[:8]


async def revisar(texto: str, gateway: Gateway, prompts: Prompts, fichas: list[Ficha], modelo: str) -> dict:
    salida = await gateway.completar([{"role": "system", "content": prompts.revisor}, {"role": "user", "content": texto}], modelo)
    return {
        "citas": verificar_citas(extraer_citas(texto), fichas),
        "observaciones": observaciones_editoriales(texto),
        "sugerencias": _parsear_sugerencias(salida, texto),
        "version_prompts": prompts.version,
    }
