"""Blackbox flash download and erase.

download() reads the used part of the flight controller's onboard flash with
read-only MSP_DATAFLASH_READ and saves it as a .bbl that Betaflight Blackbox
Explorer opens (several flights in one file is normal). Beside it go a JSON
sidecar and a SHA256SUMS line.

erase() starts a flash erase through msp.erase_flash(), which refuses unless
the FC proves it is disarmed Betaflight, and then waits for the flash to
report ready and empty. The other write, the reboot into mass storage, is in
msc.py; both frames are built only in msp.py.

Logs go to $QUADTOP_LOG_DIR, else ~/blackbox, as <craft>/<YYYY-MM-DD>/.
"""
import contextlib
import hashlib
import json
import os
import re
import struct
import time

from . import decode, msp

CHUNK = 4096          # requested per read; the FC clamps to its buffer
LOG_MARKER = b"H Product:Blackbox flight data recorder"


class BlackboxError(Exception):
    pass


def log_root():
    return os.path.expanduser(os.environ.get("QUADTOP_LOG_DIR") or "~/blackbox")


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "quad"


def craft_slug(static):
    """Folder and file name for this quad: craft name, else board name."""
    name = static.craft if static.craft not in ("", "?") else static.board.get("board_name")
    return slug(name or "quad")


def log_target(static, now, root=None):
    """(folder, stem) for a download made at `now` (a time.struct_time)."""
    craft = craft_slug(static)
    folder = os.path.join(root or log_root(), craft, time.strftime("%Y-%m-%d", now))
    return folder, f"{craft}_{time.strftime('%Y%m%d-%H%M%S', now)}"


def sidecar(static, now, **extra):
    """What the quad said about itself, saved beside each download."""
    out = dict(extra)
    out.update({
        "craft": static.craft,
        "variant": static.variant,
        "api": list(static.api) if static.api else None,
        "firmware": static.firmware,
        "build": static.build,
        "board": static.board,
        "gyro": list(static.gyro),
        "pid": static.pid,
        "downloaded": time.strftime("%Y-%m-%dT%H:%M:%S", now),
    })
    return out


@contextlib.contextmanager
def disk_errors():
    """Report a full or unwritable disk as itself, not as a lost link."""
    try:
        yield
    except OSError as e:
        raise BlackboxError(f"can't save: {e.strerror or e}")


def file_sha256(path):
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        while buf := f.read(65536):
            sha.update(buf)
    return sha.hexdigest()


def find_saved(static, digest, root=None):
    """Path of a log already saved for this quad with this SHA-256, or None.

    The file itself must still match: SHA256SUMS alone doesn't prove that a
    copy survives, and the user may erase the flash on the strength of it.
    """
    base = os.path.join(root or log_root(), craft_slug(static))
    for dirpath, _, files in os.walk(base):
        if "SHA256SUMS" in files:
            with open(os.path.join(dirpath, "SHA256SUMS")) as f:
                for line in f:
                    parts = line.split(maxsplit=1)
                    if len(parts) != 2 or parts[0] != digest:
                        continue
                    path = os.path.join(dirpath, parts[1].strip())
                    if os.path.isfile(path) and file_sha256(path) == digest:
                        return path
    return None


def commit(f, path, digest):
    """Finish the open .part file F as PATH and record its hash.

    Synced to disk in that order, so a power cut can't leave a recorded hash
    without its data.
    """
    f.flush()
    os.fsync(f.fileno())
    os.replace(f.name, path)
    folder, name = os.path.split(path)
    with open(os.path.join(folder, "SHA256SUMS"), "a") as sums:
        sums.write(f"{digest}  {name}\n")
        sums.flush()
        os.fsync(sums.fileno())
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def summary(t):
    reply = t.request(msp.DATAFLASH_SUMMARY)
    if len(reply) < 13:  # a missing "used" would read as an empty flash
        raise msp.MspError("short flash summary")
    return decode.dataflash_summary(reply)


