"""Pulsar and ATK mice built on the CompX platform, through dongle or cable.

Ported from HaloBattery v1.18.0, providers/compx.py, pulsar.py and pulsar_models.py, MIT.
SET_REPORT for the ATK dongle 373b:1278 follows sdparklab/Voltide, MIT. See NOTICE.

Frames are 17 bytes on collection ff02:0002: report id 08, command, 14 argument bytes, and a
checksum that makes the whole frame add up to 55 (hex). Command 04 reads the power state: level
in byte 6, charging flag in byte 7, millivolts in bytes 8-9. Command 10 reads the paired
mouse's model: customer id in byte 6, model id in byte 7.

Settings live in the mouse's flash memory. Command 08 reads up to 10 bytes of it and 07 writes
them: address in bytes 3-4, length in byte 5, data from byte 6. Next to each one-byte value is
its check byte (55 minus the value). Command 03 goes around writes: byte 6 = 1 before, 0 after.
Long range mode is not in that memory: command 17 reads it and 16 sets it, both in byte 6.
Protocol facts from OpenMouse (its AGPL code was read, not copied); see NOTES.md.
"""
import ctypes
import logging
import time
from ctypes import wintypes
from collections.abc import Callable
from dataclasses import dataclass, field

import hid

from ..model import BatteryReading, Setting
from .base import NO_ANSWER, Found, Provider, Unavailable, log_raw, opened

log = logging.getLogger(__name__)

USAGE = (0xFF02, 0x0002)
REPORT_ID, LENGTH, CHECKSUM = 0x08, 17, 0x55
CMD_POWER, CMD_MODEL = 0x04, 0x10
CMD_CONTROL, CMD_WRITE, CMD_READ = 0x03, 0x07, 0x08
CMD_SET_RANGE, CMD_RANGE = 0x16, 0x17

PULSAR, ATK = 0x3710, 0x373B
PULSAR_DONGLE = 0x5406       # shared: only the mouse itself says which model it is
PULSAR_CUSTOMER = 87
REFUSES_WRITE = {(ATK, 0x1278)}


def request(command, arguments=b""):
    frame = (bytes([REPORT_ID, command]) + arguments).ljust(LENGTH - 1, b"\0")
    return frame + bytes([(CHECKSUM - sum(frame)) & 0xFF])


def valid(reply, command):
    return (len(reply) >= LENGTH and reply[0] == REPORT_ID and reply[1] == command
            and sum(reply[:LENGTH]) & 0xFF == CHECKSUM)


def parse_power(reply):
    if not valid(reply, CMD_POWER) or reply[6] > 100:
        return None
    return BatteryReading(reply[6], charging=reply[7] != 0)


def parse_model(reply):
    """(customer id, model id), or None."""
    if not valid(reply, CMD_MODEL) or reply[2] != 0 or reply[5] < 2:
        return None
    return reply[6], reply[7]


def with_check(data):
    return bytes(data) + bytes([(CHECKSUM - sum(data)) & 0xFF])


def signed(byte):
    return byte - 256 if byte > 127 else byte


