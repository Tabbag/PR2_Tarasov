"""Резервное копирование каталога. Команды: full, incr, restore, list.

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
