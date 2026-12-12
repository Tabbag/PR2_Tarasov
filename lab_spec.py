"""Настройки практической работы 2. Менять этот файл не нужно."""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zlib

import labkit as kit

sys.path.insert(0, str(kit.ROOT / "stand"))
from params import stand_params  # noqa: E402

LAB = "pr2"
NUMBER = 2
TITLE = "Надёжность и избыточность: уязвимости, отказы и восстановление многоуровневой системы"
MIN_COMMITS = 8
HEALTH = "/api/health"
THEORY_COUNT = 7
THEORY_QUESTIONS = [
    "Чем уязвимость отличается от угрозы и от инцидента? Приведите пример каждого из своего стенда.",
    "Что такое триада CIA? Какое свойство нарушали ваши эксперименты?",
    "Что такое единая точка отказа и как вы нашли её в своём стенде?",
    "Чем дестабилизирующий фактор отличается от угрозы надёжности?",
    "Назовите внутренние и внешние факторы, которые могли бы нарушить работу вашего стенда.",
    "Почему ошибку в требованиях исправлять дороже, чем ошибку в коде?",
    "Чем предотвращающие методы отличаются от оперативных? Приведите по два примера из работы.",
    "Что такое защитное программирование? Покажите три приёма на своём коде.",
    "Опишите схему повторной отправки с тайм-аутом и экспоненциальной задержкой. Почему важна идемпотентность?",
    "Чем отличаются полная, дифференциальная и инкрементная копии? Что нужно для восстановления из каждой?",
    "Сформулируйте правило 3-2-1. Что такое RPO и RTO? Какие они у вашей схемы?",
    "Какие уровни RAID переживают отказ диска? Почему RAID не заменяет резервную копию?",
    "Что такое блок восстановления и N-версионное программирование? В чём их различие?",
    "Чем горячий резерв отличается от тёплого и холодного? Какой у ваших копий приложения?",
    "Что такое изящная деградация и безопасное состояние? Как они проявились у датчиков?",
]
MESSAGE_STRIPE, STRIPES = 16, 14


def params(v):
    p = dict(stand_params(v))
    p.update({
        "prob": v.choice("prob", [0.80, 0.82, 0.85, 0.88, 0.90, 0.92]),
        "raid_disks": v.num("raid_disks", 4, 8, 2),
        "raid_size": v.num("raid_size", 2, 12, 2),
        "mtbf": v.num("mtbf", 200, 900, 20),
        "mttr": v.num("mttr", 2, 9),
        "lost_disk": v.num("lost_disk", 0, 3),
        "hamming": v.num("hamming", 1, 14),
        "hamming_bit": v.num("hamming_bit", 1, 7),
    })
    return p


def env(v):
    return {"PORT": v.port("port", 0)}


# ------------------------------------------------------------ данные студента

def orders(v):
    p = params(v)
    names = ["ivanova", "petrov", "sidorov", "kim", "orlova", "belov"]
    return [{"order_no": "%s-%03d" % (v.code, n), "payer": v.choice("payer%d" % n, names),
             "amount": v.num("amount%d" % n, 150, 4900, 10)} for n in range(1, p["orders"] + 1)]


def store_files(v):
    """Начальное содержимое хранилища: {путь: байты}."""
    files = {}
    groups = ["Склад", "Заявки", "Ведомости", "Журналы"]
    for number in range(1, 25):
        lines = ["%s;%d;%d" % (v.choice("w%d-%d" % (number, i), ["кабель", "диск", "мышь", "модуль", "порт"]),
                               v.num("q%d-%d" % (number, i), 1, 500), v.num("s%d-%d" % (number, i), 10, 9000))
                 for i in range(v.num("len%d" % number, 20, 90))]
        name = "%s/doc_%s_%02d.csv" % (groups[number % 4], v.code, number)
        files[name] = ("\n".join(lines) + "\n").encode("utf-8")
    return files