# ---- DPI, one record per stage
def encode_pulsar_dpi(dpi):
    if dpi > 30000:
        raw, mode = (dpi // 2 - 10050) // 50, 3
    elif dpi > 10000:
        raw, mode = (dpi - 10050) // 50, 2
    else:
        raw, mode = dpi // 10 - 1, 0
    half = raw >> 8 << 2 | mode                 # the same for the x and the y axis
    return with_check([raw & 0xFF, raw & 0xFF, half << 4 | half])


def decode_pulsar_dpi(data):
    """None if the record is damaged or differs between the axes; also below."""
    if with_check(data[:3]) != data or data[0] != data[1] or data[2] >> 4 != data[2] & 15:
        return None
    dpi = ((data[2] & 0x0C) << 6 | data[0]) + 1
    dpi = dpi * 50 + 10000 if data[2] & 2 else dpi * 10
    return dpi * 2 if data[2] & 1 else dpi


def encode_atk_dpi(dpi):
    return with_check((dpi - 1).to_bytes(2, "little") * 2 + b"\0")


def decode_atk_dpi(data):
    if with_check(data[:5]) != data or data[:2] != data[2:4] or data[4] not in (0, 0x11):
        return None
    dpi = int.from_bytes(data[:2], "little") + 1
    return dpi * 2 if data[4] else dpi


# ---- settings: where they are in the mouse's memory
@dataclass(frozen=True)
class Layout:
    blocks: tuple[tuple[int, int], ...]         # (start, end) of the memory to read
    dpi: int                                    # address of the first stage
    dpi_size: int
    decode_dpi: Callable
    encode_dpi: Callable
    dpis: tuple[int, ...]
    dpi_hint: str
    lift_offs: dict[int, str]
    switches: dict[str, tuple[str, int]]
    sampling: dict[int, str] = field(default_factory=dict)
    control: bool = True                        # writes go between two CMD_CONTROL


RATE, STAGE, LIFT_OFF = 0, 4, 10
SENSOR, SAMPLING = 181, 185                     # ATK: a row of three values, the last is the rate
ROTATION, COMMON_END = 189, 193                 # signed degrees, then an on/off switch
RATES = {125: 8, 250: 4, 500: 2, 1000: 1, 2000: 16, 4000: 32, 8000: 64}

PULSAR_LAYOUT = Layout(
    ((0, COMMON_END),), 12, 4, decode_pulsar_dpi, encode_pulsar_dpi,
    (*range(50, 10001, 10), *range(10050, 30001, 50), *range(30100, 32001, 100)),
    "50 to 32000, in steps of 10 (50 above 10000, 100 above 30000)",
    {3: "Low", 1: "Medium", 2: "High"},
    {"motion_sync": ("Motion Sync", 171), "angle_snap": ("Angle snapping", 175),
     "ripple": ("Ripple control", 177), "performance": ("Performance mode", 181)})
# ATK's PAW3955 mice. The four-byte stages at 12 are leftovers there. Named as in ATK Hub.
ATK_LAYOUT = Layout(
    ((0, COMMON_END), (6912, 6960)), 6912, 6, decode_atk_dpi, encode_atk_dpi,
    tuple(range(50, 40001, 10)), "50 to 40000, in steps of 10",
    {code: f"{(code + 6) / 10} mm" for code in range(1, 12)},
    {"motion_sync": ("Movement synchronization", 171),
     "angle_snap": ("Straight line correction", 175), "ripple": ("Ripple correction", 177)},
    {0: "Basic", 1: "Shard", 2: "Shard MAX"}, control=False)


def dpi_address(memory, layout):
    stage = memory[STAGE]
    if stage < 8 and with_check([stage]) == memory[STAGE:STAGE + 2]:
        return layout.dpi + layout.dpi_size * stage
    return None


def parse_settings(memory, layout, max_rate=8000):
    """List of Setting, or None if anything is not as expected: then nothing may be written."""
    def value(address):
        data = memory[address:address + 2]
        return data[0] if with_check(data[:1]) == data else None

    address = dpi_address(memory, layout)
    dpi = layout.decode_dpi(memory[address:address + layout.dpi_size]) if address else None
    rate = {code: rate for rate, code in RATES.items()}.get(value(RATE))
    lift_off, sampling = value(LIFT_OFF), value(SAMPLING)
    switches = {key: value(at) for key, (_, at) in layout.switches.items()}
    rotation = value(ROTATION), value(ROTATION + 2)
    if (not dpi or not rate or lift_off not in layout.lift_offs
            or not {0, 1}.issuperset(switches.values())):
        return None
    settings = [
        Setting("dpi", "DPI", dpi, layout.dpis, typed=True, hint=layout.dpi_hint),
        Setting("rate", "Polling rate", rate, unit=" Hz",
                choices=tuple(r for r in RATES if r <= max(max_rate, rate))),
        Setting("lift_off", "Lift-off distance", lift_off, tuple(layout.lift_offs),
                tuple(layout.lift_offs.values()))]
    if sampling in layout.sampling:
        settings.append(Setting("sampling", "Sensor sampling rate", sampling,
                                tuple(layout.sampling), tuple(layout.sampling.values())))
    if None not in rotation:
        settings.append(Setting("rotation", "Rotation", signed(rotation[0]) if rotation[1] else 0,
                                tuple(range(-30, 31)), unit="°", typed=True,
                                hint="-30 to 30 degrees"))
    return settings + [Setting(key, label, switches[key] == 1)
                       for key, (label, _) in layout.switches.items()]


def writes(memory, layout, changes):
    """[(address, bytes)] for the changes. Raises for a value the mouse does not know."""
    choices = {s.key: s.choices or (False, True) for s in parse_settings(memory, layout)}
    result = []
    for key, value in changes.items():
        if value not in choices[key]:
            raise ValueError(f"{key} {value}")
        if key == "dpi":
            result.append((dpi_address(memory, layout), layout.encode_dpi(value)))
        elif key == "rate":
            result.append((RATE, with_check([RATES[value]])))
        elif key == "lift_off":
            result.append((LIFT_OFF, with_check([value])))
        elif key == "sampling":     # the whole row, as ATK Hub does
            result.append((SENSOR, memory[SENSOR:SAMPLING] + with_check([value])))
        elif key == "rotation":
            result.append((ROTATION, with_check([value & 0xFF]) + with_check([1])))
        else:
            result.append((layout.switches[key][1], with_check([int(value)])))
    return result


@dataclass(frozen=True)
class Mouse:
    key: str
    name: str
    label: str
    vid: int
    cable: int
    dongle: int
    models: tuple[int, ...] = ()    # Pulsar model ids; empty = the dongle id is enough
    settings: Layout | None = None


MICE = (
    Mouse("pulsar-x3", "Pulsar X3 CrazyLight", "X3", PULSAR, 0x3526, PULSAR_DONGLE,
          (19, 20, 102, 72, 73, 103), PULSAR_LAYOUT),
    Mouse("pulsar-xlite", "Pulsar Xlite CrazyLight", "XL", PULSAR, 0x3506, PULSAR_DONGLE,
          (17, 18, 116, 34, 71, 118), PULSAR_LAYOUT),
    # which dongle belongs to which mouse: tested by the owner, by switching one off
    Mouse("atk-f1", "ATK F1 V3 Ultimate+", "F1", ATK, 0x12A7, 0x1303, settings=ATK_LAYOUT),
    Mouse("atk-z1", "ATK Z1 Ultimate 2.0+", "Z1", ATK, 0x12B0, 0x1278, settings=ATK_LAYOUT),
)


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateFileW.restype = ctypes.c_void_p
_kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.c_void_p]
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_hid = ctypes.WinDLL("hid", use_last_error=True)
_hid.HidD_SetOutputReport.argtypes = [ctypes.c_void_p, ctypes.c_char_p, wintypes.ULONG]
_hid.HidD_SetOutputReport.restype = ctypes.c_ubyte


