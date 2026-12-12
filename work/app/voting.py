from statistics import median


def aggregate(readings, low, high, tolerance):
    valid = [
        x for x in readings
        if x is not None and low <= x <= high
    ]

    if len(valid) < 2:
        return None, "safe"

    value = median(valid)

    if len(valid) == 3 and max(valid) - min(valid) <= tolerance:
        return value, "ok"

    return value, "degraded"