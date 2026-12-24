"""Pure decoders: MSP reply payload bytes -> plain values. No I/O.

Layouts follow Betaflight's msp.c (2026.6), checked against SITL captures of
4.4.3, 4.5.5, 2025.12.5 and 2026.6.2. Every decoder tolerates a short payload
from older firmware by reading only what is present.
"""
import struct

# Arming-disable flag names by bit, from Betaflight master runtime_config.h.
# The FC reports its own count; the highest reported bit is always ARM_SWITCH,
# and bits a given firmware doesn't name show as "bit N". Releases append new
# flags before ARM_SWITCH, so the count trims the tail; the only renames are in
# ARMING_FLAGS_OLD (4.4 and earlier, API 1.45 and below).
ARMING_FLAGS = [
    "NO_GYRO", "FAILSAFE", "RX_FAILSAFE", "NOT_DISARMED", "BOXFAILSAFE",
    "RUNAWAY", "CRASH", "THROTTLE", "ANGLE", "BOOT_GRACE", "NOPREARM",
    "LOAD", "CALIBRATING", "CLI", "CMS_MENU", "BST", "MSP", "PARALYZE",
    "GPS", "RESC", "DSHOT_TELEM", "REBOOT_REQD", "DSHOT_BITBANG",
    "ACC_CAL", "MOTOR_PROTO", "CRASHFLIP", "ALTHOLD", "POSHOLD", "AUTOPILOT",
]

ARMING_FLAGS_OLD = {3: "BAD_RX", 20: "RPMFILTER"}
OLD_API = (1, 45)

# Firmware quadtop decodes. Others (INAV, EmuFlight, ...) share some MSP ids
# with different layouts, so their numbers would be wrong.
SUPPORTED_VARIANTS = ("BTFL",)

BATTERY_STATES = ["OK", "WARNING", "CRITICAL", "NOT_PRESENT", "INIT"]

SENSOR_BITS = ["ACC", "BARO", "MAG", "GPS", "RANGEFINDER", "GYRO", "OPTICALFLOW"]

# Betaflight gyroHardware_e / accelerationSensor_e (master, accgyro.h).
GYRO_NAMES = [
    "NONE", "DEFAULT", "MPU6050", "L3GD20", "MPU6000", "MPU6500", "MPU9250",
    "ICM20601", "ICM20602", "ICM20608G", "ICM20649", "ICM20689", "ICM42605",
    "ICM42688P", "BMI160", "BMI270", "LSM6DSO", "LSM6DSV16X", "IIM42653",
    "ICM45605", "ICM45686", "ICM40609D", "IIM42652", "LSM6DSK320X",
    "ICM42622P", "ICM42686P", "ICM56686", "BMI423", "VIRTUAL", "LSM6DSV32X",
]


def _u8(b, i):
    return b[i] if i < len(b) else None


def _u16(b, i):
    return struct.unpack_from("<H", b, i)[0] if i + 2 <= len(b) else None


def _s16(b, i):
    return struct.unpack_from("<h", b, i)[0] if i + 2 <= len(b) else None


def _u32(b, i):
    return struct.unpack_from("<I", b, i)[0] if i + 4 <= len(b) else None


def api_version(b):
    """(major, minor) from MSP_API_VERSION, e.g. (1, 46) for Betaflight 4.5."""
    return (b[1], b[2]) if len(b) >= 3 else None


def fc_variant(b):
    """'BTFL', 'INAV', 'EMUF', ... from MSP_FC_VARIANT."""
    return b[:4].decode("ascii", errors="replace")


def fc_version(b):
    """'2026.6.0-alpha' when the FC sends a release string, else 'x.y.z'."""
    if len(b) > 4 and b[3] == len(b) - 4:
        return b[4:].decode(errors="replace")
    return ".".join(str(x) for x in b[:3])


def board_info(b):
    """Board id, target name and manufacturer id from MSP_BOARD_INFO."""
    out = {"board_id": b[:4].decode(errors="replace")}
    i = 4 + 2 + 1  # hw revision u16, osd support u8
    i += 1  # comms capabilities u8
    n = _u8(b, i)
    if n is not None:
        out["target"] = b[i + 1:i + 1 + n].decode(errors="replace")
        i += 1 + n
        n = _u8(b, i)
        if n is not None:
            out["board_name"] = b[i + 1:i + 1 + n].decode(errors="replace")
            i += 1 + n
            n = _u8(b, i)
            if n is not None:
                out["manufacturer"] = b[i + 1:i + 1 + n].decode(errors="replace")
    return out


def build_info(b):
    """'May 15 2026 06:14:55 e92c108' from MSP_BUILD_INFO."""
    date, time_, rev = (b[0:11].decode(errors="replace"), b[11:19].decode(errors="replace"),
                        b[19:26].decode(errors="replace"))
    return f"{date} {time_} {rev}".strip()


def text(b):
    """MSP2_GET_TEXT reply: type u8, length u8, text."""
    return b[2:2 + b[1]].decode(errors="replace") if len(b) >= 2 else ""


def boxnames(b):
    return [n for n in b.decode(errors="replace").split(";") if n]


def mode_ranges(b, boxids, names):
    """Configured aux ranges: [{mode, aux, lo, hi}] with lo/hi in microseconds.

    Ranges reference modes by permanent id; boxids maps box index -> permanent
    id and names gives box index -> name.
    """
    perm_to_name = {pid: names[i] for i, pid in enumerate(boxids) if i < len(names)}
    out = []
    for i in range(0, len(b) - 3, 4):
        perm, aux, start, end = b[i:i + 4]
        if start >= end:
            continue  # unused slot
        out.append({"mode": perm_to_name.get(perm, f"#{perm}"), "aux": aux,
                    "lo": 900 + 25 * start, "hi": 900 + 25 * end})
    return out


