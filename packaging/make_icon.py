#!/usr/bin/env python3
"""Draw the app icon as a PNG with the standard library only.

A ducted quad seen from above, nose up: orange ducts, yellow three-blade props
and a domed canopy with a camera at the front, on black.
usage: make_icon.py OUT.png [SIZE]     100 for the launcher, 256 for the Store
"""
import math
import struct
import sys
import zlib

BLACK, DARK = (0, 0, 0), (120, 48, 0)
ORANGE, YELLOW, PALE = (255, 122, 0), (255, 205, 0), (255, 244, 190)
AA = 4  # samples per pixel edge
ROTORS = ((26, 27, 1), (74, 27, -1), (26, 73, -1), (74, 73, 1))  # x, y, spin


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def colour(x, y):
    """Colour at (x, y) on a 100x100 canvas."""
    # camera, then the dome: an egg shape lit from the upper left
    if (x - 50) ** 2 + (y - 33.5) ** 2 <= 3.6 ** 2:
        return BLACK
    dome = math.hypot((x - 50) / 13.5, (y - 50) / 21)
    if dome <= 1:
        light = math.hypot((x - 45.5) / 17, (y - 43) / 26)
        return mix(PALE, YELLOW, light * 2.2) if light < .45 else mix(YELLOW, ORANGE, (light - .45) * 1.5)
    if dome <= 1.2:
        return BLACK  # a gap, so the dome stands off the frame
    for cx, cy, spin in ROTORS:
        dx, dy = x - cx, y - cy
        d = math.hypot(dx, dy)
        if 18.5 <= d <= 23:
            return ORANGE
        if d <= 3.6:
            return ORANGE
        if d < 17:
            # three blades, swept in the direction of spin
            a = (math.atan2(dy, dx) * spin - d * .045 + math.pi / 6) % (2 * math.pi / 3)
            if min(a, 2 * math.pi / 3 - a) * d <= 3.1:
                return YELLOW
    if any(math.hypot(x - cx, y - cy) < 18.5 for cx, cy, _ in ROTORS):
        return BLACK
    if min(abs(x - y), abs(x + y - 100)) <= 4 and 34 <= x <= 66:
        return DARK
    return BLACK


def pixel(px, py, n):
    pts = [colour((px + (i + .5) / AA) * 100 / n, (py + (j + .5) / AA) * 100 / n)
           for i in range(AA) for j in range(AA)]
    return bytes(int(sum(p[k] for p in pts) / len(pts)) for k in range(3))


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
