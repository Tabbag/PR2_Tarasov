def apply_payment(db, payment, key):
    if key:
        existing = db.execute(
            "SELECT id FROM payments WHERE idem_key = ?",
            (key,)
        ).fetchone()

        if existing is not None:
            return {
                "receipt": existing[0],
                "repeated": True
            }

    cursor = db.execute(
        "INSERT INTO payments(order_no, payer, amount, idem_key) "
        "VALUES(?, ?, ?, ?)",
        (
            payment["order_no"],
            payment["payer"],
            payment["amount"],
            key
        )
    )

    return {
        "receipt": cursor.lastrowid,
        "repeated": False
    }