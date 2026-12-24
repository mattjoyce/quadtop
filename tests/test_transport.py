"""TCP transport (for Betaflight SITL) against a tiny local MSP responder."""
import socket
import threading
import unittest

from quadtop import capture, msp


def serve_once(sock, replies):
    """Answer v1 requests with canned payloads, or an error frame if unknown."""
    conn, _ = sock.accept()
    with conn:
        while True:
            data = conn.recv(256)
            if not data:
                return
            for cmd in _v1_cmds(data):
                payload = replies.get(cmd)
                flag = b">" if payload is not None else b"!"
                payload = payload or b""
                body = bytes([len(payload), cmd]) + payload
                chk = 0
                for b in body:
                    chk ^= b
                conn.sendall(b"$M" + flag + body + bytes([chk]))


def _v1_cmds(data):
    i = 0
    while True:
        i = data.find(b"$M<", i)
        if i < 0 or i + 5 > len(data):
            return
        yield data[i + 4]
        i += 6 + data[i + 3]


class Tcp(unittest.TestCase):
    def setUp(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]

    def tearDown(self):
        self.sock.close()

    def start(self, replies):
        threading.Thread(target=serve_once, args=(self.sock, replies), daemon=True).start()
        return msp.open_transport(f"tcp:127.0.0.1:{self.port}")

    def test_request_and_reject(self):
        t = self.start({msp.API_VERSION: b"\x00\x01\x2e", msp.FC_VARIANT: b"BTFL"})
        try:
            self.assertEqual(t.request(msp.API_VERSION), b"\x00\x01\x2e")
            self.assertEqual(t.request(msp.FC_VARIANT), b"BTFL")
            with self.assertRaises(msp.MspError):
                t.request(msp.NAME)
        finally:
            t.close()
        with self.assertRaises(OSError):
            t.request(msp.API_VERSION)

    def test_capture_records_rejections_as_null(self):
        t = self.start({msp.API_VERSION: b"\x00\x01\x2e"})
        try:
            rec = capture.capture(t)
        finally:
            t.close()
        self.assertEqual(rec["replies"]["api_version"], "00012e")
        self.assertIsNone(rec["replies"]["fc_variant"])
        self.assertIn("fc_variant", rec["errors"])


if __name__ == "__main__":
    unittest.main()