def status_ex(b, api=None):
    """MSP_STATUS_EX: loop, load, sensors, active modes and arming blockers."""
    out = {
        "cycle_us": _u16(b, 0),
        "i2c_errors": _u16(b, 2),
        "sensors": [n for i, n in enumerate(SENSOR_BITS) if (_u16(b, 4) or 0) >> i & 1],
        "pid_profile": _u8(b, 10),
        "cpu_load": _u16(b, 11),
        "pid_profiles": _u8(b, 13),
        "rate_profile": _u8(b, 14),
    }
    mode_bits = _u32(b, 6) or 0
    extra = _u8(b, 15) or 0
    for k in range(extra):
        mode_bits |= (_u8(b, 16 + k) or 0) << (32 + 8 * k)
    out["mode_bits"] = mode_bits
    i = 16 + extra
    count, flags = _u8(b, i), _u32(b, i + 1)
    out["arming_flag_count"] = count
    out["arming_flags"] = flags
    out["arming_blockers"] = arming_blockers(flags, count, api) if flags is not None else []
    out["reboot_required"] = bool((_u8(b, i + 5) or 0) & 1)
    out["cpu_temp_c"] = _u16(b, i + 6)
    return out


def arming_blockers(flags, count, api=None):
    """Names of the set arming-disable bits, in bit order."""
    table = list(ARMING_FLAGS)
    if api is not None and api <= OLD_API:
        for bit, name in ARMING_FLAGS_OLD.items():
            table[bit] = name
    names = []
    for bit in range(32):
        if flags >> bit & 1:
            if count and bit == count - 1:
                names.append("ARM_SWITCH")
            elif bit < len(table) and (not count or bit < count - 1):
                names.append(table[bit])
            else:
                names.append(f"bit {bit}")
    return names


def armed(modes, mode_bits):
    """True when the ARM box is active. The bit is ARM's box index, not 0."""
    return "ARM" in modes and bool(mode_bits >> list(modes).index("ARM") & 1)


def active_modes(mode_bits, names):
    return [n for i, n in enumerate(names) if mode_bits >> i & 1]


def analog(b):
    """MSP_ANALOG: volts, mAh, RSSI 0..1023, amps."""
    v = _u16(b, 7)
    return {
        "vbat": v / 100 if v is not None else (_u8(b, 0) or 0) / 10,
        "mah": _u16(b, 1),
        "rssi": _u16(b, 3),
        "amps": (_s16(b, 5) or 0) / 100,
    }


def battery_state(b):
    st = _u8(b, 8)
    v = _u16(b, 9)
    return {
        "cells": _u8(b, 0),
        "capacity_mah": _u16(b, 1),
        "mah": _u16(b, 4),
        "amps": (_s16(b, 6) or 0) / 100,  # signed, like MSP_ANALOG
        "state": BATTERY_STATES[st] if st is not None and st < len(BATTERY_STATES) else st,
        "vbat": v / 100 if v is not None else (_u8(b, 3) or 0) / 10,
    }


def rc(b):
    return list(struct.unpack_from(f"<{len(b) // 2}H", b))


def attitude(b):
    """Roll and pitch in degrees, yaw heading; {} for a short reply."""
    if len(b) < 6:
        return {}
    return {"roll": _s16(b, 0) / 10, "pitch": _s16(b, 2) / 10, "yaw": _s16(b, 4)}


def motor(b):
    vals = list(struct.unpack_from(f"<{len(b) // 2}H", b))
    # Trailing zeros are motors that don't exist.
    while vals and vals[-1] == 0:
        vals.pop()
    return vals


def raw_imu(b):
    """acc, gyro, mag triples. A short reply reads as zeros for what's missing."""
    v = struct.unpack_from("<9h", bytes(b[:18]).ljust(18, b"\0"))
    return {"acc": v[0:3], "gyro": v[3:6], "mag": v[6:9]}


def pid(b):
    """P/I/D for roll, pitch, yaw, then level and mag."""
    axes = ["roll", "pitch", "yaw", "level", "mag"]
    return {axes[i // 3]: tuple(b[i:i + 3]) for i in range(0, min(len(b), 15), 3)}


def gyro_sensor(b):
    """MSP2_GYRO_SENSOR_ACTIVE: count u8, then one hardware id per gyro."""
    if not b:
        return []
    return [GYRO_NAMES[x] if x < len(GYRO_NAMES) else f"#{x}" for x in b[1:1 + b[0]]]


BLACKBOX_DEVICES = ["none", "flash", "sdcard", "serial"]


def dataflash_summary(b):
    """MSP_DATAFLASH_SUMMARY: flags u8, sectors u32, total u32, used u32."""
    flags = _u8(b, 0) or 0
    return {
        "ready": bool(flags & 1),
        "supported": bool(flags & 2),
        "sectors": _u32(b, 1) or 0,
        "total": _u32(b, 5) or 0,
        "used": _u32(b, 9) or 0,
    }


def dataflash_read(b):
    """MSP_DATAFLASH_READ reply: (address, data). Raises on compressed data,
    which quadtop never requests."""
    addr = _u32(b, 0)
    n = _u16(b, 4) or 0
    comp = _u8(b, 6)
    if comp:
        raise ValueError(f"unexpected compressed dataflash reply (method {comp})")
    return addr, bytes(b[7:7 + n])


def blackbox_config(b):
    dev = _u8(b, 1)
    return {
        "supported": bool(_u8(b, 0)),
        "device": BLACKBOX_DEVICES[dev] if dev is not None and dev < len(BLACKBOX_DEVICES) else dev,
        "rate_denom": _u8(b, 3),
        "p_ratio": _u16(b, 4),
        "sample_rate": _u8(b, 6),
    }
