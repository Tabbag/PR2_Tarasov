"""Поведенческие проверки вашего кода: python -c "import lab_checks, sys; sys.exit(lab_checks.main('voting'))"."""
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def load(folder, module):
    sys.path.insert(0, str(ROOT / "work" / folder))
    return __import__(module)


def check_balancer():
    balancer = load("gateway", "balancer")
    backends = ["a", "b", "c"]

    def network(dead):
        calls = []

        def send(backend):
            calls.append(backend)
            return (0, b"", {}) if backend in dead else (200, b"ok", {})
        return send, calls

    for _ in range(6):
        send, _calls = network({"b"})
        expect(balancer.handle(backends, send, "GET", {})[0] == 200, "GET не переключается на живую копию")
    seen = set()
    for _ in range(9):
        send, calls = network(set())
        balancer.handle(backends, send, "GET", {})
        seen.update(calls)
    expect(seen == set(backends), "нагрузка должна распределяться по всем трём копиям")
    send, calls = network({"a", "b", "c"})
    expect(balancer.handle(backends, send, "GET", {})[0] == 0, "если все копии мертвы, нужно вернуть статус 0")
    expect(len(calls) <= 3, "каждую копию достаточно опросить один раз")
    send, calls = network({"a", "b", "c"})
    balancer.handle(backends, send, "POST", {})
    expect(len(calls) == 1, "POST без Idempotency-Key повторять нельзя: возможно двойное выполнение")
    for _ in range(6):
        send, _calls = network({"a", "c"})
        expect(balancer.handle(backends, send, "POST", {"Idempotency-Key": "k"})[0] == 200,
               "POST с Idempotency-Key можно переключать на другую копию")


def check_ledger():
    rules = load("ledger", "ledger_rules")
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE payments(id INTEGER PRIMARY KEY AUTOINCREMENT, order_no TEXT NOT NULL, "
               "payer TEXT NOT NULL, amount INTEGER NOT NULL, idem_key TEXT)")
    payment = {"order_no": "N1", "payer": "p", "amount": 100}
    first = rules.apply_payment(db, payment, "key-1")
    second = rules.apply_payment(db, payment, "key-1")
    count = lambda: db.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
    expect(count() == 1, "повтор с тем же ключом не должен создавать второе списание")
    expect(first["receipt"] == second["receipt"], "на повтор нужно вернуть прежнюю квитанцию")
    expect(second.get("repeated") is True and not first.get("repeated"), "повтор помечается repeated=True")
    rules.apply_payment(db, dict(payment, order_no="N2"), "key-2")
    expect(count() == 2, "другой ключ - новая операция")
    rules.apply_payment(db, dict(payment, order_no="N3"), None)
    rules.apply_payment(db, dict(payment, order_no="N4"), None)
    expect(count() == 4, "платежи без ключа не должны склеиваться друг с другом")


def check_voting():
    voting = load("app", "voting")
    run = lambda readings: voting.aggregate(readings, 0.0, 60.0, 3.0)
    expect(run([20.0, 21.0, 20.5]) == (20.5, "ok"), "три согласованных значения: медиана и ok")
    expect(run([21.0, 20.0, 45.0]) == (21.0, "degraded"), "сильное расхождение: медиана и degraded")
    value, state = run([-999.0, 22.0, 23.0])
    expect(state == "degraded" and 22.0 <= value <= 23.0, "значение вне диапазона отбрасывается")
    value, state = run([None, 22.0, 23.0])
    expect(state == "degraded" and 22.0 <= value <= 23.0, "молчащий датчик отбрасывается")
    expect(run([None, -999.0, 23.0]) == (None, "safe"), "меньше двух годных значений - safe без значения")
    expect(run([None, None, None]) == (None, "safe"), "все датчики молчат - safe")
    expect(run([60.0, 60.0, 59.0])[1] == "ok", "границы диапазона допустимы")


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def check_backup():
    script = ROOT / "work" / "backup" / "backup.py"
    base = Path(tempfile.mkdtemp(prefix="pr2check-"))
    try:
        store, backups = base / "store", base / "backups"
        (store / "sub").mkdir(parents=True)
        for number in range(20):
            (store / ("f%02d.txt" % number)).write_text("файл %d\n" % number * 200, encoding="utf-8")
        (store / "sub" / "a.bin").write_bytes(bytes(range(256)) * 50)
        env = dict(os.environ, STORE_DIR=str(store), BACKUP_DIR=str(backups), PYTHONDONTWRITEBYTECODE="1")

        def command(*args):
            proc = subprocess.run([sys.executable, str(script), *args], env=env, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=60)
            expect(proc.returncode == 0, "backup.py %s завершился ошибкой: %s" % (args[0], proc.stderr[-400:]))

        size = lambda: sum(p.stat().st_size for p in backups.rglob("*") if p.is_file())
        command("full")
        full_size = size()
        (store / "f01.txt").write_text("изменён\n", encoding="utf-8")
        (store / "new.txt").write_text("новый\n", encoding="utf-8")
        command("incr")
        expect(size() - full_size < full_size / 3, "инкрементная копия должна содержать только изменения")
        (store / "f02.txt").unlink()
        (store / "sub" / "a.bin").write_bytes(b"v2")
        command("incr")
        good = snapshot(store)
        (store / "f03.txt").write_bytes(b"\0\0\0")
        (store / "f04.txt").unlink()
        (store / "junk.locked").write_bytes(b"x")
        command("restore")
        got = snapshot(store)
        expect(got == good, "после restore хранилище не совпадает с последней копией: %s"
               % ", ".join(sorted(k for k in set(got) | set(good) if got.get(k) != good.get(k))[:6]))
        victim = sorted(p for p in backups.rglob("*") if p.is_file() and p.stat().st_size > 1000
                        and p.suffix != ".json")[0]
        victim.write_bytes(victim.read_bytes()[:-10] + b"0123456789")
        proc = subprocess.run([sys.executable, str(script), "restore"], env=env, capture_output=True, timeout=60)
        expect(proc.returncode != 0, "повреждённую копию restore должен обнаружить по SHA-256 и завершиться "
                                     "с ненулевым кодом")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main(name):
    try:
        {"balancer": check_balancer, "ledger": check_ledger, "voting": check_voting,
         "backup": check_backup}[name]()
    except AssertionError as error:
        print(error)
        return 1
    except Exception as error:
        print("ошибка выполнения: %r" % error)
        return 1
    return 0
