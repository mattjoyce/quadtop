"""Port discovery over a fake /dev tree: probe, don't guess."""
import os
import tempfile
import unittest

from quadtop import msp


class Opener:
    """Stands in for SerialTransport; only paths in `fcs` answer MSP."""

    def __init__(self, fcs, busy=()):
        self.fcs, self.busy, self.opened = set(fcs), set(busy), []

    def __call__(self, path):
        if os.path.realpath(path) in self.busy:
            raise OSError("busy")
        self.opened.append(path)
        outer = self

        class T:
            def request(self, cmd, payload=b"", *, timeout=None, _write=False):
                if os.path.realpath(path) in outer.fcs:
                    return b"\x00\x01\x2e"
                raise msp.MspError("no reply")

            def close(self):
                pass
        return T()


class Ports(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.dev = os.path.join(self.root, "dev")
        self.by_id = os.path.join(self.dev, "serial", "by-id")
        os.makedirs(self.by_id)

    def tty(self, name, link=None):
        path = os.path.join(self.dev, name)
        open(path, "w").close()
        if link:
            os.symlink(path, os.path.join(self.by_id, link))
        return path

    def test_order_named_then_other_then_bare(self):
        gps = self.tty("ttyACM0", "usb-u-blox_GNSS-if00")
        fc = self.tty("ttyACM1", "usb-Betaflight_STM32F7-if00")
        cp = self.tty("ttyUSB0")
        got = msp.candidate_ports(self.by_id, self.dev)
        self.assertEqual([os.path.realpath(p) for p in got], [fc, gps, cp])

    def test_finds_fc_behind_usb_bridge_and_skips_other_device(self):
        self.tty("ttyACM0", "usb-Arduino_Uno-if00")  # sorts first, doesn't answer MSP
        fc = self.tty("ttyUSB0", "usb-Silicon_Labs_CP2102-if00-port0")
        op = Opener(fcs=[fc])
        found = msp.find_port(self.by_id, self.dev, opener=op)
        self.assertEqual(os.path.realpath(found), fc)
        self.assertEqual(os.path.basename(op.opened[0]), "usb-Arduino_Uno-if00")

    def test_nothing_answers(self):
        self.tty("ttyACM0")
        self.assertIsNone(msp.find_port(self.by_id, self.dev, opener=Opener(fcs=[])))

    def test_port_held_by_another_quadtop_is_skipped(self):
        a = self.tty("ttyACM0", "usb-Betaflight_A-if00")
        b = self.tty("ttyACM1", "usb-Betaflight_B-if00")
        found = msp.find_port(self.by_id, self.dev, opener=Opener(fcs=[a, b], busy=[a]))
        self.assertEqual(os.path.realpath(found), b)


if __name__ == "__main__":
    unittest.main()
