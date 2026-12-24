"""Old data must never look live: paused, stale, busy and lost states."""
import time
import unittest
from dataclasses import replace

from quadtop import model, ui
from quadtop.fake import FakeTransport


def live_snapshot():
    p = model.Poller(transport_factory=FakeTransport, port="fake")
    p.start()
    time.sleep(0.8)
    p.stop.set()
    return p.snapshot


def body_styles(c):
    return {st for row in c.cells[1:-1] for ch, st in row if ch.strip()}


class Freshness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = live_snapshot()

    def test_live_is_coloured_and_says_live(self):
        c = ui.render(self.s, ui.View(page=0), now=self.s.slow.t + 0.1)
        self.assertTrue(c.text().endswith("live"))
        self.assertNotEqual(body_styles(c), {"dim"})

    def test_paused_says_paused_and_dims(self):
        c = ui.render(self.s, ui.View(page=0, paused=True), now=self.s.slow.t)
        self.assertIn("PAUSED", c.text())
        self.assertNotIn("live", c.text().splitlines()[-1])
        self.assertEqual(body_styles(c), {"dim"})

    def test_stale_dims_and_hides_arm_state(self):
        c = ui.render(self.s, ui.View(page=0), now=self.s.slow.t + 5)
        lines = c.text().splitlines()
        self.assertIn("stale 5s", lines[-1])
        self.assertIn("arm ?", lines[0])
        self.assertEqual(body_styles(c), {"dim"})

    def test_busy_dims_live_pages_but_not_logs(self):
        s = replace(self.s, job=model.Job(kind="erase", state="running"))
        c = ui.render(s, ui.View(page=0), now=s.slow.t + 3)
        self.assertIn("busy 3s", c.text().splitlines()[-1])
        self.assertEqual(body_styles(c), {"dim"})
        logs = ui.render(s, ui.View(page=ui.PAGES.index("Logs")), now=s.slow.t + 3)
        self.assertNotEqual(body_styles(logs), {"dim"})

    def test_lost_keeps_last_values_dimmed(self):
        s = replace(self.s, connected=False, error="no flight controller on USB")
        c = ui.render(s, ui.View(page=0), now=s.slow.t + 12)
        self.assertIn("BATT", c.text())
        self.assertIn("lost 12s", c.text().splitlines()[-1])
        self.assertEqual(body_styles(c), {"dim"})

    def test_history_ignores_points_after_view_time(self):
        h = model.History()
        for i in range(10):
            h.add("vbat", 100.0 + i, 4.0 + i)
        b = h.buckets("vbat", 104.0, 10, 10)
        self.assertLessEqual(max(x for x in b if x is not None), 8.0)  # nothing from t > 104
        self.assertEqual(h.last("vbat", 104.0), 8.0)
        self.assertEqual(h.last("vbat"), 13.0)


if __name__ == "__main__":
    unittest.main()
