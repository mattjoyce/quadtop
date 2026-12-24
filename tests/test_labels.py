"""Labels say what they mean; context the FC already sent is on screen."""
import time
import unittest
from dataclasses import replace

from quadtop import model, ui
from quadtop.fake import FakeTransport


class Labels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = model.Poller(transport_factory=FakeTransport, port="fake")
        p.start()
        time.sleep(0.8)
        p.stop.set()
        cls.s = p.snapshot

    def text(self, s, page=0):
        return ui.render(s, ui.View(page=page), now=s.slow.t).text()

    def with_status(self, **kw):
        return replace(self.s, slow=replace(self.s.slow, status=dict(self.s.slow.status, **kw)))

    def test_usb_and_radio_losses_have_different_names(self):
        lost = replace(self.s, connected=False, error="x")
        self.assertIn("NO USB", ui.render(lost, ui.View(), now=self.s.slow.t).text().splitlines()[0])
        fs = self.with_status(arming_blockers=["RX_FAILSAFE"])
        self.assertIn("FAILSAFE", self.text(fs).splitlines()[2])

    def test_rssi_without_source_is_na_not_zero(self):
        s = replace(self.s, slow=replace(self.s.slow, analog=dict(self.s.slow.analog, rssi=0)))
        row = self.text(s).splitlines()[2]
        self.assertIn("n/a", row)
        self.assertNotIn("0%", row)

    def test_aux_beyond_four_shown(self):
        ranges = self.s.static.ranges + ({"mode": "BLACKBOX", "aux": 5, "lo": 1700, "hi": 2100},)
        s = replace(self.s, static=replace(self.s.static, ranges=ranges))
        self.assertIn("AUX6", self.text(s, ui.PAGES.index("Sticks")))

    def test_aux_bar_shades_range(self):
        self.assertEqual(ui.aux_bar(1000, [{"lo": 1700, "hi": 2100}], 10), "·······░░░")

    def test_battery_follows_fc_state(self):
        bat = dict(self.s.slow.battery, state="CRITICAL")
        s = replace(self.s, slow=replace(self.s.slow, battery=bat))
        c = ui.render(s, ui.View(), now=s.slow.t)
        styles = {st for ch, st in c.cells[0] if ch.strip()}
        self.assertIn("hdrbad", styles)
        self.assertEqual(ui.battery_text(s)[1], "bad")


if __name__ == "__main__":
    unittest.main()
