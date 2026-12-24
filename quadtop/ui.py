"""Rendering: Snapshot + view state -> Canvas. Pure; no curses, no I/O.

Screen budget at 45x10: row 0 header, rows 1-8 page body, row 9 footer.
Live pages have a fixed layout and never scroll; only Info scrolls.
"""
import os
import time
from dataclasses import dataclass

from . import decode

SPARK = " ▁▂▃▄▅▆▇█"
PAGES = ["Overview", "Sticks", "Motion", "Trends", "Info", "Logs"]
WINDOWS = [10, 60, 300]
STALE_S = 1.0


@dataclass
class View:
    page: int = 0
    window: int = 1          # index into WINDOWS
    scroll: int = 0          # Info page only
    paused: bool = False
    confirm: str = None      # erase confirmation typed so far; None = not asking
    confirm_dl: bool = False  # asking whether a download may reboot the FC
    conn: int = 0            # the connection those two prompts are about


class Canvas:
    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.cells = [[(" ", None)] * cols for _ in range(rows)]

    def put(self, y, x, text, style=None):
        if not 0 <= y < self.rows:
            return x
        for ch in str(text):
            if 0 <= x < self.cols:
                self.cells[y][x] = (ch, style)
            x += 1
        return x

    def fill(self, y, style):
        self.cells[y] = [(c, style if s is None else s) for c, s in self.cells[y]]

    def text(self):
        return "\n".join("".join(c for c, _ in row).rstrip() for row in self.cells)


# ---- small widgets -------------------------------------------------------

def spark(values, lo=None, hi=None):
    real = [v for v in values if v is not None]
    if not real:
        return " " * len(values)
    lo = min(real) if lo is None else lo
    hi = max(real) if hi is None else hi
    span = hi - lo
    if span <= 1e-9 * max(1.0, abs(hi)):
        return "".join(" " if v is None else "▄" for v in values)  # flat: mid line
    out = []
    for v in values:
        if v is None:
            out.append(" ")
        else:
            out.append(SPARK[1 + min(7, max(0, int((v - lo) / span * 7.999)))])
    return "".join(out)


def hbar(value, lo, hi, width, centred=False):
    """Bar of `width` cells. Centred bars grow from the middle (sticks)."""
    if value is None:
        return "·" * width
    f = max(0.0, min(1.0, (value - lo) / (hi - lo)))
    cells = ["·"] * width
    if centred:
        mid = width // 2
        pos = min(width - 1, int(f * width))
        a, b = sorted((mid, pos))
        for i in range(a, b + 1):
            cells[i] = "█"
        cells[mid] = "│" if pos == mid else cells[mid]
    else:
        for i in range(int(round(f * width))):
            cells[i] = "█"
    return "".join(cells)


def age(now, t):
    return now - t if t else float("inf")


def fit_words(words, width):
    """Join as many words as fit in `width`, ending '+N' when some don't."""
    out = ""
    for i, w in enumerate(words):
        cand = f"{out} {w}".strip()
        more = len(words) - i - 1
        tail = f" +{more}" if more else ""
        if len(cand) + len(tail) > width:
            rest = len(words) - i
            return (f"{out} +{rest}".strip() if out else f"+{rest}")[:width]
        out = cand
    return out


def wrap_words(words, width):
    """Lines of at most `width` characters, never splitting a word."""
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def blockers(s):
    """Arming blockers other than the arm switch itself (shown on ARMSW)."""
    return [b for b in s.slow.status.get("arming_blockers", []) if b != "ARM_SWITCH"]


# ---- header and footer ---------------------------------------------------

def battery_text(s):
    bat, an = s.slow.battery, s.slow.analog
    cells = bat.get("cells") or 0
    v = bat.get("vbat") if bat.get("vbat") is not None else an.get("vbat")
    if v is None:
        return "--", None
    if not cells:
        return f"{v:.2f}v USB", "dim"
    per = v / cells
    # The FC's own verdict uses the pilot's configured warning voltages and
    # knows LiHV from LiPo; fixed per-cell thresholds are only a fallback.
    state = bat.get("state")
    if state in ("CRITICAL", "WARNING", "OK"):
        style = {"CRITICAL": "bad", "WARNING": "warn", "OK": "ok"}[state]
    else:
        style = "bad" if per < 3.5 else "warn" if per < 3.7 else "ok"
    return f"{per:.2f}v/c", style


