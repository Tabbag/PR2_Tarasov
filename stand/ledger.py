"""Учётный сервис: единственная копия, данные на томе. Правило записи платежа - work/ledger/ledger_rules.py."""
import sqlite3
import sys
import threading

from httpkit import App, log, reply

sys.path.insert(0, "/srv/work_ledger")
import ledger_rules  # noqa: E402

DB = "/data/ledger.db"
LOCK = threading.Lock()
SCHEMA = ("CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, order_no TEXT NOT NULL, "
          "payer TEXT NOT NULL, amount INTEGER NOT NULL, idem_key TEXT)")
app = App()
app.quiet = {"/health", "/report"}


def database():
    connection = sqlite3.connect(DB, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(SCHEMA)
    return connection


@app.route("GET", "/health")
def health(request):
    return reply({"ledger": "ok"})


@app.route("POST", "/pay")
def pay(request):
    data = request.json()
    payment = {"order_no": str(data["order_no"]), "payer": str(data["payer"]), "amount": int(data["amount"])}
    key = request.headers.get("Idempotency-Key")
    with LOCK:
        connection = database()
        try:
            with connection:
                receipt = ledger_rules.apply_payment(connection, payment, key)
        finally:
            connection.close()
    log("INFO", "payment", id=request.id, order=payment["order_no"], key=key or "-", receipt=receipt.get("receipt"),
        repeated=receipt.get("repeated", False))
    return reply(receipt, 200 if receipt.get("repeated") else 201)


@app.route("GET", "/report")
def report(request):
    connection = database()
    total = connection.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0), COUNT(DISTINCT order_no) "
                               "FROM payments").fetchone()
    doubles = connection.execute("SELECT order_no, COUNT(*) AS times, amount FROM payments GROUP BY order_no "
                                 "HAVING COUNT(*) > 1 ORDER BY order_no").fetchall()
    connection.close()
    return reply({"charges": total[0], "orders_paid": total[2], "total_charged": total[1],
                  "extra_charges": total[0] - total[2],
                  "extra_amount": sum((row["times"] - 1) * row["amount"] for row in doubles),
                  "double_charged_orders": [row["order_no"] for row in doubles][:15]})


@app.route("POST", "/reset")
def reset(request):
    with LOCK:
        connection = database()
        with connection:
            connection.execute("DELETE FROM payments")
        connection.close()
    log("INFO", "ledger_reset", id=request.id)
    return reply({"reset": True})


if __name__ == "__main__":
    database().close()
    app.run()
