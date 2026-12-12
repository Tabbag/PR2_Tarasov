import csv
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:18007")
HERE = Path(__file__).resolve().parent
MAX_ATTEMPTS = 6


def post(path, body, headers=None):
    request = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        method="POST",
        headers=headers or {}
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except Exception:
        return 0


def main():
    post("/api/admin/reset", {})
    with (HERE / "orders.csv").open(encoding="utf-8") as handle:
        orders = list(csv.DictReader(handle))

    log_path = HERE.parent / "data" / "pay_log.csv"

    with log_path.open("w", encoding="utf-8", newline="") as log_file:
        log = csv.writer(log_file, lineterminator="\n")
        log.writerow(["time", "order_no", "attempt", "status"])
        failed = 0

        for order in orders:
            order["amount"] = int(order["amount"])
            key = order["order_no"]

            for attempt in range(1, MAX_ATTEMPTS + 1):
                status = post(
                    "/api/pay",
                    order,
                    {"Idempotency-Key": key}
                )

                log.writerow([
                    "%.3f" % time.time(),
                    order["order_no"],
                    attempt,
                    status
                ])

                print(order["order_no"], "попытка",
                      attempt, "->", status or "нет ответа")

                if status in (200, 201):
                    break

                if attempt < MAX_ATTEMPTS:
                    time.sleep(min(0.2 * 2 ** (attempt - 1), 1.6))
            else:
                failed += 1

    print("заказов: %d, не оплачено: %d" % (len(orders), failed))


if __name__ == "__main__":
    main()