def apply_day(v, store, day):
    """Изменения одного рабочего дня: правка, новые файлы, удаление."""
    files = sorted(p for p in store.rglob("*") if p.is_file())
    changed = v.sample("day%d-edit" % day, [p.relative_to(store).as_posix() for p in files],
                       v.num("day%d-count" % day, 3, 6))
    for name in changed:
        with (store / name).open("ab") as handle:
            handle.write(("правка дня %d;%d\n" % (day, v.num("edit%d%s" % (day, name), 1, 999))).encode("utf-8"))
    for number in range(v.num("day%d-new" % day, 1, 3)):
        path = store / "Заявки" / ("day%d_%d_%s.txt" % (day, number + 1, v.code))
        path.write_bytes(("Заявка дня %d номер %d\n" % (day, number + 1)).encode("utf-8"))
    remaining = [p.relative_to(store).as_posix() for p in files if p.relative_to(store).as_posix() not in changed]
    (store / v.choice("day%d-del" % day, remaining)).unlink()


def raid_message(v):
    code = "RC-" + v.hexcode("raid-code", 8)
    text = ("Служебная записка. Массив резервного хранилища варианта %s. Один из четырёх дисков вышел из строя. "
            "Данные восстанавливаются по чётности операцией XOR. Код восстановления: %s. Запишите его в ответы и "
            "объясните, почему при отказе двух дисков такой массив восстановить нельзя. Конец записки." % (v.code, code))
    size = MESSAGE_STRIPE * 3 * STRIPES
    data = text.encode("utf-8")
    return code, data + b" " * (size - len(data))


def raid_disks(v):
    """RAID 5 из 4 дисков: в полосе i блок чётности лежит на диске 3 - i % 4."""
    _, data = raid_message(v)
    disks = [bytearray() for _ in range(4)]
    for stripe in range(STRIPES):
        parity_disk = 3 - stripe % 4
        chunks = [data[(stripe * 3 + n) * MESSAGE_STRIPE:(stripe * 3 + n + 1) * MESSAGE_STRIPE] for n in range(3)]
        parity = bytes(a ^ b ^ c for a, b, c in zip(*chunks))
        queue = list(chunks)
        for disk in range(4):
            disks[disk] += parity if disk == parity_disk else queue.pop(0)
    return [bytes(d) for d in disks]


def crc_records(v):
    """40 записей с CRC32; три искажены после вычисления суммы."""
    bad = sorted(v.shuffled("crc-bad", range(1, 41))[:3])
    lines = []
    for number in range(1, 41):
        payload = "запись=%02d;счёт=%s;сумма=%d" % (number, v.hexcode("acc%d" % number, 6),
                                                    v.num("sum%d" % number, 100, 99999))
        crc = zlib.crc32(payload.encode("utf-8"))
        if number in bad:
            head, amount = payload.rsplit("=", 1)
            payload = "%s=%d" % (head, int(amount) + v.num("delta%d" % number, 1, 9) * 10)
        lines.append("%s|%08x" % (payload, crc))
    return bad, "\n".join(lines) + "\n"


def hamming_word(v):
    """Код Хэмминга (7,4), порядок бит p1 p2 d1 p3 d2 d3 d4, с одной ошибкой."""
    p = params(v)
    d = [(p["hamming"] >> shift) & 1 for shift in (3, 2, 1, 0)]
    word = [d[0] ^ d[1] ^ d[3], d[0] ^ d[2] ^ d[3], d[0], d[1] ^ d[2] ^ d[3], d[1], d[2], d[3]]
    word[p["hamming_bit"] - 1] ^= 1
    return "".join(map(str, word))


BALANCER = '''"""Балансировщик шлюза. handle() решает, какой копии приложения отдать запрос.

backends - список адресов; send(адрес) -> (статус, тело, заголовки), статус 0 - копия не ответила;
method - GET или POST; headers - заголовки запроса (может быть Idempotency-Key).
Исходная версия просто чередует копии по кругу.
"""
import itertools

_counter = itertools.count()


def handle(backends, send, method, headers):
    backend = backends[next(_counter) % len(backends)]
    return send(backend)
'''

LEDGER_RULES = '''"""Правило записи платежа.

db - соединение sqlite3, таблица payments(id, order_no, payer, amount, idem_key); транзакцию открывает вызывающий.
payment - {"order_no", "payer", "amount"}; key - значение заголовка Idempotency-Key или None.
Верните словарь {"receipt": номер записи, "repeated": True/False}.
"""


def apply_payment(db, payment, key):
    cursor = db.execute("INSERT INTO payments(order_no, payer, amount, idem_key) VALUES(?, ?, ?, ?)",
                        (payment["order_no"], payment["payer"], payment["amount"], key))
    return {"receipt": cursor.lastrowid, "repeated": False}
'''

