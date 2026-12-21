"""Pulsar and ATK mice built on the CompX platform, through dongle or cable.

Ported from HaloBattery v1.18.0, providers/compx.py, pulsar.py and pulsar_models.py, MIT.
SET_REPORT for the ATK dongle 373b:1278 follows sdparklab/Voltide, MIT. See NOTICE.

Frames are 17 bytes on collection ff02:0002: report id 08, command, 14 argument bytes, and a
checksum that makes the whole frame add up to 55 (hex). Command 04 reads the power state: level
in byte 6, charging flag in byte 7, millivolts in bytes 8-9. Command 10 reads the paired
mouse's model: customer id in byte 6, model id in byte 7.
"""
import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass

import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened

log = logging.getLogger(__name__)

USAGE = (0xFF02, 0x0002)
REPORT_ID, LENGTH, CHECKSUM = 0x08, 17, 0x55
CMD_POWER, CMD_MODEL = 0x04, 0x10

PULSAR, ATK = 0x3710, 0x373B
PULSAR_DONGLE = 0x5406       # shared: only the mouse itself says which model it is
PULSAR_CUSTOMER = 87
REFUSES_WRITE = {(ATK, 0x1278)}


@dataclass(frozen=True)
class Mouse:
    key: str
    name: str
    label: str
    vid: int
    cable: int
    dongle: int
    models: tuple[int, ...] = ()    # Pulsar model ids; empty = the dongle id is enough


MICE = (
    Mouse("pulsar-x3", "Pulsar X3 CrazyLight", "X3", PULSAR, 0x3526, PULSAR_DONGLE,
          (19, 20, 102, 72, 73, 103)),
    Mouse("pulsar-xlite", "Pulsar Xlite CrazyLight", "XL", PULSAR, 0x3506, PULSAR_DONGLE,
          (17, 18, 116, 34, 71, 118)),
    # which dongle belongs to which mouse: tested by the owner, by switching one off
    Mouse("atk-f1", "ATK F1 V3 Ultimate+", "F1", ATK, 0x12A7, 0x1303),
    Mouse("atk-z1", "ATK Z1 Ultimate 2.0+", "Z1", ATK, 0x12B0, 0x1278),
)


def request(command):
    frame = bytes([REPORT_ID, command]).ljust(LENGTH - 1, b"\0")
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


class CompxProvider(Provider):
    def __init__(self):
        self._paired = {}               # path of a shared dongle -> (customer, model) seen there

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
                    reading = self._ask(dev, path, CMD_POWER, parse_power)
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
                continue
            if reading:
                return reading
        return NO_ANSWER

    @staticmethod
    def _is(mouse, model):
        return model[0] == PULSAR_CUSTOMER and model[1] in mouse.models

    def _ask(self, dev, path, command, parse):
        for _ in range(8):              # drop events that were already queued
            if not dev.read(LENGTH, 5):
                break
        data = request(command)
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
