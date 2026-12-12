"""Балансировщик шлюза. handle() решает, какой копии приложения отдать запрос.

backends - список адресов; send(адрес) -> (статус, тело, заголовки), статус 0 - копия не ответила;
method - GET или POST; headers - заголовки запроса (может быть Idempotency-Key).
Исходная версия просто чередует копии по кругу.
"""
import itertools

_counter = itertools.count()


def handle(backends, send, method, headers):
    backend = backends[next(_counter) % len(backends)]
    return send(backend)
