"""The erase prompt tells the truth: which quad, and whether its logs are saved."""
import os
import tempfile
import time
import unittest
from dataclasses import replace
from unittest import mock

from quadtop import blackbox, main, model, msc, msp, ui
from quadtop.fake import FakeTransport

LOGS = ui.PAGES.index("Logs")


def wait_for(pred, timeout=6.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


class Stub:
    """A poller for key tests: records the jobs it is asked for."""
    use_msc = True

    def __init__(self):
        self.snapshot = model.Snapshot(
            connected=True, conn=1, static=model.Static(craft="A", uid="aa", loaded_at=1.0),
            slow=model.Slow(flash={"supported": True, "used": 100, "total": 200}, t=1.0))
        self.jobs = []

    def start_job(self, kind, conn):
        self.jobs.append((kind, conn))


class Keys(unittest.TestCase):
    def setUp(self):
        self.p, self.v = Stub(), ui.View(page=LOGS)

    def press(self, keys):
        for k in keys:
            main.handle_key(k, self.v, self.p)

    def test_erase_needs_yes_typed(self):
        self.press("eye")
        self.assertEqual(self.p.jobs, [])
        self.press("s")
        self.assertEqual(self.p.jobs, [("erase", 1)])

    def test_wrong_key_cancels(self):
        self.press("eyxs")
        self.assertIsNone(self.v.confirm)
        self.assertEqual(self.p.jobs, [])

    def test_every_mass_storage_download_asks(self):
        self.press("d")
        self.assertEqual(self.p.jobs, [])
        self.press("d")
        self.press("d")
        self.assertEqual(len(self.p.jobs), 1)

    def test_prompt_unpauses(self):
        for key in "ed":
            self.v = ui.View(page=LOGS, paused=True)
            self.press(key)
            self.assertFalse(self.v.paused, key)

    def test_another_quad_cancels_the_prompts(self):
        for keys in ("eye", "d"):
            self.p, self.v = Stub(), ui.View(page=LOGS)
            self.press(keys)
            self.p.snapshot = replace(self.p.snapshot, conn=2)
            self.press("s" if keys == "eye" else "d")
            self.assertEqual(self.p.jobs, [])


class Saved(unittest.TestCase):
    def prompt(self, last, uid="aa"):
        s = replace(Stub().snapshot, last_download=last)
        s = replace(s, static=replace(s.static, uid=uid))
        return ui.render(s, ui.View(page=LOGS, confirm="", conn=1), now=1.0).text()

    def test_only_the_same_quad_counts_as_saved(self):
        rec = {"flash_used": 100, "quad": "aa"}
        self.assertNotIn("NOT SAVED", self.prompt(rec))
        self.assertIn("NOT SAVED", self.prompt(rec, uid="bb"))
        self.assertIn("NOT SAVED", self.prompt({"flash_used": 100, "quad": ""}, uid=""))

    def test_erase_forgets_the_download(self):
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.dict(os.environ, {"QUADTOP_LOG_DIR": root}):
            p = model.Poller(transport_factory=FakeTransport, port="fake", use_msc=False)
            p.start()
            self.addCleanup(p.stop.set)
            self.assertTrue(wait_for(lambda: p.snapshot.slow.t))
            p.start_job("download", p.snapshot.conn)
            self.assertTrue(wait_for(lambda: p.snapshot.last_download))
            self.assertIn("flash_used", p.snapshot.last_download)
            p.start_job("erase", p.snapshot.conn)
            self.assertTrue(wait_for(lambda: p.snapshot.job.kind == "erase"))
            self.assertNotIn("flash_used", p.snapshot.last_download)


class OnDisk(unittest.TestCase):
    def setUp(self):
        self.root, self.mnt = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.static = model.Static(craft="A", uid="aa")
        self.drive("btfl_001.bbl", b"H Product:Blackbox\n" + bytes(1000))

    def drive(self, name, data):
        with open(os.path.join(self.mnt, name), "wb") as f:
            f.write(data)

    def saved(self):
        return [os.path.join(d, f) for d, _, fs in os.walk(self.root) for f in fs if f.endswith(".bbl")]

    def later(self):
        return time.localtime(time.time() + 60)

    def test_missing_or_damaged_copy_is_saved_again(self):
        for damage in (os.remove, lambda p: open(p, "wb").close()):
            msc.copy_logs(self.mnt, self.static, root=self.root)
            for p in self.saved():
                damage(p)
            got = msc.copy_logs(self.mnt, self.static, root=self.root, now=self.later())
            self.assertEqual(len(got["files"]), 1)
            for d, _, fs in os.walk(self.root):
                for f in fs:
                    os.remove(os.path.join(d, f))

    def test_msp_damaged_copy_is_saved_again(self):
        t = FakeTransport()
        first = blackbox.download(t, self.static, root=self.root)
        open(first["path"], "wb").close()
        again = blackbox.download(t, self.static, root=self.root, now=self.later())
        self.assertEqual(os.path.getsize(again["path"]), len(t.flash))

    def test_whole_flash_file_used_when_flights_are_missing(self):
        self.drive("btfl_all.bbl", b"x" * 5000)
        got = msc.copy_logs(self.mnt, self.static, root=self.root, used=5000)
        self.assertEqual(got["bytes"], 5000)
        self.assertTrue(got["complete"])

    def test_short_drive_is_incomplete(self):
        self.assertFalse(msc.copy_logs(self.mnt, self.static, root=self.root, used=5000)["complete"])

    def test_cancel_stops_a_drive_copy(self):
        ev = mock.Mock(is_set=lambda: True)
        with self.assertRaises(blackbox.BlackboxError):
            msc.copy_logs(self.mnt, self.static, root=self.root, cancel=ev)
        self.assertEqual(self.saved(), [])

    def test_disk_error_is_not_a_link_error(self):
        with mock.patch.object(blackbox.os, "makedirs", side_effect=OSError(28, "No space left on device")):
            with self.assertRaisesRegex(blackbox.BlackboxError, "No space"):
                blackbox.download(FakeTransport(), self.static, root=self.root)


class Transport(unittest.TestCase):
    def test_not_a_tty_is_an_oserror(self):
        with tempfile.NamedTemporaryFile() as f, self.assertRaises(OSError):
            msp.SerialTransport(f.name)

    def test_blocked_write_times_out(self):
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        os.set_blocking(w, False)
        try:
            while True:
                os.write(w, bytes(65536))
        except BlockingIOError:
            pass
        t = msp.SerialTransport.__new__(msp.SerialTransport)
        t.fd, t.timeout, t.parser = w, 0.1, msp.Parser()
        self.addCleanup(t.close)
        with self.assertRaises(msp.NoReply):
            t.request(msp.STATUS)

    def test_silent_reboot_is_unconfirmed(self):
        class Silent(FakeTransport):
            def request(self, cmd, payload=b"", *, timeout=None, _write=False):
                if cmd == msp.REBOOT:
                    raise msp.NoReply("no reply")
                return super().request(cmd, payload, timeout=timeout, _write=_write)
        self.assertIsNone(msp.reboot_to_msc(Silent()))

    def test_short_flash_summary_is_not_empty_flash(self):
        t = mock.Mock(request=lambda *a, **k: b"\x03\x00\x08\x00\x00")
        with self.assertRaises(msp.MspError):
            blackbox.summary(t)


if __name__ == "__main__":
    unittest.main()