VOTING = '''"""Объединение показаний трёх датчиков.

readings - список из трёх значений (число или None, если датчик не ответил);
low, high - допустимый диапазон (границы включительно); tolerance - допустимое расхождение.
Верните (значение, состояние):
  "ok"       - годных значений три и max - min <= tolerance; значение - медиана;
  "degraded" - годных два, или три, но расходятся больше tolerance; значение - медиана годных
               (для двух значений медиана - их среднее);
  "safe"     - годных меньше двух; значение None.
Исходная версия верит первому датчику.
"""


def aggregate(readings, low, high, tolerance):
    return readings[0], "ok"
'''

PAY_CLIENT = '''"""Клиент оплаты. Запуск: python lab.py pay

Исходная версия: при любой неудаче немедленно повторяет запрос. Исправьте:
  1) у каждого заказа свой Idempotency-Key, один и тот же во всех повторах этого заказа;
  2) паузы между повторами растут: 0.2, 0.4, 0.8, 1.6 с;
  3) попыток не больше 6.
Не меняйте формат журнала pay_log.csv и сброс ведомости в начале.
"""
import csv
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:%(port)s")
HERE = Path(__file__).resolve().parent
MAX_ATTEMPTS = 6


def post(path, body, headers=None):
    request = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                     headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except Exception:
        return 0  # ответ потерян: мы не знаем, выполнена ли операция


def main():
    post("/api/admin/reset", {})
    with (HERE / "orders.csv").open(encoding="utf-8") as handle:
        orders = list(csv.DictReader(handle))
    log_path = HERE.parent / "data" / "pay_log.csv"
    with log_path.open("w", encoding="utf-8", newline="") as log_file:
        log = csv.writer(log_file, lineterminator="\\n")
        log.writerow(["time", "order_no", "attempt", "status"])
        failed = 0
        for order in orders:
            order["amount"] = int(order["amount"])
            for attempt in range(1, MAX_ATTEMPTS + 1):
                status = post("/api/pay", order)
                log.writerow(["%%.3f" %% time.time(), order["order_no"], attempt, status])
                print(order["order_no"], "попытка", attempt, "->", status or "нет ответа")
                if status in (200, 201):
                    break
            else:
                failed += 1
    print("заказов: %%d, не оплачено: %%d" %% (len(orders), failed))


if __name__ == "__main__":
    main()
'''

BACKUP = '''"""Резервное копирование каталога. Команды: full, incr, restore, list.

Пути берутся из переменных окружения STORE_DIR и BACKUP_DIR (так вашу программу проверяют на копии),
по умолчанию - work/data/store и work/data/backups.

Требования:
  full    - копия всех файлов и манифест (JSON) с SHA-256 каждого файла ТЕКУЩЕГО состояния;
  incr    - в копию попадают только новые и изменённые с прошлой копии файлы; манифест описывает всё
            текущее состояние (удалённых файлов в нём нет);
  restore - каталог приводится точно к состоянию последней копии (лишние файлы удаляются);
            перед записью сверяется SHA-256; при несовпадении - сообщение и код выхода не 0;
  list    - номер, вид, время, число скопированных файлов и объём каждой копии.
"""
import os
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
STORE = Path(os.environ.get("STORE_DIR", DATA / "store"))
BACKUPS = Path(os.environ.get("BACKUP_DIR", DATA / "backups"))


def main(command):
    raise SystemExit("команда %s ещё не реализована" % command)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "list")
'''

RAID_README = '''Четыре "диска" массива RAID 5, один потерян. Устройство массива:
- каждый диск разделён на блоки по %d байт, блоки с одним номером i образуют полосу i (с нуля);
- в полосе i блок чётности лежит на диске номер 3 - (i %% 4), диски нумеруются 0..3;
- остальные три блока полосы - данные, идут по порядку номеров дисков;
- чётность - побайтовый XOR трёх блоков данных; текст в кодировке UTF-8.
Напишите recover.py: восстановите потерянный диск, соберите исходный текст и напечатайте его.
''' % MESSAGE_STRIPE

