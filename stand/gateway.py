"""Шлюз: балансировка между тремя копиями приложения и имитация потери ответов в сети."""
import os
import sys
import threading

from httpkit import App, Response, call, log, page, reply
from params import drops, stand_params
from variant import Variant

sys.path.insert(0, "/srv/work_gateway")
import balancer  # noqa: E402

V = Variant(os.environ["SEED"])
BACKENDS = ["http://app1:8000", "http://app2:8000", "http://app3:8000"]
counter_lock = threading.Lock()
payments = 0
app = App()
app.quiet = {"/health"}

HOME = """
<p>Три одинаковые копии приложения за балансировщиком. Платежи записывает сервис <code>ledger</code>,
температуру измеряют три датчика.</p>
<h3>Температура в серверной</h3><pre id="temp">...</pre>
<h3>Ведомость платежей</h3><pre id="report">...</pre>
<h3>Кто отвечает</h3><pre id="who">...</pre>
<script>
async function show(id, url) {
  try { const r = await fetch(url); document.getElementById(id).textContent = 'HTTP ' + r.status + '\\n'
        + JSON.stringify(await r.json(), null, 2); }
  catch (e) { document.getElementById(id).textContent = 'нет ответа'; }
}
function tick() { show('temp', '/api/temperature'); show('report', '/api/report'); show('who', '/api/whoami'); }
tick(); setInterval(tick, 3000);
</script>
"""


@app.route("GET", "/")
def index(request):
    return page("Отказоустойчивая система", HOME)


@app.route("GET", "/health")
def health(request):
    return reply({"gateway": "ok"})


def forward(request):
    global payments
    if not request.path.startswith("/api/"):
        return reply({"error": "не найдено"}, 404)
    headers = {"X-Request-Id": request.id}
    for name in ("Content-Type", "Idempotency-Key"):
        if request.headers.get(name):
            headers[name] = request.headers[name]

    def send(backend):
        status, body, got = call(request.method, backend + request.raw_path, request.body, headers, timeout=2.5)
        if status == 0:
            log("WARN", "backend_failed", id=request.id, backend=backend.split("//")[1].split(":")[0])
        return status, body, got

    status, body, got = balancer.handle(BACKENDS, send, request.method, dict(headers))
    if request.path == "/api/admin/reset":
        with counter_lock:
            payments = 0
    if request.path == "/api/pay":
        with counter_lock:
            payments += 1
            number = payments
        if drops(V, number):
            log("WARN", "response_lost", id=request.id, payment_request=number,
                key=request.headers.get("Idempotency-Key", "-"))
            return None
    if status == 0:
        log("ERROR", "no_backend", id=request.id, path=request.path)
        return reply({"error": "нет доступных копий приложения"}, 502)
    extra = {"X-Served-By": got["X-Served-By"]} if "X-Served-By" in got else {}
    return Response(body, status, got.get("Content-Type", "application/json"), extra)


app.fallback = forward

if __name__ == "__main__":
    log("INFO", "network_model", lost_responses_percent=stand_params(V)["drop"])
    app.run()
