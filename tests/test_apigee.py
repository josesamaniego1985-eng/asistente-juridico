from pathlib import Path

from apigee.cobertura_politicas import analizar

RAIZ = Path(__file__).resolve().parent.parent / "apigee"


def test_proxy_sin_politicas_huerfanas():
    r = analizar(RAIZ / "proxies/asistente-juridico/apiproxy")
    assert r["cobertura"] == 100.0 and not r["sin_uso"] and not r["inexistentes"]


def test_shared_flow_sin_politicas_huerfanas():
    r = analizar(RAIZ / "sharedflows/seguridad-comun/sharedflowbundle")
    assert r["cobertura"] == 100.0 and "JWT-ValidarToken" in r["definidas"]


def test_detecta_politica_sin_uso(tmp_path):
    (tmp_path / "policies").mkdir()
    (tmp_path / "proxies").mkdir()
    (tmp_path / "policies/a.xml").write_text('<AssignMessage name="AM-Huerfana"/>')
    (tmp_path / "proxies/default.xml").write_text("<ProxyEndpoint><Step><Name>AM-Otra</Name></Step></ProxyEndpoint>")
    r = analizar(tmp_path)
    assert r["sin_uso"] == ["AM-Huerfana"] and r["inexistentes"] == ["AM-Otra"] and r["cobertura"] == 0.0