SIM = '''"""Проверка формул резервирования методом Монте-Карло.

Напишите simulate(scheme, p, n, trials), где scheme - "series", "parallel" или "2of3": в каждом испытании каждый
элемент независимо работает с вероятностью p; верните долю испытаний, в которых работает система.
Выведите таблицу: схема, формула, моделирование, расхождение. Возьмите random.seed(%d), trials = 100000.
"""
'''


def generate(v, root):
    work = root / "work"
    port = env(v)["PORT"]
    kit.write_text(work / "gateway" / "balancer.py", BALANCER)
    kit.write_text(work / "ledger" / "ledger_rules.py", LEDGER_RULES)
    kit.write_text(work / "app" / "voting.py", VOTING)
    kit.write_text(work / "client" / "pay.py", PAY_CLIENT % {"port": port})
    kit.write_text(work / "client" / "orders.csv", "order_no,payer,amount\n" + "".join(
        "%(order_no)s,%(payer)s,%(amount)d\n" % o for o in orders(v)))
    kit.write_text(work / "backup" / "backup.py", BACKUP)
    kit.write_text(work / "sim" / "reliability.py", SIM % (int(v.seed[:6], 16)))
    data = work / "data"
    for name in ("store", "backups", "raid"):
        shutil.rmtree(data / name, ignore_errors=True)
    for name, content in store_files(v).items():
        (data / "store" / name).parent.mkdir(parents=True, exist_ok=True)
        (data / "store" / name).write_bytes(content)
    disks = raid_disks(v)
    (data / "raid").mkdir(parents=True, exist_ok=True)
    for number, content in enumerate(disks):
        if number != params(v)["lost_disk"]:
            (data / "raid" / ("disk%d.img" % number)).write_bytes(content)
    kit.write_text(data / "raid" / "ОПИСАНИЕ.txt", RAID_README)
    kit.write_text(data / "raid" / "records.txt", crc_records(v)[1])
    kit.write_text(work / "backup" / "recover.py", '"""Восстановление диска RAID 5. См. work/data/raid/ОПИСАНИЕ.txt\n'
                   'Дополнительно: проверьте CRC32 строк records.txt (формат: данные|crc32) модулем zlib."""\n')


# ------------------------------------------------------------ вопросы и отчёт

def answer_items(v):
    p = params(v)
    return [
        ("A01", "Сервисы стенда, являющиеся единой точкой отказа (имена через запятую)"),
        ("A02", "Лишних списаний после прогона ИСХОДНОГО клиента (extra_charges в /api/report)"),
        ("A03", "Сумма лишних списаний в этом прогоне, руб. (extra_amount)"),
        ("A04", "Доля ошибок probe при остановленной одной копии ДО исправления балансировщика, %"),
        ("A05", "Доля ошибок probe в тех же условиях ПОСЛЕ исправления, %"),
        ("A06", "Номер неисправного датчика (1-3)"),
        ("A07", "Характер неисправности: out_of_range (значения вне диапазона), offset (постоянное смещение) "
                "или silent (не отвечает)"),
        ("A08", "p = %.2f. Надёжность трёх копий, соединённых последовательно (3 знака)" % p["prob"]),
        ("A09", "p = %.2f. Надёжность трёх копий параллельно (4 знака)" % p["prob"]),
        ("A10", "p = %.2f. Надёжность схемы 2 из 3 (4 знака)" % p["prob"]),
        ("A11", "Полезный объём RAID 5 из %d дисков по %d ТБ, ТБ" % (p["raid_disks"], p["raid_size"])),
        ("A12", "Полезный объём RAID 10 из тех же дисков, ТБ"),
        ("A13", "MTBF = %d ч, MTTR = %d ч: простой за год (8760 ч), часов, 1 знак" % (p["mtbf"], p["mttr"])),
        ("A14", "Код восстановления с потерянного диска (RC-...)"),
        ("A15", "Номера искажённых строк records.txt (через запятую)"),
        ("A16", "Получено слово кода Хэмминга (7,4) %s в порядке p1 p2 d1 p3 d2 d3 d4. Номер ошибочного бита "
                "(1-7)" % hamming_word(v)),
        ("A17", "Исправленные информационные биты d1 d2 d3 d4 этого слова (четыре цифры подряд)"),
        ("A18", "Число файлов, скопированных второй инкрементной копией (после дня 2)"),
        ("A19", "Время выполнения restore после аварии, секунд (ваш замер)"),
    ]


