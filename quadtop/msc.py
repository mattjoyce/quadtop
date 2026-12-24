"""Blackbox copy through Betaflight's USB mass-storage (MSC) mode.

Betaflight recommends this over MSP reads: it is much faster and presents
each flight as its own LOGnnnnn.BFL file on an emulated FAT drive.

Sequence: msp.reboot_to_msc() (which checks the FC is disarmed Betaflight
first), wait for a
USB block device, mount it with udisksctl (no root needed for plugdev),
copy the logs with checksums and unmount.

Betaflight does not leave mass-storage mode on eject. Its own source says
"to exit MSC mode simply disconnect the board, or push the button again"
(drivers/usb_msc_common.c), and on the Cardputer the hub keeps the quad
powered. So after a copy the user has to unplug and replug the quad.
Powering the drive off with udisksctl only removes it from the bus, which
then needs a replug too, so quadtop doesn't do it.
"""
import glob
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import time

from . import msp
from .blackbox import BlackboxError, commit, disk_errors, find_saved, log_target, sidecar

REBOOT_MSC_UTC = 3      # Betaflight rebootMode: MSC with UTC timestamps


def request_msc(t):
    """Ask the FC to reboot into mass storage. Returns once it has accepted.

    Betaflight replies with the mode and, for MSC, whether storage is
    working; it does not reboot when storage is unavailable.
    """
    try:
        reply = msp.reboot_to_msc(t, REBOOT_MSC_UTC)
    except msp.WriteRefused as e:
        raise BlackboxError(str(e))
    if reply is None:
        return  # the port vanished mid-reply: rebooting; the drive will tell
    if not reply or reply[0] != REBOOT_MSC_UTC:
        # Firmware that ignores the mode would do a plain reboot; don't wait
        # for a drive that won't come.
        raise BlackboxError("FC didn't confirm mass-storage mode")
    if len(reply) >= 2 and reply[1] == 0:
        raise BlackboxError("FC says its storage isn't ready for mass storage")


# SCSI vendor strings Betaflight's emulated drive reports ("BETAFLT
# Onboard Flash" for flash; SD-card builds report "STM").
AUTOMOUNT_WAIT = 10.0              # seconds to wait for a desktop automount
PART_GRACE = 3.0                   # seconds to wait for a partition after the disk
VENDOR_HINTS = ("betaflt", "betaflight", "betafpv", "stm")


def usb_disks(by_id="/dev/disk/by-id"):
    """by-id links of whole USB disks present now (partitions left out)."""
    return {p for p in glob.glob(os.path.join(by_id, "usb-*")) if "-part" not in os.path.basename(p)}


def find_block_device(before, timeout=20.0, by_id="/dev/disk/by-id", wait=None):
    """Wait for the FC's drive and return a /dev path to mount.

    Only a disk that appeared after the reboot request counts, so a thumb
    drive already on the hub is never touched. Among new disks, one whose
    name carries a Betaflight vendor string wins; a single new disk with an
    unexpected name is still accepted, since nothing else just arrived.

    The whole-disk link shows up before the partition table is read, so a
    disk with no partition yet gets PART_GRACE seconds before it is used
    whole (a drive formatted without a partition table).
    """
    wait = wait or time.sleep
    deadline = time.monotonic() + timeout
    bare = 0.0                     # time spent looking at a disk with no partition
    while time.monotonic() < deadline:
        new = sorted(usb_disks(by_id) - set(before))
        hinted = [p for p in new if any(h in os.path.basename(p).lower() for h in VENDOR_HINTS)]
        pick = hinted[0] if hinted else new[0] if len(new) == 1 else None
        if pick:
            parts = sorted(glob.glob(pick + "-part*"))
            if parts:
                return os.path.realpath(parts[0])
            if bare >= PART_GRACE:
                return os.path.realpath(pick)
            bare += 0.5
        wait(0.5)
    raise BlackboxError("no mass-storage drive appeared")