def set_output_report(path, data):
    """Send an output report as SET_REPORT, which the hid module does not offer."""
    handle = _kernel32.CreateFileW(path.decode(), 0xC0000000, 3, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return bool(_hid.HidD_SetOutputReport(handle, data, len(data)))
    finally:
        _kernel32.CloseHandle(handle)


def memory_arguments(address, data):
    return bytes([0, address >> 8, address & 0xFF, len(data)]) + data


def accepted(reply):
    """The reply, if its status byte says the command was accepted."""
    return reply if reply[2] == 0 else None


class CompxProvider(Provider):
    configurable = frozenset(m.key for m in MICE if m.settings)

    def __init__(self):
        self._paired = {}               # path of a shared dongle -> (customer, model) seen there
        self._ranged = set()            # paths where long range mode was answered

    def discover(self):
        infos = [d for vid in (PULSAR, ATK) for d in hid.enumerate(vid)
                 if (d["usage_page"], d["usage"]) == USAGE]
        found = []
        for mouse in MICE:
            def paths(pid):
                return [d["path"] for d in infos
                        if (d["vendor_id"], d["product_id"]) == (mouse.vid, pid)]
            both = paths(mouse.cable) + paths(mouse.dongle)     # the cable first
            if both:
                found.append(Found(mouse.key, mouse.name, mouse.label, "mouse", tuple(both)))
        self._ids = {d["path"]: (d["vendor_id"], d["product_id"]) for d in infos}
        return found

    def read_battery(self, found):
        return self._with_mouse(found, lambda dev, path: self._ask(
            dev, path, CMD_POWER, parse_power)) or NO_ANSWER

    def _with_mouse(self, found, action):
        """action(dev, path) on the connection that reaches this mouse; None if none does."""
        mouse = next(m for m in MICE if m.key == found.key)
        for path in found.paths:
            shared = bool(mouse.models) and self._ids[path][1] == mouse.dongle
            seen = self._paired.get(path)
            if shared and seen and not self._is(mouse, seen):
                continue                # the other mouse's dongle
            try:
                with opened(path) as dev:
                    if shared:
                        model = self._ask(dev, path, CMD_MODEL, parse_model)
                        if model:
                            self._paired[path] = model
                        if not model or not self._is(mouse, model):
                            continue
                    result = action(dev, path)
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
                continue
            if result:
                return result
        return None

    def settings(self, found, changes):
        layout = next(m.settings for m in MICE if m.key == found.key)
        for _ in range(2):              # None = no answer before anything was written
            settings = self._with_mouse(
                found, lambda dev, path: self._settings(dev, path, layout, changes))
            if settings:
                return settings
        raise Unavailable("The mouse does not answer. Move it to wake it, then try again.")

    def _settings(self, dev, path, layout, changes):
        # over the cable the mouse is a normal 1000 Hz USB device
        wired = any(self._ids[path] == (m.vid, m.cable) for m in MICE)
        max_rate = 1000 if wired else 8000
        memory = self._read_memory(dev, path, layout)
        if memory is None:
            return None
        settings = parse_settings(memory, layout, max_rate)
        if settings is None:
            log.warning("unknown settings: %s", self._dump(memory, layout))
            raise Unavailable("The mouse's settings are not in the expected form, "
                              "so nothing was changed. Details are in log.txt.")
        # the radio's, so not over the cable, and only where the mouse knows the question
        long_range = None if wired else self._long_range(dev, path)
        if not changes:
            return settings + ([long_range] if long_range else [])
        log.info("before the change: %s, long range: %s", self._dump(memory, layout),
                 long_range and long_range.value)
        stored = {key: value for key, value in changes.items() if key != "long_range"}
        frames = writes(memory, layout, stored)
        if len(stored) < len(changes) and not long_range:
            raise Unavailable("The mouse did not answer about long range mode, "
                              "so nothing was changed. Try again.")
        if frames:
            self._write(dev, path, layout, frames)
        if len(stored) < len(changes):
            # an unanswered command is no failure: what counts is what the mouse reports below
            self._try(dev, path, CMD_SET_RANGE,
                      bytes([0, 0, 0, 10, bool(changes["long_range"])]), accepted)
            time.sleep(0.1)
        memory = self._read_memory(dev, path, layout)
        settings = memory and parse_settings(memory, layout, max_rate)
        if long_range:
            long_range = self._long_range(dev, path)
        if not settings or path in self._ranged and not long_range:
            raise Unavailable("The change was sent, but the mouse did not answer afterwards. "
                              "Close this window and open it again to see its settings.")
        return settings + ([long_range] if long_range else [])

    def _long_range(self, dev, path):
        reply = self._try(dev, path, CMD_RANGE, b"", lambda r: (
            r if accepted(r) and r[5] >= 1 and r[6] <= 1 else None))
        if not reply:
            return None
        self._ranged.add(path)
        return Setting("long_range", "Long range mode", reply[6] == 1)

    def _write(self, dev, path, layout, frames):
        try:
            if layout.control:
                self._control(dev, path, True)
            for address, data in frames:
                if not self._try(dev, path, CMD_WRITE, memory_arguments(address, data), accepted):
                    raise Unavailable("The mouse did not confirm the change. "
                                      "Close this window and open it again to see its settings.")
        finally:
            if layout.control:
                self._control(dev, path, False)

    def _control(self, dev, path, on):
        """Tell the dongle that settings are about to be written, or that it is over."""
        for _ in range(20):
            reply = self._try(dev, path, CMD_CONTROL, bytes([0, 0, 0, 0, on]), accepted)
            if reply and reply[10] != 1:        # 1 = busy
                if on and reply[6] != 1:
                    break
                return
            if not reply:
                break
            time.sleep(0.01)
        if on:
            raise Unavailable("The mouse is not ready, so nothing was changed. "
                              "Move it to wake it, then try again.")

    @staticmethod
    def _dump(memory, layout):
        return ", ".join(f"{start}: {memory[start:end].hex()}" for start, end in layout.blocks)

    def _read_memory(self, dev, path, layout):
        """The layout's blocks at their addresses, FF in between; None without an answer."""
        memory = bytearray(b"\xff" * layout.blocks[-1][1])
        for start, end in layout.blocks:
            for address in range(start, end, 10):
                count = min(10, end - address)
                arguments = memory_arguments(address, bytes(count))
                reply = self._try(dev, path, CMD_READ, arguments, lambda r: (
                    r if accepted(r) and r[3:6] == arguments[1:4] else None))
                if not reply:
                    return None
                memory[address:address + count] = reply[6:6 + count]
        return bytes(memory)

    def _try(self, dev, path, command, arguments, parse):
        """Like _ask(), up to three times: replies get lost while the mouse is moving."""
        for _ in range(3):
            result = self._ask(dev, path, command, lambda r: (
                parse(r) if valid(r, command) else None), arguments)
            if result:
                return result
        return None

    @staticmethod
    def _is(mouse, model):
        return model[0] == PULSAR_CUSTOMER and model[1] in mouse.models

    def _ask(self, dev, path, command, parse, arguments=b""):
        for _ in range(8):              # drop events that were already queued
            if not dev.read(LENGTH, 5):
                break
        data = request(command, arguments)
        log_raw("sent", data)
        sent = self._ids[path] not in REFUSES_WRITE and dev.write(data) >= 0
        if not sent and not set_output_report(path, data):
            log.debug("    refused")
            return None
        for _ in range(4):              # the mouse also sends events here
            reply = bytes(dev.read(LENGTH, 350))
            log_raw("received", reply)
            if not reply:
                return None
            result = parse(reply)
            if result is not None:
                return result
        return None