def armed(s):
    return decode.armed(s.static.modes, s.slow.status.get("mode_bits", 0))


def active_modes(s):
    bits = s.slow.status.get("mode_bits", 0)
    return [n for i, n in enumerate(s.static.modes) if bits >> i & 1]


def data_state(s, v, now):
    """'live', 'paused', 'busy', 'stale' or 'lost': how far to trust the body."""
    if v.paused:
        return "paused"
    if not s.connected:
        return "lost"
    if s.job.state == "running":
        return "busy"
    return "live" if age(now, s.slow.t) < STALE_S else "stale"


def header(c, s, v, now):
    c.fill(0, "hdr")
    x = c.put(0, 0, f"{s.static.craft[:8]:<8} ", "hdr")
    state = data_state(s, v, now)
    if not s.connected:
        c.put(0, x, "NO USB", "hdrbad")
    elif state in ("stale", "busy"):
        x = c.put(0, x, "arm ?  ", "hdr")  # an old ARMED/disarm is worse than none
    elif armed(s):
        x = c.put(0, x, "ARMED ", "hdrbad")
    else:
        x = c.put(0, x, "disarm ", "hdr")
    if s.connected:
        bt, sty = battery_text(s)
        x = c.put(0, x, bt, {"bad": "hdrbad", "warn": "hdrwarn"}.get(sty, "hdr"))
        x = c.put(0, x, " ", "hdr")
        modes = [m for m in active_modes(s) if m != "ARM"]
        c.put(0, x, (modes[0] if modes else "ACRO")[:10], "hdr")
    tag = f"{'P ' if v.paused else ''}{v.page + 1}/{len(PAGES)}"
    c.put(0, c.cols - len(tag) - 1, tag, "hdr")


def footer(c, s, v, now):
    y = c.rows - 1
    a = age(now, s.slow.t)
    secs = f"{a:.0f}s" if a < 99 else ""
    if not s.connected:
        lost = f"lost {secs}: " if s.slow.t and secs else ""
        c.put(y, 0, (lost + (s.error or "connecting..."))[:c.cols - 1], "bad")
        return
    state = data_state(s, v, now)
    busy = state == "busy"
    right = {"paused": "PAUSED", "busy": f"busy {secs}".strip(), "live": "live"}.get(
        state, f"stale {secs}".strip())
    blk = s.slow.status.get("arming_blockers", [])
    # The last cell is never painted (writing it scrolls some terminals).
    room = c.cols - len(right) - 2
    if armed(s):
        left, style = "ARMED", "bad"
    elif blk:
        left, style = "!" + fit_words(blockers(s) or ["ARM_SWITCH"], room - 1), "warn"
    else:
        left, style = "ready to arm", "ok"
    c.put(y, 0, left[:room], style)
    c.put(y, c.cols - 1 - len(right), right,
          {"live": "ok", "paused": "warn", "busy": "warn"}.get(state, "bad"))


# ---- pages ---------------------------------------------------------------

def no_link(s):
    return "RX_FAILSAFE" in s.slow.status.get("arming_blockers", ())


def arm_switch(s):
    """(aux index, value, lo, hi) for the ARM range, or None."""
    for r in s.static.ranges:
        if r["mode"] == "ARM":
            ch = 4 + r["aux"]
            val = s.fast.rc[ch] if ch < len(s.fast.rc) else None
            return r["aux"], val, r["lo"], r["hi"]
    return None


