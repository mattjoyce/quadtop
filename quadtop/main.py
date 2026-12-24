"""quadtop entry point: curses front end, keys, and the --dump text mode.

keys: 1-6 page   left/right or tab  cycle pages   up/down  scroll Info
      Logs page: d download, e erase (then type yes), c cancel
      w or [ ]  trend window   p  pause   r  reload config   q / Esc Esc  quit
"""
import argparse
import curses
import os
import signal
import sys
import time
from dataclasses import replace

from . import model, msp, ui

STYLES = {}


def setup_term():
    # Launcher terminal apps start with TERM=vt100; the emulator is st-like.
    if os.environ.get("TERM") in (None, "", "vt100", "dumb"):
        os.environ["TERM"] = "st-256color"
        os.environ.setdefault("COLORTERM", "truecolor")
    os.environ.setdefault("ESCDELAY", "50")  # Esc on its own, not as Alt prefix


def init_styles():
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    pairs = {
        "ok": (curses.COLOR_GREEN, bg), "warn": (curses.COLOR_YELLOW, bg),
        "bad": (curses.COLOR_RED, bg), "accent": (curses.COLOR_CYAN, bg),
        "mode": (curses.COLOR_MAGENTA, bg), "dim": (8 if curses.COLORS > 8 else curses.COLOR_WHITE, bg),
        "hdr": (curses.COLOR_BLACK, curses.COLOR_CYAN), "hdrbad": (curses.COLOR_WHITE, curses.COLOR_RED),
        "hdrwarn": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
    }
    for i, (name, (fg, b)) in enumerate(pairs.items(), start=1):
        curses.init_pair(i, fg, b)
        STYLES[name] = curses.color_pair(i) | (curses.A_BOLD if name in ("hdrbad", "bad") else 0)


def paint(scr, canvas):
    rows, cols = scr.getmaxyx()
    for y in range(min(rows, canvas.rows)):
        for x in range(min(cols, canvas.cols)):
            if y == rows - 1 and x == cols - 1:
                continue  # writing the last cell scrolls some terminals
            ch, style = canvas.cells[y][x]
            if ch == " ":
                # The launcher's emulator mishandles the erase sequences curses
                # emits for runs of blanks, leaving stale cells and losing
                # background colour. A no-break space is written explicitly.
                ch = "\u00a0"
            try:
                scr.addstr(y, x, ch, STYLES.get(style, 0))
            except curses.error:
                pass
    scr.refresh()


def ready_for_job(poller):
    s = poller.snapshot
    return s.connected and s.static.loaded_at and s.slow.t and s.job.state != "running"


def drop_stale_prompt(v, s):
    """Cancel an erase or download prompt whose quad is no longer connected."""
    if (v.confirm is None and not v.confirm_dl) or (s.connected and s.conn == v.conn):
        return False
    v.confirm, v.confirm_dl = None, False
    return True


def handle_key(k, v, poller):
    """Apply one key to the view. Returns False to quit."""
    n = len(ui.PAGES)
    if drop_stale_prompt(v, poller.snapshot):
        return True  # the key was meant for a quad that has gone
    if v.confirm_dl:
        v.confirm_dl = False
        if k in ("d", "D"):
            poller.start_job("download", v.conn)
        return True
    if v.confirm is not None:
        # Erase confirmation: the user must type y, e, s. Anything else cancels.
        want = "yes"[len(v.confirm)] if len(v.confirm) < 3 else ""
        if isinstance(k, str) and k.lower() == want:
            v.confirm += k.lower()
            if v.confirm == "yes":
                v.confirm = None
                poller.start_job("erase", v.conn)
        else:
            v.confirm = None
        return True
    if k in ("q", "Q"):
        return False
    if isinstance(k, str) and k.isdigit() and 1 <= int(k) <= n:
        v.page = int(k) - 1
    elif k in (curses.KEY_RIGHT, "\t"):
        v.page = (v.page + 1) % n
    elif k in (curses.KEY_LEFT, curses.KEY_BTAB):
        v.page = (v.page - 1) % n
    elif k in (curses.KEY_DOWN, "j"):
        v.scroll += 1
    elif k in (curses.KEY_UP, "k"):
        v.scroll = max(0, v.scroll - 1)
    elif k == "[":
        v.window = max(0, v.window - 1)
    elif k == "]":
        v.window = min(len(ui.WINDOWS) - 1, v.window + 1)
    elif k in ("w", "W"):  # [ ] sit on the sym layer of the Cardputer keyboard
        v.window = (v.window + 1) % len(ui.WINDOWS)
    elif k in ("p", "P", " "):
        v.paused = not v.paused
    elif k in ("r", "R"):
        poller.reload.set()
    elif ui.PAGES[v.page] == "Logs" and k in ("d", "D"):
        # Always ask first: a download may reboot the FC into mass storage.
        if ready_for_job(poller):
            v.paused = False  # prompts show the live quad, never a frozen one
            v.conn = poller.snapshot.conn
            if poller.use_msc:
                v.confirm_dl = True
            else:
                poller.start_job("download", v.conn)
    elif ui.PAGES[v.page] == "Logs" and k in ("e", "E"):
        if ready_for_job(poller):
            v.paused = False
            v.conn = poller.snapshot.conn
            v.confirm = ""
    elif ui.PAGES[v.page] == "Logs" and k in ("c", "C"):
        poller.cancel.set()
    return True


