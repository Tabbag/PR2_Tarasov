"""Параметры варианта, общие для стенда и lab.py."""
LOW, HIGH, TOLERANCE = 0.0, 60.0, 3.0
FAULTS = ["out_of_range", "offset", "silent"]


def stand_params(v):
    return {
        "drop": v.num("drop", 25, 40),
        "orders": v.num("orders", 30, 45),
        "base_temp": v.num("base_temp", 18, 27),
        "faulty": v.num("faulty", 1, 3),
        "fault": v.choice("fault", FAULTS),
    }


def drops(v, number):
    """Потеряется ли ответ на платёж с порядковым номером number (после сброса счётчика)."""
    return v.raw("drop-%d" % number) % 100 < stand_params(v)["drop"]
