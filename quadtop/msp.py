"""MSP v1/v2 framing, a guarded transport, and the only two writes quadtop makes.

encode() builds frames for queries in READ_ONLY and refuses everything else,
before a byte leaves the host. The two commands that change the quad live in
this file and nowhere else:

- erase_flash(t): MSP_DATAFLASH_ERASE, wipes the blackbox flash.
- reboot_to_msc(t): MSP_REBOOT into USB mass storage (modes 2 and 3 only,
  never firmware reboot, bootloader or DFU).

Each one first proves on the live link that it is safe (write_preflight):
Betaflight at a verified API version, ARM mode known, and disarmed right now.
So quadtop cannot arm the quad, spin a motor, write config, flash firmware
or enter the CLI however buggy the layers above are.
"""
import fcntl
import os
import select
import socket
import struct
import termios
import time

# MSP v1 query commands (all replies, no side effects).
API_VERSION = 1
FC_VARIANT = 2
FC_VERSION = 3
BOARD_INFO = 4
BUILD_INFO = 5
NAME = 10
MODE_RANGES = 34
STATUS = 101
RAW_IMU = 102
MOTOR = 104
RC = 105
ATTITUDE = 108
ANALOG = 110
PID = 112
BOXNAMES = 116
BOXIDS = 119
BATTERY_STATE = 130
UID = 160
STATUS_EX = 150
RXFAIL_CONFIG = 77
RX_CONFIG = 44
DATAFLASH_SUMMARY = 70
DATAFLASH_READ = 71
BLACKBOX_CONFIG = 80

# Commands that change the quad. Only erase_flash() and reboot_to_msc() at
# the end of this file send them.
DATAFLASH_ERASE = 72
REBOOT = 68

# Commands that change the quad, each with the only payloads it may carry.
# DATAFLASH_ERASE: no payload. REBOOT: mass-storage modes only (2 MSC,
# 3 MSC_UTC), never firmware reboot, bootloader or DFU.
WRITE_ALLOWED = {
    DATAFLASH_ERASE: lambda p: p == b"",
    REBOOT: lambda p: p in (b"\x02", b"\x03"),
}

# MSP v2 query commands.
GET_TEXT = 0x3006
SENSOR_CONFIG_ACTIVE = 0x300A
MCU_INFO = 0x300C
GYRO_SENSOR_ACTIVE = 0x300D

READ_ONLY = frozenset({
    API_VERSION, FC_VARIANT, FC_VERSION, BOARD_INFO, BUILD_INFO, NAME,
    MODE_RANGES, STATUS, RAW_IMU, MOTOR, RC, ATTITUDE, ANALOG, PID,
    BOXNAMES, BOXIDS, BATTERY_STATE, STATUS_EX, UID, RXFAIL_CONFIG, RX_CONFIG,
    DATAFLASH_SUMMARY, DATAFLASH_READ, BLACKBOX_CONFIG,
    GET_TEXT, SENSOR_CONFIG_ACTIVE, MCU_INFO, GYRO_SENSOR_ACTIVE,
})


MAX_V2_PAYLOAD = 8192  # larger than any reply quadtop asks for


class NotAllowed(Exception):
    """A command outside the read-only allowlist was requested."""


class WriteRefused(Exception):
    """A write's safety precondition does not hold on the live link."""


class MspError(Exception):
    """The flight controller answered with an error frame, or not at all."""


class NoReply(MspError):
    """The flight controller didn't answer in time."""


