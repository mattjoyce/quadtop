#!/usr/bin/env python3
"""Draw the app icon as a PNG with the standard library only.

A quad seen from above in orange, black and blue: orange front rotors, blue
rear rotors, on an X frame.
usage: make_icon.py OUT.png [SIZE]     100 for the launcher, 256 for the Store
"""
import struct
import sys
import zlib

BLACK, ORANGE, BLUE = (0, 0, 0), (255, 122, 0), (30, 120, 255)
AA = 3  # samples per pixel edge


def colour(x, y):
    """Colour at (x, y) on a 100x100 canvas."""
    for cx, cy in ((25, 25), (75, 25), (25, 75), (75, 75)):
        c = ORANGE if cy < 50 else BLUE
        d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
        if d <= 5 or 16 <= d <= 21:
            return c
    if abs(x - 50) + max(0, abs(y - 50) - 8) <= 11:
        return ORANGE if y < 50 else BLUE
    if min(abs(x - y), abs(x + y - 100)) <= 4.5 and 25 <= x <= 75:
        return ORANGE if y < 50 else BLUE
    return BLACK


def pixel(px, py, n):
    pts = [colour((px + (i + .5) / AA) * 100 / n, (py + (j + .5) / AA) * 100 / n)
           for i in range(AA) for j in range(AA)]
    return bytes(sum(p[k] for p in pts) // len(pts) for k in range(3))


def png(path, n=100):
    raw = b"".join(b"\0" + b"".join(pixel(x, y, n) for x in range(n)) for y in range(n))

    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    png(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 100)
