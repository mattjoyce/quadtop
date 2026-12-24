"""Blackbox download and erase against the fake FC, plus the write allowlist."""
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest

from quadtop import blackbox, decode, model, msp
from quadtop.fake import FakeTransport


class Allowlist(unittest.TestCase):
    def test_encode_refuses_every_write(self):
        for cmd in (msp.DATAFLASH_ERASE, msp.REBOOT, 200, 202, 214, 217, 250):
            with self.assertRaises(msp.NotAllowed):
                msp.encode(cmd)

    def test_reboot_only_into_mass_storage(self):
        for mode in (2, 3):
            msp._encode_write(msp.REBOOT, bytes([mode]))
        for mode in (b"", b"\x00", b"\x01", b"\x04"):  # firmware, bootloader, DFU
            with self.assertRaises(msp.NotAllowed):
                msp._encode_write(msp.REBOOT, mode)

    def test_other_writes_refused(self):
        for cmd in (200, 202, 214, 217, 250):  # SET_RAW_RC, SET_PID, SET_MOTOR, ..., EEPROM_WRITE
            with self.assertRaises(msp.NotAllowed):
                msp._encode_write(cmd, b"")

    def test_writes_are_sent_only_from_msp_py(self):
        """The write surface is two functions in one file; keep it that way."""
        import glob
        here = os.path.join(os.path.dirname(__file__), "..", "quadtop")
        for path in glob.glob(os.path.join(here, "*.py")):
            if os.path.basename(path) in ("msp.py", "fake.py"):
                continue
            src = open(path).read()
            self.assertNotIn("_write=True", src, path)
            self.assertNotIn("_encode_write", src, path)
        src = open(os.path.join(here, "msp.py")).read()
        self.assertEqual(src.count("_write=True"), 2)


class ArmedFake(FakeTransport):
    """The fake with ARM active in STATUS_EX."""

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        r = super().request(cmd, payload, timeout=timeout, _write=_write)
        if cmd == msp.STATUS_EX:
            arm = decode.boxnames(super().request(msp.BOXNAMES)).index("ARM")
            b = bytearray(r)
            b[6:10] = (int.from_bytes(b[6:10], "little") | 1 << arm).to_bytes(4, "little")
            r = bytes(b)
        return r


class Patched(FakeTransport):
    """The fake with some replies replaced."""
    override = {}

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if cmd in self.override:
            return self.override[cmd]
        return super().request(cmd, payload, timeout=timeout, _write=_write)


class SilentErase(FakeTransport):
    """Goes quiet from the erase command until the erase finishes."""

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if self.erase_started and time.monotonic() - self.erase_started < 3:
            time.sleep(0.05)
            raise msp.NoReply(f"no reply to MSP {cmd}")
        reply = super().request(cmd, payload, timeout=timeout, _write=_write)
        if cmd == msp.DATAFLASH_ERASE:
            raise msp.NoReply(f"no reply to MSP {cmd}")
        return reply


class RejectsErase(FakeTransport):
    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if cmd == msp.DATAFLASH_ERASE:
            raise msp.MspError(f"FC rejected MSP {cmd}")
        return super().request(cmd, payload, timeout=timeout, _write=_write)


class Preflight(unittest.TestCase):
    def test_disarmed_betaflight_passes(self):
        self.assertEqual(msp.write_preflight(FakeTransport())[0], "BTFL")

    def test_refusals(self):
        cases = {
            "armed": ArmedFake(),
            "inav": type("Inav", (Patched,), {"override": {msp.FC_VARIANT: b"INAV"}})(),
            "old api": type("Old", (Patched,), {"override": {msp.API_VERSION: b"\x00\x01\x2c"}})(),
            "no ARM mode": type("NoArm", (Patched,), {"override": {msp.BOXNAMES: b"ANGLE;HORIZON;"}})(),
        }
        for why, t in cases.items():
            with self.subTest(why):
                with self.assertRaises(msp.WriteRefused):
                    msp.erase_flash(t)
                with self.assertRaises(msp.WriteRefused):
                    msp.reboot_to_msc(t)
                self.assertIsNone(t.erase_started)


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.t = FakeTransport()
        self.static = model.Static(craft="AIR75 F", firmware="2026.6.0", board={"board_name": "X"})

    def test_download_writes_bbl_sidecar_and_sums(self):
        seen = []
        info = blackbox.download(self.t, self.static, lambda d, n: seen.append((d, n)), root=self.tmp)
        self.assertEqual(info["bytes"], len(self.t.flash))
        self.assertEqual(info["flights"], 2)
        with open(info["path"], "rb") as f:
            data = f.read()
        self.assertEqual(data, self.t.flash)
        self.assertEqual(hashlib.sha256(data).hexdigest(), info["sha256"])
        folder = os.path.dirname(info["path"])
        self.assertTrue(info["path"].startswith(os.path.join(self.tmp, "air75-f")))
        self.assertIn(info["sha256"], open(os.path.join(folder, "SHA256SUMS")).read())
        side = json.load(open(info["path"][:-4] + ".json"))
        self.assertEqual(side["craft"], "AIR75 F")
        self.assertGreater(len(seen), 10)  # clamped 2 KiB replies -> many chunks
        self.assertFalse([f for f in os.listdir(folder) if f.endswith(".part")])

    def test_cancel_leaves_no_partial_file(self):
        ev = threading.Event()
        ev.set()
        with self.assertRaises(blackbox.BlackboxError):
            blackbox.download(self.t, self.static, cancel=ev, root=self.tmp)
        for _, _, files in os.walk(self.tmp):
            self.assertFalse([f for f in files if f.endswith((".part", ".bbl"))])

    def test_erase_refused_when_armed(self):
        t = ArmedFake()
        with self.assertRaises(blackbox.BlackboxError):
            blackbox.erase(t)
        self.assertGreater(blackbox.summary(t)["used"], 0)

    def test_erase_waits_until_empty(self):
        info = blackbox.erase(self.t)
        self.assertGreaterEqual(info["seconds"], 2.5)
        self.assertEqual(blackbox.summary(self.t)["used"], 0)
        with self.assertRaises(blackbox.BlackboxError):
            blackbox.download(self.t, self.static, root=self.tmp)

    def test_erase_survives_a_silent_flight_controller(self):
        # The Air75 II answers nothing, not even the erase command itself,
        # until its flash chip is done.
        info = blackbox.erase(SilentErase())
        self.assertGreaterEqual(info["seconds"], 0.5)

    def test_rejected_erase_is_reported_as_such(self):
        t = RejectsErase()
        with self.assertRaisesRegex(blackbox.BlackboxError, "rejected"):
            blackbox.erase(t)
        self.assertGreater(blackbox.summary(t)["used"], 0)


if __name__ == "__main__":
    unittest.main()