def crc8_dvb_s2(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode(cmd, payload=b""):
    """Build a query frame. Only commands in READ_ONLY are allowed."""
    if cmd not in READ_ONLY:
        raise NotAllowed(f"MSP command {cmd} is not a read-only query")
    return _frame(cmd, payload)


def _encode_write(cmd, payload):
    """A write frame, only for a command and payload WRITE_ALLOWED names."""
    if cmd not in WRITE_ALLOWED or not WRITE_ALLOWED[cmd](bytes(payload)):
        raise NotAllowed(f"MSP command {cmd} with payload {bytes(payload).hex()} is not allowed")
    return _frame(cmd, payload)


def _frame(cmd, payload):
    """v1 for ids < 255 with short payloads, else v2."""
    if cmd < 255 and len(payload) < 255:
        body = bytes([len(payload), cmd]) + payload
        chk = 0
        for b in body:
            chk ^= b
        return b"$M<" + body + bytes([chk])
    body = bytes([0]) + struct.pack("<HH", cmd, len(payload)) + payload
    return b"$X<" + body + bytes([crc8_dvb_s2(body)])


class Parser:
    """Incremental reply parser. feed() bytes, then pop() complete frames.

    Each frame is (cmd, ok, payload); ok is False for '!' error replies.
    Bytes with a bad checksum or that are not a frame are skipped.
    """

    def __init__(self):
        self.buf = bytearray()
        self.frames = []

    def feed(self, data):
        self.buf += data
        while True:
            frame = self._take()
            if frame is None:
                return
            if frame is not False:
                self.frames.append(frame)

    def pop(self):
        return self.frames.pop(0) if self.frames else None

    def _take(self):
        b = self.buf
        i = b.find(b"$")
        if i < 0:
            b.clear()
            return None
        del b[:i]
        if len(b) < 3:
            return None
        proto, direction = b[1:2], b[2:3]
        if proto not in (b"M", b"X") or direction not in (b">", b"!", b"<"):
            del b[:1]
            return False
        if proto == b"M":
            if len(b) < 5:
                return None
            n, cmd, start = b[3], b[4], 5
            if n == 255:  # jumbo frame: real length follows as u16
                if len(b) < 7:
                    return None
                n, start = struct.unpack("<H", b[5:7])[0], 7
            end = start + n + 1
            if len(b) < end:
                return None
            chk = 0
            for x in b[3:start + n]:
                chk ^= x
            ok_crc = chk == b[start + n]
            payload = bytes(b[start:start + n])
        else:
            if len(b) < 8:
                return None
            cmd, n = struct.unpack("<HH", b[4:8])
            if n > MAX_V2_PAYLOAD:  # a corrupt length would stall us until timeout
                del b[:1]
                return False
            end = 9 + n
            if len(b) < end:
                return None
            ok_crc = crc8_dvb_s2(b[3:8 + n]) == b[8 + n]
            payload = bytes(b[8:8 + n])
        if not ok_crc:
            # Resync one byte on: a corrupt length must not swallow the
            # good frames behind it.
            del b[:1]
            return False
        del b[:end]
        if direction == b"<":
            return False
        return cmd, direction == b">", payload


class SerialTransport:
    """Blocking request/response over a USB VCP tty (baud is ignored by VCP)."""

    def __init__(self, path, timeout=0.25):
        self.path = path
        self.timeout = timeout
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            try:
                # Two pollers on one VCP interleave replies; refuse to share.
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OSError(f"{os.path.basename(os.path.realpath(path))} busy (another quadtop?)")
            a = termios.tcgetattr(self.fd)
            a[0] = a[1] = a[3] = 0
            a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            a[4] = a[5] = termios.B115200
            termios.tcsetattr(self.fd, termios.TCSANOW, a)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
        except termios.error as e:  # not an OSError, though a replug causes it
            os.close(self.fd)
            self.fd = None
            raise OSError(*e.args)
        except BaseException:
            # A replug mid-open must not leak the fd: its flock would lock us out.
            os.close(self.fd)
            self.fd = None
            raise
        self.parser = Parser()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def request(self, cmd, payload=b"", *, timeout=None, _write=False):
        """Send one command and return its reply payload, or raise MspError.

        _write is for erase_flash() and reboot_to_msc() in this module only;
        a test checks that nothing else passes it.
        """
        if self.fd is None:
            raise OSError("transport closed")
        frame = _encode_write(cmd, payload) if _write else encode(cmd, payload)
        deadline = time.monotonic() + (timeout or self.timeout)
        while frame:  # the fd is non-blocking, so a write can be short
            left = deadline - time.monotonic()
            if left <= 0:
                raise NoReply(f"port not accepting MSP {cmd}")
            select.select([], [self.fd], [], left)
            try:
                frame = frame[os.write(self.fd, frame):]
            except BlockingIOError:
                continue
        while True:
            frame = self.parser.pop()
            while frame is not None:
                rcmd, ok, data = frame
                if rcmd == cmd:
                    if not ok:
                        raise MspError(f"FC rejected MSP {cmd}")
                    return data
                frame = self.parser.pop()  # stale reply to an earlier request
            left = deadline - time.monotonic()
            if left <= 0:
                raise NoReply(f"no reply to MSP {cmd}")
            r, _, _ = select.select([self.fd], [], [], left)
            if r:
                chunk = os.read(self.fd, 512)
                if not chunk:
                    raise OSError("device closed")
                self.parser.feed(chunk)


class TcpTransport(SerialTransport):
    """MSP over TCP, for Betaflight SITL (which serves UART1 on port 5761)."""

    # The 4.4.3 simulator takes 0.5 s to answer; real boards take milliseconds.
    def __init__(self, addr, timeout=1.0):
        host, _, port = addr.rpartition(":")
        self.path = f"tcp:{addr}"
        self.timeout = timeout
        self.sock = socket.create_connection((host or "127.0.0.1", int(port)), timeout=2)
        self.sock.setblocking(False)
        self.fd = self.sock.fileno()
        self.parser = Parser()

    def close(self):
        if self.fd is not None:
            self.sock.close()
            self.fd = None


def open_transport(port):
    """A transport for PORT: a tty path, or tcp:HOST:PORT for SITL."""
    if port.startswith("tcp:"):
        return TcpTransport(port[4:])
    return SerialTransport(port)


def candidate_ports(by_id="/dev/serial/by-id", dev="/dev"):
    """USB serial devices that could be a flight controller, likeliest first.

    by-id names are stable across replugs, so they win over the bare tty.
    Boards named Betaflight or BETAFPV come first; then any other by-id
    device; then ttyACM (native USB) and ttyUSB (CP210x, CH340 bridges)
    without a by-id link.
    """
    named, other, seen = [], [], set()
    try:
        for name in sorted(os.listdir(by_id)):
            path = os.path.join(by_id, name)
            seen.add(os.path.realpath(path))
            if "betaflight" in name.lower() or "betafpv" in name.lower():
                named.append(path)
            else:
                other.append(path)
    except FileNotFoundError:
        pass
    bare = []
    try:
        for name in sorted(os.listdir(dev)):
            if name.startswith(("ttyACM", "ttyUSB")):
                path = os.path.join(dev, name)
                if os.path.realpath(path) not in seen:
                    bare.append(path)
    except FileNotFoundError:
        pass
    return named + other + bare


def find_port(by_id="/dev/serial/by-id", dev="/dev", opener=None, timeout=1.0):
    """The first USB serial device that answers MSP_API_VERSION.

    Each candidate is opened (taking its lock), asked one read-only query and
    closed again, so a GPS, modem or Arduino on the same hub is skipped
    rather than claimed. A port another quadtop holds is skipped too.
    """
    opener = opener or SerialTransport
    for path in candidate_ports(by_id, dev):
        try:
            t = opener(path)
        except OSError:
            continue
        try:
            t.request(API_VERSION, timeout=timeout)
            return path
        except (OSError, MspError):
            continue
        finally:
            t.close()
    return None


# ---- the only writes ------------------------------------------------------

# Oldest MSP API the writes are verified against: Betaflight 4.4 (API 1.45),
# where DATAFLASH_ERASE and the MSC_UTC reboot mode both exist. Firmware that
# ignores the reboot payload would do a plain reboot instead, so older or
# unknown firmware is refused rather than guessed at.
VERIFIED_API = (1, 45)


def write_preflight(t):
    """Prove on transport T, right now, that a write is safe. Returns the
    variant and API version; raises WriteRefused otherwise.

    The caller's idea of the quad doesn't count: a status from the last poll
    can be stale, or from a different quad after a replug.
    """
    from . import decode
    variant = decode.fc_variant(t.request(FC_VARIANT))
    if variant != "BTFL":
        raise WriteRefused(f"writes need Betaflight; this FC runs {variant}")
    api = decode.api_version(t.request(API_VERSION))
    if api is None or api < VERIFIED_API:
        raise WriteRefused(f"MSP API {api} is older than verified {VERIFIED_API}")
    modes = decode.boxnames(t.request(BOXNAMES))
    status = decode.status_ex(t.request(STATUS_EX), api)
    if "ARM" not in modes or status.get("arming_flags") is None:
        raise WriteRefused("can't tell whether the quad is armed")
    if decode.armed(modes, status["mode_bits"]):
        raise WriteRefused("refusing while armed")
    return variant, api


def erase_flash(t):
    """Start a full blackbox flash erase. Betaflight doesn't check arming
    for this command, so write_preflight is the only guard.

    Returns the FC's reply, or None when none came in time: the Air75 II goes
    silent for several seconds while its flash erases. None means "sent,
    unconfirmed"; the caller then polls until the flash reports empty.
    """
    write_preflight(t)
    try:
        return t.request(DATAFLASH_ERASE, b"", timeout=2.0, _write=True)
    except NoReply:
        return None


def reboot_to_msc(t, mode=3):
    """Reboot the FC into USB mass storage (3 = MSC with UTC timestamps).

    Returns the FC's reply, or None when the serial port vanished or went
    quiet before the reply arrived. On real hardware the FC often reboots that fast, so None
    means "probably rebooted, unconfirmed"; the caller then waits for the
    drive to appear.
    """
    write_preflight(t)
    try:
        return t.request(REBOOT, bytes([mode]), timeout=2.0, _write=True)
    except (OSError, NoReply):
        return None
