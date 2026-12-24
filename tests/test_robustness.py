"""Decoders are total over truncated replies; the parser resyncs after garbage."""
import json
import os
import struct
import unittest

from quadtop import decode, msp
from quadtop.fake import all_fixtures

DECODERS = {
    "api_version": decode.api_version,
    "fc_variant": decode.fc_variant,
    "fc_version": decode.fc_version,
    "board_info": decode.board_info,
    "build_info": decode.build_info,
    "boxnames": decode.boxnames,
    "pid": decode.pid,
    "status_ex": decode.status_ex,
    "analog": decode.analog,
    "battery_state": decode.battery_state,
    "rc": decode.rc,
    "attitude": decode.attitude,
    "motor": decode.motor,
    "raw_imu": decode.raw_imu,
    "gyro_sensor_active": decode.gyro_sensor,
    "blackbox_config": decode.blackbox_config,
    "dataflash_summary": decode.dataflash_summary,
}


class Total(unittest.TestCase):
    def test_every_prefix_of_every_reply_decodes(self):
        for path in all_fixtures():
            replies = json.load(open(path))["replies"]
            for name, fn in DECODERS.items():
                if not replies.get(name):
                    continue
                b = bytes.fromhex(replies[name])
                for k in range(len(b) + 1):
                    with self.subTest(fixture=os.path.basename(path), reply=name, length=k):
                        fn(b[:k])

    def test_mode_ranges_prefixes(self):
        for path in all_fixtures():
            r = json.load(open(path))["replies"]
            names = decode.boxnames(bytes.fromhex(r["boxnames"]))
            ids = list(bytes.fromhex(r["boxids"]))
            b = bytes.fromhex(r["mode_ranges"])
            for k in range(len(b) + 1):
                decode.mode_ranges(b[:k], ids, names)

    def test_battery_current_is_signed(self):
        b = struct.pack("<BHBHhBH", 4, 1500, 0, 10, -150, 0, 1600)
        self.assertEqual(decode.battery_state(b)["amps"], -1.5)

    def test_armed_uses_arm_box_index(self):
        self.assertTrue(decode.armed(("ANGLE", "ARM"), 0b10))
        self.assertFalse(decode.armed(("ANGLE", "ARM"), 0b01))
        self.assertFalse(decode.armed(("ANGLE",), 0b11))


def v1_reply(cmd, payload):
    body = bytes([len(payload), cmd]) + payload
    chk = 0
    for b in body:
        chk ^= b
    return b"$M>" + body + bytes([chk])


class Resync(unittest.TestCase):
    def test_corrupt_length_does_not_eat_next_frame(self):
        p = msp.Parser()
        p.feed(b"$M>\x05\x65" + v1_reply(1, b"\x00\x01\x2e"))
        frames = []
        while (f := p.pop()) is not None:
            frames.append(f)
        self.assertIn((1, True, b"\x00\x01\x2e"), frames)

    def test_huge_v2_length_skipped(self):
        p = msp.Parser()
        p.feed(b"$X>\x00\x01\x00\xff\xff" + v1_reply(2, b"BTFL"))
        self.assertEqual(p.pop(), (2, True, b"BTFL"))


if __name__ == "__main__":
    unittest.main()