def report_sections(v):
    p = params(v)
    chains = ["потеря ответа в сети", "остановка копии приложения", "неисправный датчик", "остановка ledger",
              "повреждение хранилища файлов"]
    return [
        {"title": "1. Объекты уязвимости и точки отказа", "screens": ["S01", "S02"],
         "text": kit.empty_table(["Объект", "Категория", "Нарушаемое свойство (К/Ц/Д)", "Уязвимость", "Критичность"],
                                 8) + "\n\nЕдиные точки отказа: что произошло при остановке каждой и как это "
                 "устранить в реальной системе.\n\n" + kit.fill("анализ")},
        {"title": "2. Цепочки \"фактор - уязвимость - угроза - последствие\"",
         "text": kit.md_table(["Эксперимент", "Фактор (внутр./внеш.)", "Уязвимость", "Угроза", "Последствие",
                               "Предотвращающий метод", "Оперативный метод"],
                              [[c] + [kit.fill("...")] * 6 for c in chains])},
        {"title": "3. Эксперимент А. Временная избыточность: повторы и идемпотентность", "screens": ["S03", "S04", "S05"],
         "text": "Потерянных ответов в вашем стенде: %d%%. Объясните по журналам gateway и ledger, как возникает "
                 "двойное списание (приведите три строки с одним order_no). Покажите код клиента и ledger_rules.\n\n"
                 % p["drop"] + kit.fill("объяснение и код")
                 + "\n\n" + kit.empty_table(["Прогон", "Заказов", "Списаний", "Лишних", "Сумма лишних", "Время"], 3)},
        {"title": "4. Эксперимент Б. Структурная избыточность: переключение на резерв", "screens": ["S06", "S07"],
         "text": kit.empty_table(["Состояние", "Балансировщик", "Запросов", "Ошибок", "Доля ошибок", "Кто отвечал"], 6)
                 + "\n\nПочему POST без ключа нельзя переключать на другую копию? Код balancer.py.\n\n"
                 + kit.fill("объяснение и код")},
        {"title": "5. Эксперимент В. Программная и структурная избыточность: голосование датчиков",
         "screens": ["S08", "S09", "S10"],
         "text": kit.empty_table(["Опыт", "Показания", "Значение", "Состояние", "Что сделала бы реальная система"], 4)
                 + "\n\nЧем медиана лучше среднего? Посчитайте оба варианта на своих показаниях. Код voting.py.\n\n"
                 + kit.fill("расчёт и код")},
        {"title": "6. Эксперимент Г. Информационная избыточность: резервное копирование",
         "screens": ["S11", "S12", "S13"],
         "text": kit.empty_table(["Копия", "Вид", "Время", "Файлов", "Объём, байт"], 3) + "\n\n"
                 "Ваши RPO и RTO, соответствие правилу 3-2-1 (чего не хватает), код backup.py с объяснением.\n\n"
                 + kit.fill("анализ и код")},
        {"title": "7. Эксперимент Д. Чётность, CRC и коды коррекции", "screens": ["S14", "H02"],
         "text": "Код recover.py и проверки CRC32:\n\n```\n[ЗАПОЛНИТЬ: код]\n```\n\nЧто обнаруживает CRC, чего не "
                 "обнаруживает бит чётности, почему CRC не защищает от преднамеренной подмены?\n\n"
                 + kit.fill("объяснение")},
        {"title": "8. Расчёты надёжности и проверка моделированием", "screens": ["H03", "S15"],
         "text": kit.empty_table(["Схема", "Формула", "Расчёт", "Моделирование", "Расхождение"], 3)
                 + "\n\nСравните с опытом Б: какую готовность дали три копии и что ограничивает готовность всей "
                   "системы (gateway и ledger в расчёте последовательного соединения).\n\n" + kit.fill("вывод")},
    ]


