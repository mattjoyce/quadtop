"""'Why won't it arm' must be answerable in full somewhere on screen."""
import time
import unittest
from dataclasses import replace

from quadtop import model, ui
from quadtop.fake import FakeTransport

SIX = ["RX_FAILSAFE", "THROTTLE", "ANGLE", "CALIBRATING", "BOOT_GRACE", "ACC_CAL", "ARM_SWITCH"]


class Blockers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = model.Poller(transport_factory=FakeTransport, port="fake")
        p.start()
        time.sleep(0.8)
        p.stop.set()
        s = p.snapshot
        cls.s = replace(s, slow=replace(s.slow, status=dict(s.slow.status, arming_blockers=SIX)))

    def render(self, page, scroll=0):
        return ui.render(self.s, ui.View(page=page, scroll=scroll), now=self.s.slow.t).text()

    def test_footer_marks_what_it_clips(self):
        foot = self.render(0).splitlines()[-1]
        self.assertRegex(foot, r"\+\d")
        shown = [w for w in foot.split() if w.strip("!") in SIX]
        hidden = int(foot.split("+")[1].split()[0])
        self.assertEqual(len(shown) + hidden, 6)  # ARM_SWITCH is on the ARMSW row

    def test_info_lists_every_blocker(self):
        info = ui.PAGES.index("Info")
        text = "\n".join(self.render(info, scroll) for scroll in range(0, 30))
        for b in SIX:
            self.assertIn(b, text)

    def test_overview_why_row(self):
        row = self.render(0).splitlines()[3]
        self.assertTrue(row.startswith("WHY"))
        self.assertIn("RX_FAILSAFE", row)

    def test_fit_words(self):
        self.assertEqual(ui.fit_words(["AAAA", "BBBB", "CCCC"], 20), "AAAA BBBB CCCC")
        self.assertEqual(ui.fit_words(["AAAA", "BBBB", "CCCC"], 12), "AAAA BBBB +1")
        self.assertEqual(ui.fit_words(["AAAA", "BBBB", "CCCC"], 11), "AAAA +2")
        self.assertEqual(ui.wrap_words(["AAAA", "BBBB", "CCCC"], 9), ["AAAA BBBB", "CCCC"])


if __name__ == "__main__":
    unittest.main()
