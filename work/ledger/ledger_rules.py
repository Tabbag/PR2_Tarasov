"""Правило записи платежа.

db - соединение sqlite3, таблица payments(id, order_no, payer, amount, idem_key); транзакцию открывает вызывающий.
payment - {"order_no", "payer", "amount"}; key - значение заголовка Idempotency-Key или None.
Верните словарь {"receipt": номер записи, "repeated": True/False}.
"""


def apply_payment(db, payment, key):
    cursor = db.execute("INSERT INTO payments(order_no, payer, amount, idem_key) VALUES(?, ?, ?, ?)",
                        (payment["order_no"], payment["payer"], payment["amount"], key))
    return {"receipt": cursor.lastrowid, "repeated": False}
