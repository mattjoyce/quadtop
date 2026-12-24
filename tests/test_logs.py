"""One idea of where logs go, no duplicate copies, and an honest NOT SAVED."""
import os
import tempfile
import time
import unittest
from dataclasses import replace
from unittest import mock

from quadtop import blackbox, model, msc, ui
from quadtop.fake import FakeTransport


class Logs(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.mnt = tempfile.mkdtemp()
        for i in (1, 2):
            with open(os.path.join(self.mnt, f"LOG0000{i}.BFL"), "wb") as f:
                f.write(bytes([i]) * 5000)
        # No craft name set: the default on many builds.
        self.static = model.Static(craft="", board={"board_name": "MATEKF405"})

    def test_ui_shows_the_folder_downloads_use(self):
        info = blackbox.download(FakeTransport(), self.static, root=self.root)
        s = model.Snapshot(static=self.static)
        with mock.patch.dict(os.environ, {"QUADTOP_LOG_DIR": self.root}):
            shown = ui.log_dir_display(s)
        self.assertTrue(info["path"].startswith(os.path.join(self.root, "matekf405")))
        self.assertTrue(shown.endswith("/matekf405/"))

    def test_msc_copy_skips_logs_already_saved(self):
        first = msc.copy_logs(self.mnt, self.static, root=self.root)
        self.assertEqual(len(first["files"]), 2)
        with open(os.path.join(self.mnt, "LOG00003.BFL"), "wb") as f:
            f.write(b"\x03" * 5000)
        later = time.localtime(time.time() + 60)
        second = msc.copy_logs(self.mnt, self.static, root=self.root, now=later)
        self.assertEqual([f["file"].split("_")[-1] for f in second["files"]], ["LOG00003.BFL"])
        self.assertEqual(second["skipped"], 2)
        self.assertIn("2 already saved", second["file"])

    def betaflight_drive(self, singles=True):
        """The drive Betaflight emulates over its SPI flash (seen on the Air75 II)."""
        mnt = tempfile.mkdtemp()
        logs = [bytes([i]) * 3000 for i in (1, 2)]
        if singles:
            for i, data in enumerate(logs, 1):
                with open(os.path.join(mnt, f"btfl_{i:03}.bbl"), "wb") as f:
                    f.write(data)
        with open(os.path.join(mnt, "btfl_all.bbl"), "wb") as f:
            f.write(b"".join(logs))
        with open(os.path.join(mnt, "padding.txt"), "wb") as f:
            f.write(b"\xff" * 9000)
        return mnt

    def test_betaflight_drive_copies_each_flight_not_padding_or_all(self):
        got = msc.copy_logs(self.betaflight_drive(), self.static, root=self.root)
        names = sorted(f["file"].split("_", 2)[-1] for f in got["files"])
        self.assertEqual(names, ["btfl_001.bbl", "btfl_002.bbl"])
        self.assertEqual(got["bytes"], 6000)

    def test_drive_with_only_the_combined_log_copies_it(self):
        got = msc.copy_logs(self.betaflight_drive(singles=False), self.static, root=self.root)
        self.assertEqual([f["file"].split("_", 2)[-1] for f in got["files"]], ["btfl_all.bbl"])

    def test_copy_that_dies_still_records_what_it_saved(self):
        real = os.replace
        calls = []

        def replace_then_die(a, b):
            calls.append(a)
            if len(calls) == 2:
                raise KeyboardInterrupt
            real(a, b)
        with mock.patch("quadtop.msc.os.replace", replace_then_die):
            with self.assertRaises(KeyboardInterrupt):
                msc.copy_logs(self.mnt, self.static, root=self.root)
        again = msc.copy_logs(self.mnt, self.static, root=self.root,
                              now=time.localtime(time.time() + 60))
        self.assertEqual(again["skipped"], 1)
        self.assertEqual(len(again["files"]), 1)

    def test_msp_download_of_the_same_flash_is_not_stored_twice(self):
        first = blackbox.download(FakeTransport(), self.static, root=self.root)
        later = time.localtime(time.time() + 60)
        second = blackbox.download(FakeTransport(), self.static, root=self.root, now=later)
        self.assertTrue(second["already_saved"])
        self.assertEqual(second["path"], first["path"])
        bbls = [n for n in os.listdir(os.path.dirname(first["path"])) if n.endswith(".bbl")]
        self.assertEqual(len(bbls), 1)

    def test_not_saved_compares_flash_used(self):
        p = model.Poller(transport_factory=FakeTransport, port="fake")
        p.start()
        time.sleep(0.8)
        p.stop.set()
        s = p.snapshot
        used = s.slow.flash["used"]
        v = ui.View(page=ui.PAGES.index("Logs"), confirm="")
        for last, warns in (({}, True), ({"flash_used": used, "quad": s.static.uid}, False),
                            ({"flash_used": used - 1, "quad": s.static.uid}, True)):
            text = ui.render(replace(s, last_download=last), v, now=s.slow.t).text()
            self.assertEqual("NOT SAVED" in text, warns, last)


    def test_msc_download_asks_for_a_replug_that_fits(self):
        """After MSC the quad stays a drive: every page says replug, in 45 columns."""
        for i in (1, 2):  # together, as much as the fake flash holds
            with open(os.path.join(self.mnt, f"LOG0000{i}.BFL"), "wb") as f:
                f.write(bytes([i]) * 160000)
        p = model.Poller(transport_factory=FakeTransport, use_msc=True)
        p.daemon = True
        with mock.patch.object(model.msp, "find_port", lambda: None if p.replug else "fake"), \
                mock.patch.object(msc, "available", return_value=True), \
                mock.patch.object(msc, "usb_disks", return_value=set()), \
                mock.patch.object(msc, "request_msc"), \
                mock.patch.object(msc, "find_block_device", return_value="/dev/sdz1"), \
                mock.patch.object(msc, "mount", return_value=self.mnt), \
                mock.patch.object(msc, "eject"), \
                mock.patch.dict(os.environ, {"QUADTOP_LOG_DIR": self.root}):
            p.start()
            self.addCleanup(p.stop.set)
            deadline = time.monotonic() + 5
            while not p.snapshot.static.loaded_at and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(p.start_job("download"))
            while p.snapshot.error != model.REPLUG and time.monotonic() < deadline:
                time.sleep(0.05)
        s = p.snapshot
        self.assertEqual(s.job.state, "done", s.job.message)
        self.assertEqual(s.error, model.REPLUG)
        self.assertTrue(s.last_download.get("replug"))
        for page in range(len(ui.PAGES)):
            lines = ui.render(s, ui.View(page=page), now=time.monotonic() + 75).text().splitlines()
            self.assertTrue(all(len(line) <= 45 for line in lines), lines)
            self.assertIn("replug the quad", lines[-1])
        text = ui.render(s, ui.View(page=ui.PAGES.index("Logs"))).text()
        self.assertEqual(text.count("2 new log files"), 1, text)


if __name__ == "__main__":
    unittest.main()
