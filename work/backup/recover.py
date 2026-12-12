from pathlib import Path
import zlib

RAID = Path(__file__).resolve().parents[1] / "data" / "raid"
BLOCK = 16

disks = {}
for i in range(4):
    path = RAID / f"disk{i}.img"
    if path.exists():
        disks[i] = path.read_bytes()

missing = next(i for i in range(4) if i not in disks)
length = len(next(iter(disks.values())))

recovered = bytes(
    disks[a][i] ^ disks[b][i] ^ disks[c][i]
    for a, b, c in [tuple(disks)]
    for i in range(length)
)

disks[missing] = recovered
text = bytearray()

for stripe in range(length // BLOCK):
    parity = 3 - stripe % 4
    start = stripe * BLOCK

    for disk in range(4):
        if disk != parity:
            text.extend(disks[disk][start:start + BLOCK])

print("Потерянный диск:", missing)
print("Восстановленный текст:")
print(text.rstrip(b"\x00").decode("utf-8"))

print("\nXOR первых четырёх байт:")
print(recovered[:4].hex(" "))

print("\nПовреждённые записи CRC32:")

count = 0

for line in (RAID / "records.txt").read_text(
    encoding="utf-8"
).splitlines():
    data, expected = line.rsplit("|", 1)
    actual = f"{zlib.crc32(data.encode('utf-8')):08x}"

    if actual != expected.lower():
        print(data)
        count += 1

print("Всего повреждённых записей:", count)