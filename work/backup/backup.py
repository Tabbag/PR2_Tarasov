import os
import sys
import json
import hashlib
import shutil
from pathlib import Path
from datetime import datetime

DATA = Path(__file__).resolve().parents[1] / "data"
STORE = Path(os.environ.get("STORE_DIR", DATA / "store"))
BACKUPS = Path(os.environ.get("BACKUP_DIR", DATA / "backups"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copies():
    return sorted(
        p for p in BACKUPS.iterdir()
        if p.is_dir() and (p / "manifest.json").exists()
    )


def manifest(folder):
    return json.loads(
        (folder / "manifest.json").read_text(encoding="utf-8")
    )


def main(command):
    BACKUPS.mkdir(parents=True, exist_ok=True)
    history = copies()

    if command in ("full", "incr"):
        if command == "incr" and not history:
            raise SystemExit("Сначала создайте полную копию")

        previous = {}
        if command == "incr":
            previous = manifest(history[-1])["files"]

        folder = BACKUPS / f"{len(history) + 1:04d}"
        folder.mkdir()

        files = {}
        count = 0
        size = 0

        for path in sorted(STORE.rglob("*")):
            if not path.is_file():
                continue

            name = path.relative_to(STORE).as_posix()
            digest = sha(path)

            if name in previous and previous[name]["sha256"] == digest:
                files[name] = previous[name]
            else:
                target = folder / "files" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)

                files[name] = {
                    "sha256": digest,
                    "copy": folder.name
                }

                count += 1
                size += path.stat().st_size

        info = {
            "number": folder.name,
            "type": command,
            "time": datetime.now().isoformat(),
            "count": count,
            "size": size,
            "files": files
        }

        (folder / "manifest.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        print(f"{command}: файлов {count}, байт {size}")

    elif command == "list":
        for folder in history:
            m = manifest(folder)
            print(
                m["number"], m["type"], m["time"],
                "файлов:", m["count"],
                "байт:", m["size"]
            )

    elif command == "restore":
        if not history:
            raise SystemExit("Нет резервных копий")

        files = manifest(history[-1])["files"]

        for name, info in files.items():
            source = BACKUPS / info["copy"] / "files" / name
            if not source.exists() or sha(source) != info["sha256"]:
                raise SystemExit(f"Ошибка SHA-256: {name}")

        STORE.mkdir(parents=True, exist_ok=True)

        for path in STORE.rglob("*"):
            if path.is_file():
                if path.relative_to(STORE).as_posix() not in files:
                    path.unlink()

        for name, info in files.items():
            source = BACKUPS / info["copy"] / "files" / name
            target = STORE / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        print(f"Восстановлено файлов: {len(files)}")

    else:
        raise SystemExit("Неизвестная команда")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "list")