def download(t, static, progress=None, cancel=None, root=None, now=None):
    """Read flash[0:used] to a new .bbl. Returns a dict describing the result.

    progress(done, total) is called after every chunk; cancel is an Event.
    The file is written as .part and renamed only once complete.
    """
    fs = summary(t)
    if not fs["supported"]:
        raise BlackboxError("no blackbox flash on this flight controller")
    if not fs["ready"]:
        raise BlackboxError("flash busy (erasing?)")
    used = fs["used"]
    if used == 0:
        raise BlackboxError("flash is empty, nothing to download")

    now = now or time.localtime()
    folder, stem = log_target(static, now, root)
    path = os.path.join(folder, f"{stem}.bbl")
    part = path + ".part"
    sha = hashlib.sha256()
    flights = 0
    tail = b""
    addr = 0
    t0 = time.monotonic()
    with disk_errors():
        os.makedirs(folder, exist_ok=True)
        f = open(part, "wb")
    try:
        while addr < used:
            if cancel is not None and cancel.is_set():
                raise BlackboxError("download cancelled")
            want = min(CHUNK, used - addr)
            reply = t.request(msp.DATAFLASH_READ, struct.pack("<IHB", addr, want, 0), timeout=2.0)
            got_addr, data = decode.dataflash_read(reply)
            if got_addr != addr:
                raise BlackboxError(f"FC answered address {got_addr}, asked {addr}")
            if not data:
                raise BlackboxError(f"FC returned no data at {addr} of {used}")
            data = data[:used - addr]
            with disk_errors():
                f.write(data)
            sha.update(data)
            flights += (tail + data).count(LOG_MARKER)
            tail = data[-(len(LOG_MARKER) - 1):]
            addr += len(data)
            if progress:
                progress(addr, used)
        secs = time.monotonic() - t0
        digest = sha.hexdigest()
        with disk_errors():
            # Same flash contents as an intact earlier download: keep that one.
            earlier = find_saved(static, digest, root)
            if not earlier:
                commit(f, path, digest)
    finally:
        with contextlib.suppress(OSError):
            f.close()
        with contextlib.suppress(OSError):
            os.remove(part)  # gone already if it was committed

    info = sidecar(static, now, file=os.path.basename(earlier or path), bytes=used, sha256=digest,
                   flights=flights, seconds=round(secs, 2), flash_total=fs["total"], flash_used=used)
    if earlier:
        info["already_saved"] = True
    else:
        with disk_errors(), open(path[:-4] + ".json", "w") as fj:
            json.dump(info, fj, indent=1)
    info["path"] = earlier or path
    return info


def erase(t, progress=None, timeout=400, wait=None):
    """Erase the whole blackbox flash and wait until it reports empty.

    progress(elapsed_seconds) is called while waiting. Refuses while armed:
    Betaflight itself does not check arming for this command. The timeout
    covers a full 16 MB NOR chip erase, which can take minutes. wait(seconds)
    sleeps between polls and returns True to stop (pass a threading.Event's
    wait so quitting interrupts it).
    """
    wait = wait or (lambda secs: time.sleep(secs))
    fs = summary(t)
    if not fs["supported"]:
        raise BlackboxError("no blackbox flash on this flight controller")
    t0 = time.monotonic()
    if progress:
        progress(0)
    try:
        msp.erase_flash(t)
    except msp.NoReply:
        raise  # silent before the erase was sent: the link is gone
    except (msp.WriteRefused, msp.MspError) as e:
        raise BlackboxError(str(e))
    if wait(0.5):
        raise BlackboxError("stopped while erasing")
    while True:
        elapsed = time.monotonic() - t0
        if progress:
            progress(elapsed)
        try:
            fs = summary(t)
        except msp.MspError:
            fs = None  # the FC can be too busy erasing to answer; keep waiting
        if fs and fs["ready"] and fs["used"] == 0:
            return {"seconds": round(elapsed, 1), "total": fs["total"]}
        if elapsed > timeout:
            raise BlackboxError(f"flash not empty after {timeout}s")
        if wait(0.5):
            raise BlackboxError("stopped while erasing")
