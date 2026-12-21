"""Prompts versionados por entorno (prompts/<entorno>/prompts.yaml).

DEV prueba cambios, PRE los valida con el golden set y PRO solo recibe versiones aprobadas.
La versión viaja en cada respuesta y en cada traza, para saber qué prompt produjo qué.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

CARPETA = Path(__file__).resolve().parent.parent / "prompts"
OBLIGATORIOS = ("supervisor", "investigador", "redactor", "respuesta", "revisor")


@dataclass(frozen=True)
class Prompts:
    version: str
    supervisor: str
    investigador: str
    redactor: str
    respuesta: str
    revisor: str


def cargar_prompts(entorno: str, carpeta: Path = CARPETA) -> Prompts:
    datos = yaml.safe_load((carpeta / entorno / "prompts.yaml").read_text(encoding="utf-8"))
    faltan = [k for k in ("version", *OBLIGATORIOS) if not datos.get(k)]
    if faltan:
        raise ValueError(f"prompts/{entorno}: faltan {faltan}")
    investigador = datos["investigador"]
    if datos.get("investigador_extra"):
        investigador = investigador.rstrip() + "\n" + datos["investigador_extra"]
    return Prompts(
        version=datos["version"],
        supervisor=datos["supervisor"],
        investigador=investigador,
        redactor=datos["redactor"],
        respuesta=datos["respuesta"],
        revisor=datos["revisor"],
    )