def page_overview(c, s, v, now):
    st, an, bat = s.slow.status, s.slow.analog, s.slow.battery
    cells = bat.get("cells") or 0
    if cells:
        bt, sty = battery_text(s)
        c.put(1, 0, "BATT", "dim")
        cap = bat.get("capacity_mah")
        used = f"{bat.get('mah') or 0}/{cap}mAh" if cap else f"{bat.get('mah') or 0}mAh"
        c.put(1, 6, f"{cells}S {bt} {used} {an.get('amps', 0):.1f}A", sty)
    else:
        c.put(1, 0, "BATT", "dim")
        c.put(1, 6, f"none  ({an.get('vbat', 0):.2f}v from USB)", "dim")
    # Is the radio link up? Failsafe is the FC's own answer; RSSI is detail.
    rssi = an.get("rssi")
    c.put(2, 0, "RX", "dim")
    if no_link(s):
        c.put(2, 6, "FAILSAFE  no radio link", "bad")
    elif rssi:
        pct = rssi * 100 / 1023
        x = c.put(2, 6, "ok ", "ok")
        x = c.put(2, x, f"rssi {pct:3.0f}% ", "ok" if pct > 70 else "warn" if pct > 30 else "bad")
        lo = max(0, min(v for v in s.history.buckets("rssi", now, 60, 20) if v is not None) - 5) \
            if any(s.history.buckets("rssi", now, 60, 20)) else 0
        c.put(2, x, spark(s.history.buckets("rssi", now, 60, c.cols - x - 1), lo, 100), "accent")
    else:
        c.put(2, 6, "ok ", "ok")
        c.put(2, 9, "rssi n/a (no RSSI source set)", "dim")
    # The header already names the flight mode, so this row answers the
    # first bench question instead: why won't it arm?
    blk = blockers(s)
    c.put(3, 0, "WHY", "dim")
    if armed(s):
        c.put(3, 6, "armed", "bad")
    elif blk:
        c.put(3, 6, fit_words(blk, c.cols - 6), "warn")
    else:
        c.put(3, 6, "nothing blocks arming" if not s.slow.status.get("arming_blockers")
              else "ready when the ARM switch is on", "ok")
    sw = arm_switch(s)
    c.put(4, 0, "ARMSW", "dim")
    if sw and no_link(s):
        aux, val, lo, hi = sw
        # Without a link Betaflight shows rxfail values (often "hold": the last
        # value ever received), so a NEAR warning would be about stale data.
        c.put(4, 6, f"AUX{aux + 1} {val} held, no RX", "dim")
    elif sw:
        aux, val, lo, hi = sw
        on = val is not None and lo <= val < hi
        near = val is not None and not on and min(abs(val - lo), abs(val - hi)) < 100
        c.put(4, 6, f"AUX{aux + 1} {val}  arms {lo}-{hi}",
              "bad" if on else "warn" if near else "ok")
        if near:
            c.put(4, c.cols - 4, "NEAR", "warn")
    else:
        c.put(4, 6, "no ARM range set", "warn")
    rc = s.fast.rc
    c.put(5, 0, "STICK", "dim")
    x = 6
    for label, i, centred in (("R", 0, True), ("P", 1, True), ("Y", 2, True), ("T", 3, False)):
        x = c.put(5, x, label, "dim")
        x = c.put(5, x, hbar(rc[i] if i < len(rc) else None, 1000, 2000, 7, centred),
                  "dim" if no_link(s) else "accent") + 1
    cyc = st.get("cycle_us")
    c.put(6, 0, "LOOP", "dim")
    if cyc:
        temp = st.get("cpu_temp_c")
        c.put(6, 6, f"{cyc}us  cpu {st.get('cpu_load', 0)}%"
              + (f"  {temp}C" if temp else ""))
    att = s.fast.attitude
    c.put(7, 0, "ATT", "dim")
    if att:
        c.put(7, 6, f"R{att['roll']:+6.1f}  P{att['pitch']:+6.1f}  Y{att['yaw']:4d}")
    c.put(8, 0, "MOTOR", "dim")
    c.put(8, 6, " ".join(f"{m:4d}" for m in s.fast.motors[:8]) or "-")


def aux_bar(val, ranges, width):
    """A 1000-2000 bar with each configured mode range shaded, so a switch
    that stops short of its window shows as a gap, not as arithmetic."""
    cells = list(hbar(val, 1000, 2000, width))
    for i in range(width):
        us = 1000 + (i + 0.5) * 1000 / width
        if cells[i] == "·" and any(r["lo"] <= us < r["hi"] for r in ranges):
            cells[i] = "░"
    return "".join(cells)


