"""Snapshot model, trend history and the background poller.

The poller is the only thing that talks to the flight controller. It polls
three tiers at their own rates and publishes an immutable Snapshot by plain
assignment; the UI only ever reads the latest one.
"""
import collections
import math
import threading
import time
from dataclasses import dataclass, field, replace

from . import blackbox, decode, msc, msp

FAST_HZ = 15
SLOW_HZ = 4
HISTORY_SECONDS = 300


@dataclass(frozen=True)
class Static:
    variant: str = ""          # "BTFL" etc; "" until asked
    api: tuple = None          # (major, minor) MSP API version
    craft: str = "?"
    uid: str = ""              # MCU unique id, tells two quads apart; "" unknown
    firmware: str = "?"
    build: str = "?"
    board: dict = field(default_factory=dict)
    gyro: tuple = ()
    mcu: str = "?"
    modes: tuple = ()          # box names in box-index order
    ranges: tuple = ()         # dicts: mode, aux, lo, hi
    pid: dict = field(default_factory=dict)
    blackbox: dict = field(default_factory=dict)
    flash_at_connect: int = None   # flash bytes used when this quad connected
    loaded_at: float = 0.0


@dataclass(frozen=True)
class Slow:
    status: dict = field(default_factory=dict)
    analog: dict = field(default_factory=dict)
    battery: dict = field(default_factory=dict)
    flash: dict = field(default_factory=dict)
    t: float = 0.0


@dataclass(frozen=True)
class Job:
    """A blackbox download or erase, run by the poller on its own thread."""
    kind: str = ""            # "download" or "erase"
    state: str = "idle"       # idle, running, done, failed
    done: int = 0
    total: int = 0
    message: str = ""
    result: dict = field(default_factory=dict)
    started: float = 0.0


@dataclass(frozen=True)
class Fast:
    rc: tuple = ()
    attitude: dict = field(default_factory=dict)
    motors: tuple = ()
    gyro: tuple = (0, 0, 0)
    t: float = 0.0


@dataclass(frozen=True)
class Snapshot:
    connected: bool = False
    conn: int = 0              # which connection this is; a new quad gets a new one
    port: str = ""
    error: str = ""
    static: Static = Static()
    slow: Slow = Slow()
    fast: Fast = Fast()
    history: "History" = None
    job: Job = Job()
    last_download: dict = field(default_factory=dict)
    started: float = field(default_factory=time.monotonic)


class History:
    """Per-metric ring buffers of (t, value) on one monotonic time base."""

    METRICS = ("vbat", "rssi", "amps", "gyro_noise", "cycle_us", "cpu", "motor_avg")

    def __init__(self, seconds=HISTORY_SECONDS):
        maxlen = int(seconds * FAST_HZ) + 16
        self.series = {m: collections.deque(maxlen=maxlen) for m in self.METRICS}
        self.lock = threading.Lock()

    def add(self, metric, t, value):
        if value is None:
            return
        with self.lock:
            self.series[metric].append((t, value))

    def buckets(self, metric, now, window, width):
        """Mean value per column over the `window` seconds ending at `now`.

        Points after `now` are left out, so a paused view stays still while
        the poller keeps recording.
        """
        out = [[] for _ in range(width)]
        start = now - window
        with self.lock:
            pts = [p for p in self.series[metric] if start <= p[0] <= now]
        for t, v in pts:
            i = min(width - 1, int((t - start) / window * width))
            out[i].append(v)
        return [sum(c) / len(c) if c else None for c in out]

    def last(self, metric, now=None):
        """Latest value, or the latest at or before `now`."""
        with self.lock:
            for t, v in reversed(self.series[metric]):
                if now is None or t <= now:
                    return v
            return None


class Unsupported(msp.MspError):
    """The FC runs firmware quadtop can't decode."""


REPLUG = "unplug and replug the quad"  # fits after "lost 999s: "


