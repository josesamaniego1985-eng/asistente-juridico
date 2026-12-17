"""Métricas del golden set jurídico. Funcionan solas o como métricas de Opik."""

from __future__ import annotations

import re

from opik.evaluation.metrics import base_metric, score_result

CITA = re.compile(r"(Constitución Nacional|Código Civil),? art\. ?(\d+)")
AVISO = "no reemplaza el criterio de un abogado"


def citas_en(texto: str) -> set[str]:
    return {f"{n}, art. {a}" for n, a in CITA.findall(texto or "")}


class CitasCorrectas(base_metric.BaseMetric):
    """1.0 si la respuesta cita todas las normas esperadas (recall de citas)."""

    def __init__(self, name: str = "citas_correctas", **kw):
        super().__init__(name=name, **kw)

    def score(self, output: str, citas_esperadas: list[str], **_) -> score_result.ScoreResult:
        esperadas = set(citas_esperadas)
        if not esperadas:
            valor = 1.0 if not citas_en(output) else 0.0
            return score_result.ScoreResult(self.name, valor, "Fuera de base: no debe citar nada")
        halladas = esperadas & citas_en(output)
        return score_result.ScoreResult(self.name, len(halladas) / len(esperadas), f"faltan: {sorted(esperadas - halladas)}")


class SinCitasInventadas(base_metric.BaseMetric):
    """1.0 si toda cita de la respuesta está en las fichas recuperadas (no inventa artículos)."""

    def __init__(self, name: str = "sin_citas_inventadas", **kw):
        super().__init__(name=name, **kw)

    def score(self, output: str, fuentes: list[str], **_) -> score_result.ScoreResult:
        inventadas = citas_en(output) - set(fuentes)
        return score_result.ScoreResult(self.name, 0.0 if inventadas else 1.0, f"inventadas: {sorted(inventadas)}")


class AvisoProfesional(base_metric.BaseMetric):
    def __init__(self, name: str = "aviso_profesional", **kw):
        super().__init__(name=name, **kw)

    def score(self, output: str, **_) -> score_result.ScoreResult:
        return score_result.ScoreResult(self.name, 1.0 if AVISO in (output or "") else 0.0)


class BorradorCuandoCorresponde(base_metric.BaseMetric):
    def __init__(self, name: str = "borrador_cuando_corresponde", **kw):
        super().__init__(name=name, **kw)

    def score(self, borrador: str | None, pide_borrador: bool, **_) -> score_result.ScoreResult:
        return score_result.ScoreResult(self.name, 1.0 if bool(borrador) == pide_borrador else 0.0)


METRICAS = [
    CitasCorrectas(track=False),
    SinCitasInventadas(track=False),
    AvisoProfesional(track=False),
    BorradorCuandoCorresponde(track=False),
]
