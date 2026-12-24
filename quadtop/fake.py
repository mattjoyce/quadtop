"""A stand-in flight controller for running quadtop without a quad.

Static replies come from a captured fixture (quadtop/fixtures/, the Air75 II
by default); a reply recorded as null is rejected like the real FC did. Live
replies are synthesised (a 1S pack sagging, sticks wandering, AUX1 creeping toward ARM).
"""
import json
import math
import os
import struct
import time

from . import msp

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
FIXTURE = os.path.join(FIXTURES, "air75ii-bench.json")


def fixture_path(name):
    """A fixture by path, or by name inside quadtop/fixtures/."""
    if os.path.exists(name):
        return name
    p = os.path.join(FIXTURES, name if name.endswith(".json") else name + ".json")
    if not os.path.exists(p):
        raise FileNotFoundError(f"no fixture {name}")
    return p


def all_fixtures():
    return sorted(os.path.join(FIXTURES, f) for f in os.listdir(FIXTURES) if f.endswith(".json"))


class FakeTransport:
    def __init__(self, port=None, fixture=None):
        self.fixture = fixture_path(fixture or FIXTURE)
        with open(self.fixture) as f:
            self.replies = {k: bytes.fromhex(v) for k, v in json.load(f)["replies"].items() if v is not None}
        self.t0 = time.monotonic()
        # 8 MiB flash holding two short "flights"; reads are clamped to 2 KiB
        # like a real FC buffer, and erase takes a few seconds.
        log = b"H Product:Blackbox flight data recorder by Nicholas Sherlock\n" + bytes(range(256)) * 600
        self.flash = log + log
        self.flash_total = 8 * 1024 * 1024
        self.erase_started = None

    def _summary(self):
        erasing = self.erase_started is not None and time.monotonic() - self.erase_started < 3
        if self.erase_started is not None and not erasing:
            self.flash, self.erase_started = b"", None
        flags = 2 | (0 if erasing else 1)
        return struct.pack("<BIII", flags, 2048, self.flash_total, len(self.flash))

    def close(self):
        pass

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        # same allowlist as the real transport
        msp._encode_write(cmd, payload) if _write else msp.encode(cmd, payload)
        t = time.monotonic() - self.t0
        if cmd == msp.DATAFLASH_SUMMARY:
            return self._summary()
        if cmd == msp.DATAFLASH_READ:
            addr, want = struct.unpack_from("<IH", payload)
            data = self.flash[addr:addr + min(want, 2048)]
            return struct.pack("<IHB", addr, len(data), 0) + data
        if cmd == msp.DATAFLASH_ERASE:
            self.erase_started = time.monotonic()
            return b""
        if cmd == msp.UID:
            return bytes(range(12))
        if cmd == msp.REBOOT:
            raise msp.MspError("fake has no mass storage")
        if cmd == msp.BLACKBOX_CONFIG:
            return struct.pack("<BBBBHBI", 1, 1, 1, 2, 2, 0, 0)
        if cmd == msp.RC:
            ch = [1500 + int(300 * math.sin(t * 0.9)), 1500 + int(200 * math.sin(t * 1.3)),
                  1500 + int(80 * math.sin(t * 0.4)), 1000 + int(400 * (1 + math.sin(t * 0.3)) / 2),
                  1600 + int(90 * math.sin(t * 0.2)), 1500, 1000, 1000]
            return struct.pack("<16H", *(ch + [1500] * 8))
        if cmd == msp.ATTITUDE:
            return struct.pack("<hhh", int(80 * math.sin(t * 0.7)), int(-50 * math.sin(t * 0.5)),
                               int(t * 20) % 360)
        if cmd == msp.MOTOR:
            base = 1000 + int(300 * (1 + math.sin(t * 0.3)) / 2)
            return struct.pack("<8H", base, base + 12, base - 8, base + 3, 0, 0, 0, 0)
        if cmd == msp.RAW_IMU:
            n = lambda k: int(6 * math.sin(t * (7 + k)) + 2 * math.sin(t * 31))  # noqa: E731
            return struct.pack("<9h", 70, 50, 2040, n(0), n(1), n(2), 0, 0, 0)
        v = 4.15 - 0.002 * t
        if cmd == msp.ANALOG:
            rssi = int(1023 * (0.85 + 0.15 * math.sin(t * 0.25)))
            return struct.pack("<BHHhH", int(v * 10), int(t * 3), rssi, 120, int(v * 100))
        if cmd == msp.BATTERY_STATE:
            return struct.pack("<BHBHHBH", 1, 550, int(v * 10), int(t * 3), 120, 0, int(v * 100))
        if cmd == msp.STATUS_EX:
            if "status_ex" not in self.replies:
                raise msp.MspError(f"FC rejected MSP {cmd}")
            b = bytearray(self.replies["status_ex"])
            if len(b) > 20 and b[16] == 29:
                b[17:21] = struct.pack("<I", 1 << 28)  # ARM_SWITCH only, as on the bench
            return bytes(b)
        key = {v: k for k, v in vars(msp).items() if isinstance(v, int) and k.isupper()}.get(cmd)
        name = {"GYRO_SENSOR_ACTIVE": "gyro_sensor_active", "MCU_INFO": "mcu_info"}.get(
            key, (key or "").lower())
        if name in self.replies:
            return self.replies[name]
        raise msp.MspError(f"FC rejected MSP {cmd}")