def aux_channels(s):
    """AUX indexes worth showing: those with a configured range, else 1-4."""
    used = sorted({r["aux"] for r in s.static.ranges})
    return used or [0, 1, 2, 3]


def page_sticks(c, s, v, now):
    rc = s.fast.rc
    held = no_link(s)  # in failsafe these are rxfail values, not the sticks
    w = c.cols - 17
    for row, (label, i, centred) in enumerate(
            (("ROLL", 0, True), ("PITCH", 1, True), ("YAW", 2, True), ("THROT", 3, False)), start=1):
        val = rc[i] if i < len(rc) else None
        c.put(row, 0, label, "dim")
        c.put(row, 6, f"{val if val is not None else '----':>4}", "dim" if held else None)
        c.put(row, 11, hbar(val, 1000, 2000, w, centred), "dim" if held else "accent")
    chans = aux_channels(s)
    shown = chans if len(chans) <= 4 else chans[:3]
    for row, k in enumerate(shown, start=5):
        ch = 4 + k
        val = rc[ch] if ch < len(rc) else None
        ranges = [r for r in s.static.ranges if r["aux"] == k]
        c.put(row, 0, f"AUX{k + 1}", "dim")
        c.put(row, 6, f"{val if val is not None else '----':>4}", "dim" if held else None)
        c.put(row, 11, aux_bar(val, ranges, 10), "dim" if held else "accent")
        x = 22
        for r in ranges:
            on = val is not None and r["lo"] <= val < r["hi"]
            name = r["mode"].replace("FLIP OVER AFTER CRASH", "TURTLE")[:9]
            if x + len(name) > c.cols:
                c.put(row, c.cols - 2, "+", "dim")
                break
            x = c.put(row, x, name, "mode" if on else "dim") + 1
    if len(chans) > 4:
        rest = " ".join(f"AUX{k + 1}" for k in chans[3:])
        c.put(8, 0, f"also {rest}: see Info"[:c.cols - 1], "dim")


def page_motion(c, s, v, now):
    att = s.fast.attitude or {}
    w = c.cols - 15
    for row, key, lim in ((1, "roll", 60), (2, "pitch", 60)):
        val = att.get(key)
        c.put(row, 0, key.upper(), "dim")
        c.put(row, 6, f"{val:+6.1f}" if val is not None else "  --")
        c.put(row, 14, hbar(val, -lim, lim, w, True), "accent")
    yaw = att.get("yaw")
    c.put(3, 0, "YAW", "dim")
    if yaw is not None:
        c.put(3, 6, f"{yaw:4d}°  {'N NE E SE S SW W NW'.split()[int(((yaw % 360) + 22.5) // 45) % 8]}")
    mot = s.fast.motors
    bw = (c.cols - 2 * 12) // 2
    for i, m in enumerate(mot[:4]):
        row, col = 4 + i // 2, (i % 2) * (c.cols // 2)
        c.put(row, col, f"M{i + 1} {m:4d}", "dim")
        c.put(row, col + 9, hbar(m, 1000, 2000, bw), "accent")
    g = s.fast.gyro
    c.put(7, 0, "GYRO", "dim")
    c.put(7, 6, f"x{g[0]:+5d} y{g[1]:+5d} z{g[2]:+5d} °/s")
    # Gyro spread over the last second at 15 Hz: it shows handling, not
    # motor noise (that needs blackbox at full rate).
    c.put(8, 0, "MOTN", "dim")
    noise = s.history.last("gyro_noise", now)
    x = c.put(8, 6, f"{noise:5.1f} " if noise is not None else "  -- ")
    c.put(8, x, spark(s.history.buckets("gyro_noise", now, 10, c.cols - x), 0), "accent")


TRENDS = [
    ("VBAT", "vbat", "{:.2f}v", None, None),
    ("RSSI", "rssi", "{:.0f}%", 0, 100),
    ("AMPS", "amps", "{:.1f}A", 0, None),
    ("MOTN", "gyro_noise", "{:.1f}", 0, None),
    ("LOOP", "cycle_us", "{:.0f}us", None, None),
    ("CPU", "cpu", "{:.0f}%", 0, 100),
    ("MOTOR", "motor_avg", "{:.0f}", 1000, 2000),
]


