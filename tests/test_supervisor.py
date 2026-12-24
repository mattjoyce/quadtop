"""The poller survives whatever ends a connection, and never strands a job."""
import os
import tempfile
import time
import unittest
from unittest import mock

from quadtop import model, msc, msp
from quadtop.fake import FakeTransport


def wait_for(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


class MscFake(FakeTransport):
    """Accepts the reboot into mass storage, like Betaflight with flash."""

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if cmd == msp.REBOOT:
            msp._encode_write(cmd, payload)
            return bytes([payload[0], 1])
        return super().request(cmd, payload, timeout=timeout, _write=_write)


class Surprise(FakeTransport):
    """Something nobody planned for, e.g. a bug in a decoder."""

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if cmd == msp.ATTITUDE:
            raise ValueError("surprise")
        return super().request(cmd, payload, timeout=timeout, _write=_write)


class DropsDuringErase(FakeTransport):
    """The link drops once an erase is under way, then works again."""
    dropped = False

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        if cmd == msp.DATAFLASH_SUMMARY and self.erase_started and not DropsDuringErase.dropped:
            DropsDuringErase.dropped = True
            raise OSError("device closed")
        return super().request(cmd, payload, timeout=timeout, _write=_write)


class Supervisor(unittest.TestCase):
    def run_poller(self, factory, **kw):
        p = model.Poller(transport_factory=factory, port="fake", **kw)
        p.start()
        self.addCleanup(p.stop.set)
        self.assertTrue(wait_for(lambda: p.snapshot.static.loaded_at), p.snapshot.error)
        return p

    def test_mass_storage_download_then_reconnect(self):
        mnt = tempfile.mkdtemp()
        root = tempfile.mkdtemp()
        with open(os.path.join(mnt, "LOG00001.BFL"), "wb") as f:
            f.write(b"H Product:Blackbox\n" + bytes(400000))
        with mock.patch.object(msc, "available", return_value=True), \
                mock.patch.object(msc, "find_block_device", return_value="/dev/fake1"), \
                mock.patch.object(msc, "mount", return_value=mnt), \
                mock.patch.object(msc, "eject"), \
                mock.patch.dict(os.environ, {"QUADTOP_LOG_DIR": root}):
            p = self.run_poller(MscFake)
            first = p.snapshot.static.loaded_at
            p.start_job("download")
            self.assertTrue(wait_for(lambda: p.snapshot.job.state == "done"), p.snapshot.job)
            # the connection ends on purpose and a fresh one loads again
            self.assertTrue(wait_for(lambda: p.snapshot.static.loaded_at > first, 8.0),
                            p.snapshot.error)
        self.assertTrue(p.is_alive())
        self.assertEqual(p.snapshot.job.result["method"], "msc")

    def test_unexpected_exception_does_not_kill_poller(self):
        p = model.Poller(transport_factory=Surprise, port="fake")
        p.start()
        self.addCleanup(p.stop.set)
        self.assertTrue(wait_for(lambda: "ValueError" in p.snapshot.error), p.snapshot.error)
        time.sleep(0.5)
        self.assertTrue(p.is_alive())

    def test_link_drop_mid_erase_fails_job_and_frees_queue(self):
        DropsDuringErase.dropped = False
        p = self.run_poller(DropsDuringErase)
        p.start_job("erase")
        self.assertTrue(wait_for(lambda: p.snapshot.job.state == "failed"), p.snapshot.job)
        self.assertIn("may or may not", p.snapshot.job.message)
        self.assertIsNone(p.pending)
        self.assertTrue(wait_for(lambda: p.snapshot.connected and p.snapshot.static.loaded_at))
        self.assertTrue(p.start_job("download"))
        self.assertEqual(p.pending[0], "download")

    def test_jobs_refused_while_disconnected(self):
        p = model.Poller(transport_factory=FakeTransport, port="fake")
        self.assertFalse(p.start_job("erase"))  # never connected
        self.assertIsNone(p.pending)

    def test_job_for_an_earlier_connection_is_dropped(self):
        p = self.run_poller(FakeTransport)
        p.pending = ("erase", p._conn - 1)  # queued on a quad that has gone
        time.sleep(0.5)
        self.assertIsNone(p.pending)
        self.assertEqual(p.snapshot.job.state, "idle")


if __name__ == "__main__":
    unittest.main()