def SCREENS(v):
    p = params(v)
    return [
        ("H01", "От руки: схема стенда с 4 сетями и отмеченными единственными точками отказа"),
        ("H02", "От руки: исправление слова Хэмминга и XOR первых 4 байт потерянного блока полосы 0"),
        ("H03", "От руки: расчёт A08-A13 с формулами (p = %.2f)" % p["prob"]),
        ("S01", "Вывод python lab.py ps - все 8 контейнеров работают"),
        ("S02", "Браузер: страница стенда с ФИО при остановленном ledger"),
        ("S03", "python lab.py pay с исходным клиентом: ведомость с лишними списаниями"),
        ("S04", "docker compose logs: три записи об одном заказе (response_lost и payment)"),
        ("S05", "python lab.py pay после исправления: лишних списаний 0"),
        ("S06", "python lab.py probe при остановленной копии ДО исправления балансировщика"),
        ("S07", "python lab.py probe при остановленной копии ПОСЛЕ исправления"),
        ("S08", "Температура с неисправным датчиком до исправления voting.py"),
        ("S09", "Температура после исправления: состояние degraded"),
        ("S10", "Два датчика недоступны: состояние safe"),
        ("S11", "backup.py full, два incr после python lab.py day, затем backup.py list"),
        ("S12", "python lab.py disaster и python lab.py verify: расхождения"),
        ("S13", "backup.py restore и python lab.py verify: совпадение"),
        ("S14", "recover.py: восстановленный текст и номера искажённых записей"),
        ("S15", "reliability.py: таблица формула - моделирование"),
    ]


# ------------------------------------------------------------ команды

def host_env(ctx):
    return dict(os.environ, BASE_URL=ctx.base_url, PYTHONIOENCODING="utf-8")


def cmd_pay(ctx, args):
    started = time.time()
    kit.run([sys.executable, "work/client/pay.py"], env=host_env(ctx), check=False)
    seconds = round(time.time() - started, 1)
    status, _, text, _ = kit.http("GET", ctx.base_url + "/api/report")
    print("\nВедомость (%s с):\n%s" % (seconds, text))
    report = json.loads(text) if status == 200 else {}
    ctx.log("pay", {"seconds": seconds, "charges": report.get("charges"), "extra": report.get("extra_charges"),
                    "extra_amount": report.get("extra_amount")})


def cmd_probe(ctx, args):
    path = ctx.work / "data" / ("probe_%s.csv" % args.label)
    total, errors, served, started = 0, 0, {}, time.time()
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["time", "status", "served_by", "ms"])
        while time.time() - started < args.seconds:
            tick = time.time()
            status, headers, _, ms = kit.http("GET", ctx.base_url + "/api/whoami", timeout=6)
            who = headers.get("X-Served-By", "-")
            writer.writerow(["%.2f" % tick, status, who, round(ms)])
            total += 1
            errors += status != 200
            served[who] = served.get(who, 0) + 1
            print("%s  HTTP %-3s %-5s %4.0f мс" % (time.strftime("%H:%M:%S"), status, who, ms))
            time.sleep(max(0.0, 0.5 - (time.time() - tick)))
    share = 100.0 * errors / max(total, 1)
    print("ИТОГ %s: запросов %d, ошибок %d (%.1f%%), отвечали: %s" % (args.label, total, errors, share, served))
    ctx.log("probe", {"label": args.label, "total": total, "errors": errors, "served": served})


def state_of(store):
    return {p.relative_to(store).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(store.rglob("*")) if p.is_file()}


def events(name):
    return [e for e in kit.journal_read() if e["event"] == name]


def cmd_day(ctx, args):
    day = len(events("day")) + 1
    if day > 2:
        raise kit.LabError("Рабочих дней в сценарии два. Дальше - python lab.py disaster.")
    if events("disaster"):
        raise kit.LabError("Авария уже произошла.")
    store = ctx.work / "data" / "store"
    apply_day(ctx.variant, store, day)
    ctx.log("day", {"day": day, "state": state_of(store)})
    print("Прошёл рабочий день %d: файлы изменены. Сделайте инкрементную копию." % day)


