"""Mass-storage handoff: only the FC's own new drive is ever touched."""
import os
import tempfile
import unittest
from unittest import mock

from quadtop import blackbox, msc


class Drives(unittest.TestCase):
    def setUp(self):
        self.by_id = tempfile.mkdtemp()
        self.dev = tempfile.mkdtemp()

    def disk(self, name, part=True):
        target = os.path.join(self.dev, name.replace("/", "_"))
        open(target, "w").close()
        os.symlink(target, os.path.join(self.by_id, name))
        if part:
            open(target + "1", "w").close()
            os.symlink(target + "1", os.path.join(self.by_id, name + "-part1"))
        return target

    def find(self, before, timeout=0.3):
        return msc.find_block_device(before, timeout=timeout, by_id=self.by_id, wait=lambda s: None)

    def test_ignores_thumb_drive_already_present(self):
        self.disk("usb-SanDisk_Cruzer_Flash_4C53-0:0")
        before = msc.usb_disks(self.by_id)
        with self.assertRaises(blackbox.BlackboxError):
            self.find(before)

    def test_picks_new_betaflight_drive_partition(self):
        self.disk("usb-SanDisk_Cruzer_Flash_4C53-0:0")
        before = msc.usb_disks(self.by_id)
        fc = self.disk("usb-BETAFLT_Onboard_Flash_00000000-0:0")
        self.disk("usb-Generic_Flash_Disk_99-0:0")  # a stick plugged in at the same moment
        self.assertEqual(self.find(before), fc + "1")

    def test_waits_for_partition_that_appears_after_the_disk(self):
        # Seen on the Air75 II: the whole-disk link came ~70 ms before -part1.
        before = msc.usb_disks(self.by_id)
        fc = self.disk("usb-BETAFLT_Onboard_Flash_00000000-0:0", part=False)
        calls = []

        def wait(s):
            calls.append(s)
            if len(calls) == 2:
                open(fc + "1", "w").close()
                os.symlink(fc + "1", os.path.join(self.by_id, os.path.basename(fc) + "-part1"))
        got = msc.find_block_device(before, timeout=5, by_id=self.by_id, wait=wait)
        self.assertEqual(got, fc + "1")

    def test_single_new_disk_with_unknown_name_is_accepted(self):
        before = msc.usb_disks(self.by_id)
        fc = self.disk("usb-Vendor_Odd_Name_1-0:0", part=False)
        self.assertEqual(self.find(before), fc)

    def test_two_unknown_new_disks_are_ambiguous(self):
        before = msc.usb_disks(self.by_id)
        self.disk("usb-Odd_A-0:0")
        self.disk("usb-Odd_B-0:0")
        with self.assertRaises(blackbox.BlackboxError):
            self.find(before)

    def test_eject_never_raises(self):
        with mock.patch.object(msc, "mounted_at", return_value="/media/x"), \
                mock.patch.object(msc, "_udisks", side_effect=blackbox.BlackboxError("unmount: busy")):
            self.assertIn("busy", msc.eject("/dev/sda1"))

    def test_mount_reuses_an_automount(self):
        dev = self.disk("usb-BETAFLT_Onboard_Flash_1-0:0", part=False)
        mounts = os.path.join(self.dev, "mounts")
        with open(mounts, "w") as f:
            f.write(f"{dev} /media/pi/BETAFLT\\040DRIVE vfat ro 0 0\n")
        self.assertEqual(msc.mounted_at(dev, mounts), "/media/pi/BETAFLT DRIVE")
        with mock.patch.object(msc, "mounted_at", return_value="/media/auto"), \
                mock.patch.object(msc, "_udisks") as ud:
            self.assertEqual(msc.mount(dev), "/media/auto")
            ud.assert_not_called()


    def test_refused_mount_waits_for_the_desktop_automount(self):
        # On the Cardputer the launcher's session can't mount (polkit says
        # NotAuthorizedCanObtain); gvfs in the seat session mounts it ~4 s later.
        seen = iter([None, None, None, None, "/media/pi/BETAFLT"])
        refused = blackbox.BlackboxError("udisksctl mount: GDBus.Error:"
                                         "org.freedesktop.UDisks2.Error.NotAuthorizedCanObtain")
        with mock.patch.object(msc, "mounted_at", side_effect=lambda d: next(seen)), \
                mock.patch.object(msc, "_udisks", side_effect=refused):
            self.assertEqual(msc.mount("/dev/sda1", wait=lambda s: None), "/media/pi/BETAFLT")

    def test_refused_mount_with_no_automount_says_so(self):
        refused = blackbox.BlackboxError("udisksctl mount: NotAuthorizedCanObtain")
        with mock.patch.object(msc, "mounted_at", return_value=None), \
                mock.patch.object(msc, "_udisks", side_effect=refused):
            with self.assertRaises(blackbox.BlackboxError) as cm:
                msc.mount("/dev/sda1", wait=lambda s: None)
        self.assertIn("not allowed to mount", str(cm.exception))


class Reboot(unittest.TestCase):
    def test_port_vanishing_mid_reply_counts_as_rebooting(self):
        """On the Air75 II the VCP disappears before the REBOOT reply is read."""
        from quadtop import msp
        from quadtop.fake import FakeTransport

        class Vanishes(FakeTransport):
            def request(self, cmd, payload=b"", *, timeout=None, _write=False):
                if cmd == msp.REBOOT:
                    msp._encode_write(cmd, payload)
                    raise OSError("device closed")
                return super().request(cmd, payload, timeout=timeout, _write=_write)

        self.assertIsNone(msp.reboot_to_msc(Vanishes()))
        msc.request_msc(Vanishes())  # no exception: wait for the drive instead


if __name__ == "__main__":
    unittest.main()
