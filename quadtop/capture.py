"""Record raw MSP replies from a flight controller as a JSON fixture.

Each fixture is a snapshot of what one firmware answered, so the decoders,
the poller and the UI can be tested against it with no hardware
(`quadtop --fake FIXTURE`). A command the FC rejects is recorded as null,
so the fake rejects it too. Read-only: every query is in msp.READ_ONLY.
"""
import json
import time

from . import msp

QUERIES = [
    ("api_version", msp.API_VERSION, b""),
    ("fc_variant", msp.FC_VARIANT, b""),
    ("fc_version", msp.FC_VERSION, b""),
    ("board_info", msp.BOARD_INFO, b""),
    ("build_info", msp.BUILD_INFO, b""),
    ("name", msp.NAME, b""),
    ("boxnames", msp.BOXNAMES, b""),
    ("boxids", msp.BOXIDS, b""),
    ("mode_ranges", msp.MODE_RANGES, b""),
    ("pid", msp.PID, b""),
    ("status", msp.STATUS, b""),
    ("status_ex", msp.STATUS_EX, b""),
    ("analog", msp.ANALOG, b""),
    ("battery_state", msp.BATTERY_STATE, b""),
    ("rc", msp.RC, b""),
    ("attitude", msp.ATTITUDE, b""),
    ("motor", msp.MOTOR, b""),
    ("raw_imu", msp.RAW_IMU, b""),
    ("blackbox_config", msp.BLACKBOX_CONFIG, b""),
    ("dataflash_summary", msp.DATAFLASH_SUMMARY, b""),
    ("rx_config", msp.RX_CONFIG, b""),
    ("gyro_sensor_active", msp.GYRO_SENSOR_ACTIVE, b""),
    ("sensor_config_active", msp.SENSOR_CONFIG_ACTIVE, b""),
    ("mcu_info", msp.MCU_INFO, b""),
    ("text_release", msp.GET_TEXT, bytes([6])),
]


def capture(t, note=""):
    """Ask every query once on transport T and return the fixture dict."""
    rec = {"taken": time.strftime("%Y-%m-%dT%H:%M:%S"), "note": note, "replies": {}, "errors": {}}
    for name, cmd, payload in QUERIES:
        try:
            rec["replies"][name] = t.request(cmd, payload, timeout=1.0).hex()
        except msp.MspError as e:
            rec["replies"][name] = None
            rec["errors"][name] = str(e)
    return rec


def write(path, rec):
    with open(path, "w") as f:
        json.dump(rec, f, indent=1)
        f.write("\n")
