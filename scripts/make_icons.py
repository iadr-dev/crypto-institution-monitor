"""Generate the PWA icons (PNG) with the standard library only. Run: uv run --no-project scripts/make_icons.py"""

import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "mobile" / "icons"
BG = (11, 14, 20)
TOP, BOTTOM = (31, 111, 235), (34, 197, 94)  # blue -> green, matches the web brand mark


def pixel(x: float, y: float) -> tuple[int, int, int]:
    """Diamond centred in a full-bleed square (safe for maskable icons: content in the inner 60%)."""
    if abs(x - 0.5) + abs(y - 0.5) > 0.3:
        return BG
    t = (x + y) / 2
    return tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM))


def png(size: int) -> bytes:
    rows = b"".join(
        b"\x00" + b"".join(bytes(pixel((i + 0.5) / size, (j + 0.5) / size)) for i in range(size))
        for j in range(size)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, size in (("icon-192.png", 192), ("icon-512.png", 512), ("apple-touch-icon.png", 180)):
        (OUT / name).write_bytes(png(size))
        print("wrote", OUT / name)