def run_curses(scr, poller):
    init_styles()
    scr.timeout(100)
    scr.keypad(True)
    v = ui.View()
    frozen, frozen_at, last_esc = None, None, 0.0
    while True:
        if v.paused and frozen is None:
            frozen, frozen_at = poller.snapshot, time.monotonic()
        if not v.paused:
            frozen = None
        snap = frozen or poller.snapshot
        if not poller.is_alive():  # the supervisor should make this impossible; say so if not
            snap = replace(snap, connected=False, error="internal error: restart quadtop")
        drop_stale_prompt(v, snap)
        rows, cols = scr.getmaxyx()
        paint(scr, ui.render(snap, v, rows, cols, frozen_at if frozen else None))
        try:
            k = scr.get_wch()
        except curses.error:
            continue
        if k == curses.KEY_RESIZE:
            scr.erase()
            continue
        if k == "\x1b":
            if time.monotonic() - last_esc < 1.0:
                return
            last_esc = time.monotonic()
            continue
        if not handle_key(k, v, poller):
            return


def main(argv=None):
    ap = argparse.ArgumentParser(prog="quadtop", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fake", nargs="?", const="air75ii-bench", metavar="FIXTURE",
                    help="simulated quad from a recorded fixture, no hardware "
                         "(a path, or a name in quadtop/fixtures/)")
    ap.add_argument("--port", help="serial device, or tcp:HOST:PORT for Betaflight SITL "
                                   "(default: first Betaflight VCP)")
    ap.add_argument("--capture", metavar="FILE",
                    help="record every read-only MSP reply to FILE as a fixture, then exit")
    ap.add_argument("--dump", type=float, metavar="SECONDS",
                    help="poll for SECONDS, print every page as text, exit")
    ap.add_argument("--size", default="45x10", help="canvas size for --dump (COLSxROWS)")
    ap.add_argument("--no-msc", action="store_true",
                    help="download blackbox over MSP reads instead of mass storage")
    a = ap.parse_args(argv)

    if a.capture:
        from . import capture
        port = a.port or msp.find_port()
        if not port:
            print("no flight controller found", file=sys.stderr)
            return 1
        t = msp.open_transport(port)
        try:
            rec = capture.capture(t)
        finally:
            t.close()
        capture.write(a.capture, rec)
        for name, err in rec["errors"].items():
            print(f"{name}: {err}", file=sys.stderr)
        print(f"{a.capture}: {len(rec['replies']) - len(rec['errors'])} replies, "
              f"{len(rec['errors'])} rejected")
        return 0

    factory = None
    if a.fake:
        from .fake import FakeTransport
        fixture = a.fake
        factory = lambda port: FakeTransport(port, fixture=fixture)  # noqa: E731
        a.port = a.port or "fake"
    poller = model.Poller(transport_factory=factory, port=a.port, use_msc=not a.no_msc)
    poller.start()

    if a.dump is not None:
        time.sleep(a.dump)
        cols, rows = (int(x) for x in a.size.split("x"))
        for p in range(len(ui.PAGES)):
            print(f"===== page {p + 1} {ui.PAGES[p]} =====")
            print(ui.render(poller.snapshot, ui.View(page=p), rows, cols).text())
        poller.stop.set()
        return 0

    # Closed by the launcher or a hangup: leave through the cleanup below.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    setup_term()
    try:
        curses.wrapper(run_curses, poller)
    finally:
        # Let a download remove its partial file and unmount the drive.
        poller.cancel.set()
        poller.stop.set()
        poller.join(3.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