def cmd_disaster(ctx, args):
    if len(events("day")) < 2 or not any((ctx.work / "data" / "backups").rglob("*")):
        raise kit.LabError("Сначала: backup.py full, lab.py day, backup.py incr, lab.py day, backup.py incr.")
    store = ctx.work / "data" / "store"
    files = [p.relative_to(store).as_posix() for p in sorted(store.rglob("*")) if p.is_file()]
    victims = ctx.variant.shuffled("disaster", files)
    for name in victims[:4]:
        (store / name).unlink()
    for name in victims[4:9]:
        data = bytearray((store / name).read_bytes())
        for index in range(0, len(data), 7):
            data[index] ^= 0x5A
        (store / name).write_bytes(bytes(data))
    (store / "ВНИМАНИЕ.txt").write_text("Учебная имитация аварии накопителя.\n", encoding="utf-8")
    ctx.log("disaster", {"deleted": 4, "corrupted": 5})
    print("АВАРИЯ: часть файлов пропала, часть повреждена. Проверьте: python lab.py verify")


def cmd_verify(ctx, args):
    days = events("day")
    if not days:
        raise kit.LabError("Эталона ещё нет: выполните python lab.py day.")
    good, got = days[-1]["data"]["state"], state_of(ctx.work / "data" / "store")
    lost = sorted(set(good) - set(got))
    extra = sorted(set(got) - set(good))
    changed = sorted(k for k in set(good) & set(got) if good[k] != got[k])
    for title, names in (("пропали", lost), ("изменены", changed), ("лишние", extra)):
        print("%s: %d" % (title, len(names)))
        for name in names:
            print("   " + name)
    ok = not (lost or extra or changed)
    print("ХРАНИЛИЩЕ СОВПАДАЕТ С ЭТАЛОНОМ" if ok else "ХРАНИЛИЩЕ НЕ СОВПАДАЕТ С ЭТАЛОНОМ")
    ctx.log("verify", {"ok": ok, "lost": len(lost), "changed": len(changed), "extra": len(extra)})


COMMANDS = {
    "pay": (cmd_pay, "прогнать клиент оплаты и показать ведомость", []),
    "probe": (cmd_probe, "опрашивать стенд и считать долю ошибок", [
        (("--seconds",), {"type": int, "default": 30}),
        (("--label",), {"default": "run", "help": "метка прогона: before, after..."})]),
    "day": (cmd_day, "изменить файлы хранилища (рабочий день)", []),
    "disaster": (cmd_disaster, "имитировать аварию хранилища", []),
    "verify": (cmd_verify, "сравнить хранилище с эталоном", []),
}


def check(ctx):
    results = []
    status = kit.http("GET", ctx.base_url + "/api/health")[0]
    results.append((status == 200, "стенд отвечает, ledger доступен"))
    titles = {"balancer": "balancer.py: переключение на живую копию без опасных повторов",
              "ledger": "ledger_rules.py: идемпотентность платежей",
              "voting": "voting.py: диапазон, медиана, безопасное состояние",
              "backup": "backup.py: полная и инкрементная копии, восстановление с проверкой SHA-256"}
    for name, title in titles.items():
        proc = kit.run([sys.executable, "-c", "import sys, lab_checks; sys.exit(lab_checks.main(%r))" % name],
                       check=False, capture=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                                           PYTHONIOENCODING="utf-8"), timeout=180)
        detail = "" if proc.returncode == 0 else " - " + (proc.stdout.strip() or proc.stderr.strip()[-300:])
        results.append((proc.returncode == 0, title + detail))
    runs = [e["data"] for e in events("pay")]
    results.append((any(r.get("extra") for r in runs), "был прогон исходного клиента с лишними списаниями"))
    last = runs[-1] if runs else {}
    results.append((last.get("extra") == 0 and last.get("charges") == params(ctx.variant)["orders"],
                    "последний прогон pay: все заказы оплачены ровно по одному разу"))
    verifies = events("verify")
    results.append((bool(verifies) and verifies[-1]["data"]["ok"] and bool(events("disaster")),
                    "после аварии хранилище восстановлено и проверено командой verify"))
    labels = {e["data"]["label"] for e in events("probe")}
    results.append(({"before", "after"} <= labels, "есть прогоны probe с метками before и after"))
    return results
