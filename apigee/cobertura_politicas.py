"""Cobertura estática de políticas de Apigee: qué políticas usa cada flujo y cuáles sobran.

  python apigee/cobertura_politicas.py apigee/proxies/asistente-juridico/apiproxy --minimo 100

Falla (código 1) si hay políticas definidas que ningún flujo ejecuta, o pasos que nombran
políticas inexistentes. Complementa a apigeelint, que revisa cada política por separado.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def analizar(bundle: Path) -> dict:
    definidas = {ET.parse(p).getroot().get("name") for p in (bundle / "policies").glob("*.xml")}
    usos: dict[str, list[str]] = {}
    for carpeta in ("proxies", "targets", "sharedflows"):
        for archivo in (bundle / carpeta).glob("*.xml") if (bundle / carpeta).exists() else []:
            for paso in ET.parse(archivo).getroot().iter("Step"):
                nombre = paso.findtext("Name")
                usos.setdefault(nombre, []).append(f"{carpeta}/{archivo.name}")
    usadas = definidas & usos.keys()
    return {
        "definidas": sorted(definidas),
        "sin_uso": sorted(definidas - usos.keys()),
        "inexistentes": sorted(usos.keys() - definidas),
        "cobertura": 100.0 * len(usadas) / len(definidas) if definidas else 100.0,
        "usos": {k: v for k, v in sorted(usos.items())},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle", type=Path)
    ap.add_argument("--minimo", type=float, default=100.0)
    a = ap.parse_args()
    r = analizar(a.bundle)
    print(f"Políticas: {len(r['definidas'])}  cobertura: {r['cobertura']:.0f} %")
    for nombre, donde in r["usos"].items():
        print(f"  {nombre}: {', '.join(donde)}")
    if r["sin_uso"] or r["inexistentes"] or r["cobertura"] < a.minimo:
        print(f"Sin uso: {r['sin_uso']}  Inexistentes: {r['inexistentes']}", file=sys.stderr)
        sys.exit(1)