def _udisks(*args):
    """Run udisksctl; any failure, including a timeout, is a BlackboxError."""
    try:
        r = subprocess.run(["udisksctl", *args, "--no-user-interaction"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        raise BlackboxError(f"udisksctl {args[0]}: {e}"[:100])
    if r.returncode != 0:
        raise BlackboxError(f"udisksctl {args[0]}: {r.stderr.strip()[:80]}")
    return r.stdout


def mounted_at(dev, mounts="/proc/mounts"):
    """Where DEV is mounted already (a desktop automounter may beat us), or None."""
    real = os.path.realpath(dev)
    try:
        with open(mounts) as f:
            for line in f:
                src, target = line.split()[:2]
                if os.path.realpath(src) == real:
                    return target.replace("\\040", " ")
    except OSError:
        pass
    return None


def mount(dev, wait=None):
    """Mount DEV read-only, or reuse a mount someone else made.

    On the Cardputer the launcher runs outside the active seat session, so
    polkit refuses udisksctl mount, while gvfs in the seat session mounts
    the drive a few seconds after it appears. Whatever udisksctl says, a
    failure waits up to AUTOMOUNT_WAIT seconds for such a mount.
    """
    wait = wait or time.sleep
    existing = mounted_at(dev)
    if existing:
        return existing
    try:
        out = _udisks("mount", "-b", dev, "-o", "ro")
    except BlackboxError as e:
        waited = 0.0
        while waited <= AUTOMOUNT_WAIT:
            existing = mounted_at(dev)
            if existing:
                return existing
            wait(0.5)
            waited += 0.5
        if "NotAuthorized" in str(e):
            raise BlackboxError("not allowed to mount the drive and nothing automounted it")
        raise
    # "Mounted /dev/sda1 at /media/pi/BETAFLT"
    if " at " not in out:
        raise BlackboxError(f"unexpected udisksctl output: {out.strip()[:80]}")
    return out.strip().split(" at ", 1)[1].rstrip(".")


def eject(dev):
    """Unmount the drive so the quad can be unplugged safely.

    Best effort and never raises, so a failed unmount can't hide the error
    that made us eject. Returns what went wrong, or "". The quad stays in
    mass storage until it is unplugged (see the module docstring).
    """
    try:
        if mounted_at(dev):
            _udisks("unmount", "-b", dev)
    except (BlackboxError, OSError, subprocess.SubprocessError) as e:
        return str(e)
    return ""


def log_files(names):
    """The log files worth copying from a drive listing, sorted.

    Betaflight's flash drive holds btfl_001.bbl and up (one per flight),
    btfl_all.bbl (the whole flash again) and padding.txt (filler up to the
    drive size, hundreds of MiB). Only the per-flight files are taken, or
    btfl_all.bbl when it is alone. SD-card builds write LOG*.BFL.
    """
    logs = sorted(n for n in names if not n.startswith(".")
                  and n.upper().endswith((".BFL", ".BBL")))
    singles = [n for n in logs if n.lower() != "btfl_all.bbl"]
    return singles or logs


@disk_errors()
def copy_logs(mountpoint, static, progress=None, root=None, now=None, used=None, cancel=None):
    """Copy every log file off the drive that isn't already saved.

    A file this quad already has an intact copy of is skipped, so downloading
    twice without erasing doesn't store it twice. USED is how many bytes the
    flash holds: if the per-flight files don't add up to it, the whole-flash
    file is copied instead, and "complete" in the result says whether
    everything was covered. Returns a dict describing the result.
    """
    def size(names):
        return sum(os.path.getsize(os.path.join(mountpoint, n)) for n in names)
    names = os.listdir(mountpoint)
    files = log_files(names)
    if not files:
        raise BlackboxError("drive has no log files")
    if used and size(files) < used:
        files = [n for n in names if n.lower() == "btfl_all.bbl"] or files
    now = now or time.localtime()
    folder, stem = log_target(static, now, root)
    os.makedirs(folder, exist_ok=True)
    total = size(files)
    done, saved, skipped = 0, [], 0
    t0 = time.monotonic()
    for f in files:
        name = f"{stem}_{f}"
        dst = os.path.join(folder, name)
        sha = hashlib.sha256()
        try:
            with open(os.path.join(mountpoint, f), "rb") as fi, open(dst + ".part", "wb") as fo:
                while buf := fi.read(65536):
                    if cancel is not None and cancel.is_set():
                        raise BlackboxError("download cancelled")
                    fo.write(buf)
                    sha.update(buf)
                    done += len(buf)
                    if progress:
                        progress(done, total)
                if find_saved(static, sha.hexdigest(), root):
                    skipped += 1
                    continue
                # Recorded as it lands, so a copy cut short still dedups next time.
                commit(fo, dst, sha.hexdigest())
        finally:
            with contextlib.suppress(OSError):
                os.remove(dst + ".part")  # gone already if it was committed
        saved.append({"file": name, "bytes": os.path.getsize(dst), "sha256": sha.hexdigest()})
    n = len(saved)
    label = f"{n} new log file{'s' if n != 1 else ''}" + (f", {skipped} already saved" if skipped else "")
    info = sidecar(static, now, method="msc", files=saved, file=label, skipped=skipped,
                   bytes=sum(s["bytes"] for s in saved),
                   flights=sum(1 for s in saved if s["file"].upper().endswith((".BFL", ".BBL"))),
                   seconds=round(time.monotonic() - t0, 2), folder=folder,
                   complete=not used or done >= used)
    if saved:
        with open(os.path.join(folder, f"{stem}.json"), "w") as fj:
            json.dump(info, fj, indent=1)
    info["path"] = folder
    return info


def available():
    return shutil.which("udisksctl") is not None
