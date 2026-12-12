import itertools

_counter = itertools.count()


def handle(backends, send, method, headers):
    start = next(_counter) % len(backends)

    can_retry = (
        method.upper() == "GET"
        or bool(headers.get("Idempotency-Key"))
    )

    attempts = len(backends) if can_retry else 1

    for i in range(attempts):
        backend = backends[(start + i) % len(backends)]
        result = send(backend)

        if result[0] != 0:
            return result

    return result