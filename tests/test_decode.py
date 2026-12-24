"""Decoder tests against real replies captured from the Air75 II on 2026-12-11.

Bench state at capture: USB power only, no LiPo, no radio link, disarmed.
"""
import json
import os
import unittest

from quadtop import decode, msp

FIX = os.path.join(os.path.dirname(__file__), "..", "quadtop", "fixtures", "air75ii-bench.json")
R = {k: bytes.fromhex(v) for k, v in json.load(open(FIX))["replies"].items() if v is not None}


class Identity(unittest.TestCase):
    def test_version_and_board(self):
        self.assertEqual(decode.fc_version(R["fc_version"]), "2026.6.0-alpha")
        b = decode.board_info(R["board_info"])
        self.assertEqual(b["board_id"], "G473")
        self.assertEqual(b["target"], "STM32G47X")
        self.assertEqual(b["board_name"], "BETAFPVG473_V2")
        self.assertEqual(b["manufacturer"], "BEFH")
        self.assertEqual(decode.build_info(R["build_info"]), "May 15 2026 06:14:55 e92c108")
        self.assertEqual(R["name"].decode(), "AIR75 F")
        self.assertEqual(decode.text(R["text_release"]), "2026.6.0-alpha")

    def test_gyro(self):
        self.assertEqual(decode.gyro_sensor(R["gyro_sensor_active"]), ["BMI270"])


class Modes(unittest.TestCase):
    def setUp(self):
        self.names = decode.boxnames(R["boxnames"])
        self.ids = list(R["boxids"])

    def test_boxnames(self):
        self.assertEqual(self.names[:3], ["ARM", "ANGLE", "HORIZON"])
        self.assertEqual(len(self.names), len(self.ids))

    def test_mode_ranges(self):
        ranges = decode.mode_ranges(R["mode_ranges"], self.ids, self.names)
        by_mode = {r["mode"]: r for r in ranges}
        self.assertEqual(by_mode["ARM"], {"mode": "ARM", "aux": 0, "lo": 1700, "hi": 2100})
        self.assertEqual(by_mode["HORIZON"]["aux"], 1)
        self.assertEqual((by_mode["HORIZON"]["lo"], by_mode["HORIZON"]["hi"]), (1300, 1700))
        self.assertIn("FLIP OVER AFTER CRASH", by_mode)

    def test_status_ex(self):
        s = decode.status_ex(R["status_ex"])
        self.assertEqual(s["cycle_us"], 316)
        self.assertEqual(s["sensors"], ["ACC", "GYRO"])
        self.assertEqual(decode.active_modes(s["mode_bits"], self.names), ["HORIZON"])
        self.assertEqual(s["arming_flag_count"], 29)
        self.assertEqual(s["arming_blockers"], ["RX_FAILSAFE", "DSHOT_TELEM"])
        self.assertFalse(s["reboot_required"])

    def test_arm_switch_is_last_reported_bit(self):
        self.assertEqual(decode.arming_blockers(1 << 28, 29), ["ARM_SWITCH"])
        self.assertEqual(decode.arming_blockers(1 << 29, 30), ["ARM_SWITCH"])


class Live(unittest.TestCase):
    def test_analog_and_battery(self):
        a = decode.analog(R["analog"])
        self.assertAlmostEqual(a["vbat"], 0.69)
        b = decode.battery_state(R["battery_state"])
        self.assertEqual(b["cells"], 0)
        self.assertEqual(b["capacity_mah"], 550)
        self.assertEqual(b["state"], "NOT_PRESENT")

    def test_rc_attitude_motor_imu(self):
        rc = decode.rc(R["rc"])
        self.assertEqual(rc[:5], [1500, 1500, 1500, 885, 1675])
        att = decode.attitude(R["attitude"])
        self.assertEqual((att["roll"], att["pitch"], att["yaw"]), (1.7, -2.3, 81))
        self.assertEqual(decode.motor(R["motor"]), [1000, 1000, 1000, 1000])
        self.assertEqual(len(decode.raw_imu(R["raw_imu"])["gyro"]), 3)

    def test_pid(self):
        self.assertEqual(decode.pid(R["pid"])["roll"], (33, 60, 21))


class Framing(unittest.TestCase):
    def test_write_commands_refused(self):
        for cmd in (200, 202, 214, 217, 68, 0x3003):  # SET_RAW_RC, SET_PID, SET_MOTOR, ...
            with self.assertRaises(msp.NotAllowed):
                msp.encode(cmd)

    def test_roundtrip_v1_v2_and_jumbo(self):
        p = msp.Parser()
        # v1 reply
        body = bytes([3, msp.API_VERSION, 0, 1, 48])
        chk = 0
        for x in body:
            chk ^= x
        p.feed(b"$M>" + body + bytes([chk]))
        self.assertEqual(p.pop(), (1, True, b"\x00\x01\x30"))
        # v1 jumbo reply
        payload = bytes(range(256)) * 2
        hdr = bytes([255, msp.BOXNAMES]) + len(payload).to_bytes(2, "little")
        chk = 0
        for x in hdr + payload:
            chk ^= x
        p.feed(b"$M>" + hdr + payload + bytes([chk]))
        self.assertEqual(p.pop(), (msp.BOXNAMES, True, payload))
        # v2 reply, split across feeds
        body = bytes([0]) + (0x300D).to_bytes(2, "little") + (2).to_bytes(2, "little") + b"\x01\x0f"
        frame = b"$X>" + body + bytes([msp.crc8_dvb_s2(body)])
        p.feed(frame[:5])
        self.assertIsNone(p.pop())
        p.feed(frame[5:])
        self.assertEqual(p.pop(), (0x300D, True, b"\x01\x0f"))

    def test_bad_checksum_skipped(self):
        p = msp.Parser()
        p.feed(b"$M>\x01\x01\x00\xff" + b"$M>\x00\x02\x02")
        self.assertEqual(p.pop(), (2, True, b""))



class Versions(unittest.TestCase):
    """Facts from SITL captures of four Betaflight releases."""

    def load(self, name):
        path = os.path.join(os.path.dirname(FIX), name)
        return {k: bytes.fromhex(v) for k, v in json.load(open(path))["replies"].items() if v is not None}

    def test_identity_per_release(self):
        for tag, api in [("4.4.3", (1, 45)), ("4.5.5", (1, 46)), ("2025.12.5", (1, 47)), ("2026.6.2", (1, 48))]:
            with self.subTest(tag=tag):
                r = self.load(f"sitl-{tag}.json")
                self.assertEqual(decode.fc_variant(r["fc_variant"]), "BTFL")
                self.assertEqual(decode.api_version(r["api_version"]), api)

    def test_msp2_identity_arrives_in_2025_12(self):
        self.assertNotIn("mcu_info", self.load("sitl-4.5.5.json"))
        self.assertIn("mcu_info", self.load("sitl-2025.12.5.json"))

    def test_arming_flag_names_follow_api(self):
        # bit 3 and bit 20 were renamed after 4.4; ARM_SWITCH is always the last bit
        flags = 1 << 3 | 1 << 20 | 1 << 25
        self.assertEqual(decode.arming_blockers(flags, 26, (1, 45)), ["BAD_RX", "RPMFILTER", "ARM_SWITCH"])
        self.assertEqual(decode.arming_blockers(flags, 26, (1, 46)),
                         ["NOT_DISARMED", "DSHOT_TELEM", "ARM_SWITCH"])
        self.assertEqual(decode.arming_blockers(1 << 29, 30, (1, 48)), ["ARM_SWITCH"])


if __name__ == "__main__":
    unittest.main()