def page_trends(c, s, v, now):
    """Each spark autoscales, so it prints its own range: an autoscaled line
    with no scale makes a 0.01 V wobble look like a 1 V sag."""
    win = WINDOWS[v.window]
    w = c.cols - 6 - 8 - 12
    for row, (label, metric, fmt, lo, hi) in enumerate(TRENDS, start=1):
        c.put(row, 0, label, "dim")
        b = s.history.buckets(metric, now, win, w)
        c.put(row, 6, spark(b, lo, hi), "accent")
        last = s.history.last(metric, now)
        x = c.put(row, 6 + w + 1, (fmt.format(last) if last is not None else "-").rjust(7))
        real = [x for x in b if x is not None]
        if real:
            num = fmt.rstrip("vAus%")  # the value column already shows the unit
            rng = f"{num.format(min(real))}-{num.format(max(real))}"
            c.put(row, x + 1, rng[:c.cols - x - 2], "dim")
    c.put(8, 0, f"window {win}s   w change   p pause", "dim")


def short_port(port):
    if port.startswith("/dev/serial/by-id/"):
        return os.path.basename(os.path.realpath(port)) + " (by-id)"
    return port


def info_lines(s, width=45):
    st = s.static
    lines = [
        ("Craft", st.craft),
        ("FW", f"{st.variant} {st.firmware}" + (f" (API {st.api[0]}.{st.api[1]})" if st.api else "")),
        ("Build", st.build),
        ("Board", st.board.get("board_name", "?")), ("Mfr", st.board.get("manufacturer", "?")),
        ("MCU", st.mcu), ("Gyro", ", ".join(st.gyro) or "?"), ("Port", short_port(s.port)),
    ]
    for axis in ("roll", "pitch", "yaw"):
        if axis in st.pid:
            p, i, d = st.pid[axis]
            lines.append((f"PID {axis[0].upper()}", f"P{p} I{i} D{d}"))
    for r in st.ranges:
        lines.append((f"AUX{r['aux'] + 1}", f"{r['mode']} {r['lo']}-{r['hi']}"))
    blk = s.slow.status.get("arming_blockers", [])
    for i, line in enumerate(wrap_words(blk, width - 8) or ["none"]):
        lines.append(("Block" if i == 0 else "", line))
    return lines


def page_info(c, s, v, now):
    lines = info_lines(s, c.cols)
    body = c.rows - 2
    v.scroll = max(0, min(v.scroll, len(lines) - body))
    for row, (k, val) in enumerate(lines[v.scroll:v.scroll + body], start=1):
        c.put(row, 0, k, "dim")
        c.put(row, 7, str(val)[:c.cols - 8])
    if v.scroll > 0:
        c.put(1, c.cols - 1, "↑", "accent")
    if v.scroll + body < len(lines):
        c.put(body, c.cols - 1, "↓", "accent")


def mib(n):
    return f"{(n or 0) / 1048576:.2f}"


