"""Копия приложения. Не хранит состояние: платежи - в ledger, измерения - у датчиков."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from httpkit import SERVICE, App, Response, call, log, reply
from params import HIGH, LOW, TOLERANCE

sys.path.insert(0, "/srv/work_app")
import voting  # noqa: E402

LEDGER = "http://ledger:8000"
app = App()
app.quiet = {"/health", "/api/whoami", "/api/temperature", "/api/report"}


def served(value, status=200):
    return reply(value, status, {"X-Served-By": SERVICE})


@app.route("GET", "/api/health")
def health(request):
    status = call("GET", LEDGER + "/health", timeout=2)[0]
    return served({"app": SERVICE, "ledger": "ok" if status == 200 else "fail"}, 200 if status == 200 else 503)


@app.route("GET", "/api/whoami")
def whoami(request):
    return served({"instance": SERVICE})


def to_ledger(request):
    headers = {"X-Request-Id": request.id}
    if request.headers.get("Idempotency-Key"):
        headers["Idempotency-Key"] = request.headers["Idempotency-Key"]
    path = request.raw_path[len("/api"):].replace("/admin", "")
    status, body, _ = call(request.method, LEDGER + path, request.body, headers, timeout=1.5)
    if status == 0:
        log("ERROR", "ledger_unavailable", id=request.id)
        return served({"error": "учётный сервис недоступен"}, 503)
    return Response(body, status, headers={"X-Served-By": SERVICE})


app.route("POST", "/api/pay")(to_ledger)
app.route("GET", "/api/report")(to_ledger)
app.route("POST", "/api/admin/reset")(to_ledger)


def read_sensor(number):
    status, body, _ = call("GET", "http://sensor%d:8000/read" % number, timeout=1)
    if status != 200:
        return None
    return json.loads(body)["value"]


@app.route("GET", "/api/temperature")
def temperature(request):
    with ThreadPoolExecutor(3) as pool:
        readings = list(pool.map(read_sensor, [1, 2, 3]))
    value, state = voting.aggregate(readings, LOW, HIGH, TOLERANCE)
    return served({"readings": readings, "value": value, "state": state, "instance": SERVICE})


if __name__ == "__main__":
    app.run()