def download_message(info):
    """One line for the Logs page. The LAST rows above it hold the details."""
    if not info.get("complete", True):
        return "drive is missing logs; don't erase yet"
    if info.get("method") == "msc":
        return "copied off the drive (msc)"
    return ("already saved as " if info.get("already_saved") else "saved ") + info.get("file", "?")


class Reconnect(Exception):
    """End this connection on purpose (the FC left for mass storage)."""


class Poller(threading.Thread):
    """Owns the transport and supervises one connection at a time.

    Any exception ends the current connection, never the thread: run()
    publishes the error, fails a job that was in flight, drops any queued
    job, closes the transport and reconnects. A garbled reply, a decoder
    surprise and a replug all take the same path.
    """

    def __init__(self, transport_factory=None, port=None, use_msc=True):
        super().__init__(daemon=True)
        self.use_msc = use_msc
        self.port = port
        self.transport_factory = transport_factory or msp.open_transport
        self.history = History()
        self.snapshot = Snapshot(history=self.history)
        self.stop = threading.Event()
        self.reload = threading.Event()
        self.cancel = threading.Event()
        self.pending = None          # (kind, connection number), set by start_job
        self._conn = 0               # counts connections, so a job can't outlive its quad
        self._closed = False         # the job closed the transport (mass storage)
        self.replug = False          # the quad was left as a USB drive and needs replugging
        self.gyro_window = collections.deque(maxlen=FAST_HZ)  # ~1 s for noise RMS

    def run(self):
        while not self.stop.is_set():
            try:
                port = self.port or msp.find_port()
            except Exception as e:  # a surprise while probing must not end the thread
                self._publish(connected=False, error=f"{type(e).__name__}: {e}"[:60])
                self.stop.wait(1.0)
                continue
            if not port:
                self._publish(connected=False, error=REPLUG if self.replug else "no flight controller on USB")
                self.stop.wait(1.0)
                continue
            t = None
            backoff = 1.0
            cause = "link lost"
            self._closed = False
            self._conn += 1
            try:
                t = self.transport_factory(port)
                self.replug = False
                # Drop the last quad's data: nothing may describe one quad while
                # talking to another.
                self._publish(connected=True, conn=self._conn, port=port, error="",
                              static=Static(), slow=Slow(), fast=Fast())
                self._load_static(t)
                self._loop(t)
            except Reconnect as e:
                self._publish(connected=False, error=str(e)[:60])
                backoff = 2.0
            except Unsupported as e:
                self._publish(connected=False, error=str(e)[:60])
                backoff = 5.0  # it won't change until another quad is plugged in
            except (OSError, msp.MspError) as e:
                self._publish(connected=False, error=str(e)[:60])
            except Exception as e:  # supervisor: a bug ends the connection, not the thread
                cause = f"{type(e).__name__}: {e}"
                self._publish(connected=False, error=cause[:60])
                backoff = 2.0
            finally:
                self._end_connection(t, cause)
            self.stop.wait(backoff)

    def _end_connection(self, t, cause="link lost"):
        """Whatever ended the connection, leave no job running or queued."""
        self.pending = None
        job = self.snapshot.job
        if job.state == "running":
            msg = cause
            if job.kind == "erase":
                msg += "; erase may or may not have started"
            self._publish(job=replace(job, state="failed", message=msg[:80]))
        if t is not None:
            try:
                t.close()
            except Exception:
                pass

    def _publish(self, **changes):
        self.snapshot = replace(self.snapshot, **changes)

    def _load_static(self, t):
        """Identify the FC, then load what it will tell us about itself.

        Only identity, mode names and mode ranges are required: the live view
        needs them. Everything else is descriptive and older firmware may not
        answer it (MCU_INFO and GYRO_SENSOR_ACTIVE arrived in 2025.12), so a
        rejection leaves that field as "?" instead of failing the connection.
        """
        variant = decode.fc_variant(t.request(msp.FC_VARIANT))
        api = decode.api_version(t.request(msp.API_VERSION))
        if variant not in decode.SUPPORTED_VARIANTS:
            self._publish(static=Static(variant=variant, api=api))
            raise Unsupported(f"unsupported firmware {variant}: quadtop reads Betaflight only")
        names = decode.boxnames(t.request(msp.BOXNAMES))
        ids = list(t.request(msp.BOXIDS))
        opt = self._optional
        st = Static(
            variant=variant,
            api=api,
            uid=opt(t, msp.UID, bytes.hex, ""),
            craft=opt(t, msp.NAME, lambda b: b.decode(errors="replace") or "?", "?"),
            firmware=opt(t, msp.FC_VERSION, decode.fc_version, "?"),
            build=opt(t, msp.BUILD_INFO, decode.build_info, "?"),
            board=opt(t, msp.BOARD_INFO, decode.board_info, {}),
            gyro=opt(t, msp.GYRO_SENSOR_ACTIVE, lambda b: tuple(decode.gyro_sensor(b)), ()),
            mcu=opt(t, msp.MCU_INFO, lambda b: b[2:].decode(errors="replace"), "?"),
            modes=tuple(names),
            ranges=tuple(decode.mode_ranges(t.request(msp.MODE_RANGES), ids, names)),
            pid=opt(t, msp.PID, decode.pid, {}),
            blackbox=opt(t, msp.BLACKBOX_CONFIG, decode.blackbox_config, {}),
            flash_at_connect=opt(t, msp.DATAFLASH_SUMMARY,
                                 lambda b: decode.dataflash_summary(b)["used"], -1),
            loaded_at=time.monotonic(),
        )
        self._publish(static=st)
        self.reload.clear()

    @staticmethod
    def _optional(t, cmd, fn, default=None):
        """Query that older firmware may not support; DEFAULT when rejected."""
        try:
            return fn(t.request(cmd))
        except msp.NoReply:
            raise  # silence is a link problem, not a missing feature
        except msp.MspError:
            return {} if default is None else default

    def start_job(self, kind, conn=None):
        """Ask the poller to run a blackbox job on the quad connected now.

        Returns False, and queues nothing, when no quad is loaded or a job is
        running, or when CONN (the connection the user was asked about) is no
        longer the current one. The request carries the connection it was made on; the
        poller drops it if that connection has ended.
        """
        s = self.snapshot
        if not (s.connected and s.static.loaded_at) or s.job.state == "running":
            return False
        if conn is not None and conn != s.conn:
            return False
        self.cancel.clear()
        self.pending = (kind, s.conn)
        return True

    def _run_job(self, t, kind):
        self._publish(job=Job(kind=kind, state="running", started=time.monotonic(),
                              message="starting"))

        def dl_progress(done, total):
            self._publish(job=replace(self.snapshot.job, done=done, total=total))

        def erase_progress(elapsed):
            self._publish(job=replace(self.snapshot.job, done=int(elapsed),
                                      message=f"erasing {elapsed:.0f}s"))
        try:
            if kind == "download":
                info = self._download(t, dl_progress)
                info["quad"] = self.snapshot.static.uid
                ok = info.get("complete", True)
                self._publish(job=replace(self.snapshot.job, state="done" if ok else "failed",
                                          result=info, message=download_message(info)),
                              last_download=info)
            else:
                # From here on that download no longer covers what's on the flash.
                last = {k: v for k, v in self.snapshot.last_download.items() if k != "flash_used"}
                self._publish(last_download=last)
                info = blackbox.erase(t, erase_progress, wait=self.stop.wait)
                self._publish(job=replace(self.snapshot.job, state="done", result=info,
                                          message=f"erased in {info['seconds']:.0f}s"))
        except blackbox.BlackboxError as e:
            self._publish(job=replace(self.snapshot.job, state="failed", message=str(e)))
        # OSError and MspError propagate: the link is gone, so reconnect.
        if self._closed:
            self.replug = True
            raise Reconnect(REPLUG)

    def _armed(self):
        return decode.armed(self.snapshot.static.modes, self.snapshot.slow.status.get("mode_bits", 0))

    def _download(self, t, progress):
        """Mass storage first (Betaflight's recommendation), MSP read fallback."""
        if self._armed():
            raise blackbox.BlackboxError("refusing to download while armed")
        fs = blackbox.summary(t)
        if not fs["supported"] or fs["used"] == 0:
            raise blackbox.BlackboxError("flash is empty, nothing to download"
                                         if fs["supported"] else "no blackbox flash")
        if self.use_msc and msc.available():
            before = msc.usb_disks()  # so only the FC's own drive is mounted
            try:
                msc.request_msc(t)
            except (msp.MspError, blackbox.BlackboxError) as e:
                self._publish(job=replace(self.snapshot.job, message=f"MSC refused: {e}; using MSP"))
            else:
                used = fs["used"]
                t.close()            # the VCP disappears while in mass storage
                self._closed = True  # so _run_job ends this connection afterwards
                self._publish(job=replace(self.snapshot.job, message="waiting for drive"))
                stuck = "; replug the quad"
                dev = None
                try:
                    dev = msc.find_block_device(before, wait=self.stop.wait)
                    mnt = msc.mount(dev, wait=self.stop.wait)
                    info = msc.copy_logs(mnt, self.snapshot.static, progress,
                                         used=used, cancel=self.cancel)
                    if info["complete"]:
                        info["flash_used"] = used  # what NOT SAVED compares against
                    info["replug"] = True
                    return info
                except (blackbox.BlackboxError, OSError) as e:
                    raise blackbox.BlackboxError(f"{e}{stuck}")
                finally:
                    if dev:
                        msc.eject(dev)   # unmount; Betaflight stays a drive until unplugged
        info = blackbox.download(t, self.snapshot.static, progress, self.cancel)
        info["method"] = "msp"
        return info

    def _loop(self, t):
        next_fast = next_slow = time.monotonic()
        while not self.stop.is_set():
            if self.reload.is_set():
                self._load_static(t)
            if self.pending:
                (kind, conn), self.pending = self.pending, None
                if conn == self._conn:  # else it was meant for an earlier quad
                    self._run_job(t, kind)
                next_fast = next_slow = time.monotonic()
            now = time.monotonic()
            if now >= next_slow:
                self._poll_slow(t, now)
                next_slow = now + 1 / SLOW_HZ
            if now >= next_fast:
                self._poll_fast(t, now)
                next_fast = now + 1 / FAST_HZ
            self.stop.wait(max(0.0, min(next_fast, next_slow) - time.monotonic()))

    def _poll_slow(self, t, now):
        status = decode.status_ex(t.request(msp.STATUS_EX), self.snapshot.static.api)
        an = decode.analog(t.request(msp.ANALOG))
        bat = decode.battery_state(t.request(msp.BATTERY_STATE))
        flash = self._optional(t, msp.DATAFLASH_SUMMARY, decode.dataflash_summary)
        self._publish(slow=Slow(status=status, analog=an, battery=bat, flash=flash, t=now))
        h = self.history
        h.add("vbat", now, an["vbat"])
        h.add("rssi", now, an["rssi"] * 100 / 1023 if an["rssi"] is not None else None)
        h.add("amps", now, an["amps"])
        h.add("cycle_us", now, status["cycle_us"])
        h.add("cpu", now, status["cpu_load"])

    def _poll_fast(self, t, now):
        rc = decode.rc(t.request(msp.RC))
        att = decode.attitude(t.request(msp.ATTITUDE))
        mot = decode.motor(t.request(msp.MOTOR))
        imu = decode.raw_imu(t.request(msp.RAW_IMU))
        self._publish(fast=Fast(rc=tuple(rc), attitude=att, motors=tuple(mot),
                                gyro=tuple(imu["gyro"]), t=now))
        g = imu["gyro"]
        self.gyro_window.append(math.sqrt(g[0] ** 2 + g[1] ** 2 + g[2] ** 2))
        w = list(self.gyro_window)
        mean = sum(w) / len(w)
        self.history.add("gyro_noise", now, math.sqrt(sum((x - mean) ** 2 for x in w) / len(w)))
        if mot:
            self.history.add("motor_avg", now, sum(mot) / len(mot))
