"""Prueba de carga del endpoint con streaming.

  locust -f evaluacion/carga/locustfile.py --host https://api-pre.ejemplo.com \
         --users 30 --spawn-rate 5 --run-time 5m --headless --csv resultados
Mide tiempo hasta el primer token (lo que siente el abogado) y tiempo total.
"""

import random
import time

from locust import HttpUser, between, task

CONSULTAS = [
    "¿Qué garantía uso si un registro tiene mis datos erróneos?",
    "¿La ignorancia de la ley exime de cumplirla?",
    "Redactá un escrito de amparo",
    "¿Puede el juez dejar de juzgar por silencio de la ley?",
]


class Abogado(HttpUser):
    wait_time = between(2, 6)

    @task
    def consulta_stream(self):
        inicio = time.perf_counter()
        primer_token = None
        with self.client.post(
            "/v1/consultas/stream",
            json={"consulta": random.choice(CONSULTAS)},
            headers={"X-Tenant-Id": "despacho-demo", "Authorization": "Bearer TOKEN_DE_PRUEBA"},
            stream=True,
            catch_response=True,
            name="consulta_stream",
        ) as r:
            for linea in r.iter_lines():
                if primer_token is None and linea.startswith(b"event: token"):
                    primer_token = time.perf_counter() - inicio
                    self.environment.events.request.fire(
                        request_type="SSE",
                        name="primer_token",
                        response_time=primer_token * 1000,
                        response_length=0,
                        exception=None,
                        context={},
                    )
            if primer_token is None:
                r.failure("No llegó ningún token")
