"""Layout tests: every page renders inside 45x10 for live, fake and empty data."""
import os
import time
import unittest

from quadtop import model, ui
from quadtop.fake import FakeTransport, all_fixtures


class Pages(unittest.TestCase):
    def test_disconnected_fits(self):
        s = model.Snapshot(history=model.History(), error="no flight controller on USB")
        for p in range(len(ui.PAGES)):
            c = ui.render(s, ui.View(page=p))
            self.assertEqual(len(c.text().splitlines()), 10)
            self.assertIn("no flight controller", c.text())

    def test_every_fixture_connects_and_fits(self):
        """Each recorded firmware loads, polls live data and renders in 45x10."""
        for path in all_fixtures():
            with self.subTest(fixture=os.path.basename(path)):
                poller = model.Poller(transport_factory=lambda port, path=path: FakeTransport(port, fixture=path),
                                      port="fake")
                poller.start()
                time.sleep(1.0)
                poller.stop.set()
                s = poller.snapshot
                self.assertTrue(s.connected, s.error)
                self.assertGreater(s.static.loaded_at, 0, s.error)
                self.assertTrue(s.fast.rc, "no live RC data")
                for p in range(len(ui.PAGES)):
                    lines = ui.render(s, ui.View(page=p)).text().splitlines()
                    self.assertLessEqual(len(lines), 10)
                    self.assertTrue(all(len(line) <= 45 for line in lines))

    def test_non_betaflight_shows_unsupported(self):
        import json
        import tempfile
        from quadtop.fake import FIXTURE
        rec = json.load(open(FIXTURE))
        rec["replies"]["fc_variant"] = b"INAV".hex()
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(rec, f)
        try:
            poller = model.Poller(transport_factory=lambda port: FakeTransport(port, fixture=f.name),
                                  port="fake")
            poller.start()
            time.sleep(0.5)
            poller.stop.set()
            s = poller.snapshot
            self.assertFalse(s.connected)
            self.assertIn("unsupported firmware: INAV", ui.render(s, ui.View(page=0)).text())
        finally:
            os.unlink(f.name)

    def test_fake_quad_shows_arm_mode(self):
        poller = model.Poller(transport_factory=FakeTransport, port="fake")
        poller.start()
        time.sleep(1.0)
        poller.stop.set()
        self.assertIn("ARM", ui.render(poller.snapshot, ui.View(page=1)).text())

    def test_held_values_not_flagged_near(self):
        from dataclasses import replace
        poller = model.Poller(transport_factory=FakeTransport, port="fake")
        poller.start()
        time.sleep(0.8)
        poller.stop.set()
        s = poller.snapshot
        st = dict(s.slow.status, arming_blockers=["RX_FAILSAFE"])
        s = replace(s, slow=replace(s.slow, status=st),
                    fast=replace(s.fast, rc=(1500, 1500, 1500, 885, 1675, 1500, 1500, 1500)))
        text = ui.render(s, ui.View(page=0)).text()
        self.assertIn("held, no RX", text)
        self.assertNotIn("NEAR", text)

    def test_spark_flat_and_gaps(self):
        self.assertEqual(ui.spark([1.0, 1.0, None]), "▄▄ ")
        self.assertEqual(ui.spark([0, 100], 0, 100), "▁█")


if __name__ == "__main__":
    unittest.main()