def page_logs(c, s, v, now):
    fl, bb, job, last = s.slow.flash, s.static.blackbox, s.job, s.last_download
    c.put(1, 0, "FLASH", "dim")
    if not fl or not fl.get("supported"):
        c.put(1, 6, "no blackbox flash on this FC", "warn")
    else:
        used, total = fl["used"], fl["total"] or 1
        pct = 100 * used / total
        x = c.put(1, 6, f"{mib(used)}/{mib(total)} MiB {pct:3.0f}% ",
                  "bad" if pct > 90 else "warn" if pct > 70 else None)
        c.put(1, x, hbar(pct, 0, 100, c.cols - x - 1), "accent")
        if not fl.get("ready"):
            c.put(2, 6, "flash busy", "warn")
    if bb:
        rate = f"1/{bb['rate_denom']}" if bb.get("rate_denom") else "?"
        c.put(2, 0, "LOG", "dim")
        x = c.put(2, 6, f"{bb.get('device', '?')}  rate {rate}  ")
        start = s.static.flash_at_connect
        if fl and start is not None and start >= 0 and fl.get("supported"):
            grew = fl["used"] - start
            c.put(2, x, f"+{mib(max(0, grew))} MiB new" if grew >= 0 else "erased",
                  "ok" if grew > 0 else "dim")
    c.put(3, 0, "SAVE", "dim")
    c.put(3, 6, log_dir_display(s)[:c.cols - 7])
    c.put(4, 0, "LAST", "dim")
    if last:
        c.put(4, 6, last.get("file", "?")[:c.cols - 7])
        sha = last.get("sha256") or (last.get("files") or [{}])[0].get("sha256", "")
        c.put(5, 6, f"{last.get('flights', '?')} flights {mib(last.get('bytes'))}MiB "
              f"{last.get('seconds', 0):.0f}s {last.get('method', '')} {sha[:8]}", "dim")
    else:
        c.put(4, 6, "nothing downloaded this session", "dim")
    if job.state == "running":
        if job.kind == "download" and job.total:
            el = max(0.1, now - job.started)
            rate = job.done / el
            eta = (job.total - job.done) / rate if rate else 0
            x = c.put(6, 0, f"{100 * job.done / job.total:3.0f}% ", "accent")
            c.put(6, x, hbar(job.done, 0, job.total, c.cols - x - 1), "accent")
            c.put(7, 0, f"{rate / 1024:.0f} KiB/s  eta {eta:.0f}s   c cancel"[:c.cols - 1], "dim")
        else:
            c.put(6, 0, (job.message or job.kind)[:c.cols - 1], "warn")
    elif job.state in ("done", "failed"):
        c.put(6, 0, job.message[:c.cols - 1], "ok" if job.state == "done" else "bad")
    if v.confirm is not None:
        # Saved means: the last download covered every byte the flash holds now.
        # and came from this very quad. An unknown quad never counts as saved.
        saved = (last.get("flash_used") == (fl or {}).get("used")
                 and last.get("quad") and last["quad"] == s.static.uid)
        warn = "" if saved else " NOT SAVED"
        craft = s.static.craft if s.static.craft not in ("", "?") else s.static.board.get("board_name", "FC")
        c.put(7, 0, f"ERASE {craft} {mib((fl or {}).get('used'))}MiB?{warn}"[:c.cols - 1], "bad")
        c.put(8, 0, f"type yes: {v.confirm}_   other key cancels"[:c.cols - 1], "bad")
    elif v.confirm_dl:
        c.put(7, 0, "FC becomes a USB drive: replug it after", "warn")
        c.put(8, 0, "d again to go, other key cancels", "warn")
    elif job.state != "running":
        c.put(8, 0, "d download    e erase", "dim")


def log_dir_display(s):
    from .blackbox import craft_slug, log_root
    root = log_root().replace(os.path.expanduser("~"), "~", 1)
    return f"{root}/{craft_slug(s.static)}/"


PAGE_FUNCS = [page_overview, page_sticks, page_motion, page_trends, page_info, page_logs]


def render(s, v, rows=10, cols=45, now=None):
    now = time.monotonic() if now is None else now
    c = Canvas(rows, cols)
    header(c, s, v, now)
    state = data_state(s, v, now)
    if s.static.loaded_at and (s.connected or s.slow.t):
        PAGE_FUNCS[v.page](c, s, v, now)
        # Old numbers keep their place but lose their colour, so nobody
        # mistakes them for live. Logs stays bright: it shows the job.
        if state != "live" and not (state == "busy" and PAGES[v.page] == "Logs"):
            for y in range(1, c.rows - 1):
                c.cells[y] = [(ch, "dim") for ch, _ in c.cells[y]]
    elif s.static.variant and s.static.variant not in decode.SUPPORTED_VARIANTS:
        c.put(3, 2, f"unsupported firmware: {s.static.variant}", "bad")
        c.put(4, 2, "quadtop reads Betaflight only", "dim")
    else:
        c.put(3, 2, "waiting for flight controller", "dim")
        c.put(4, 2, "plug the quad into USB", "dim")
    footer(c, s, v, now)
    return c
