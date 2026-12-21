"""HyperX Cloud III S Wireless, through its dongle.

Ported from HaloBattery v1.18.0, providers/hyperx_cloud3s.py, MIT (protocol from
LennardKittner/HyperHeadset). See NOTICE.

A read is a 64-byte output report 0c 02 03 01 00 <command>; the answer is input report 0c with
the command in byte 5 and the value in byte 6. Byte 3 = 01 means read; 00 would set a value
and is never sent.
"""
import time

import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened

VID, PIDS = 0x03F0, {0x06BE, 0x02CC}
USAGE = (0x01C0, 0x0001)     # the only collection with 64-byte reports
REPORT_ID, LENGTH = 0x0C, 64
CMD_LEVEL, CMD_CHARGING = 0x06, 0x48


def request(command):
    return bytes([REPORT_ID, 0x02, 0x03, 0x01, 0x00, command]).ljust(LENGTH, b"\0")


def parse(reply, command):
    if len(reply) < 7 or reply[0] != REPORT_ID or reply[5] != command or reply[6] == 0xFF:
        return None
    return reply[6]


class HyperXProvider(Provider):
    def discover(self):
        return [Found("hyperx", "HyperX Cloud III S", "", "headset", (d["path"],))
                for d in hid.enumerate(VID)
                if d["product_id"] in PIDS and (d["usage_page"], d["usage"]) == USAGE][:1]

    def read_battery(self, found):
        with opened(found.paths[0]) as dev:
            level = self._ask(dev, CMD_LEVEL)
            if level is None or level > 100:
                return NO_ANSWER
            # 0 = no, 1 = charging, 2 = full, on the cable
            return BatteryReading(level, charging=self._ask(dev, CMD_CHARGING) in (1, 2))

    def _ask(self, dev, command):
        data = request(command)
        log_raw("sent", data[:8])
        if dev.write(data) < 0:
            raise OSError(f"request refused: {dev.error()}")
        end = time.monotonic() + 1
        while time.monotonic() < end:
            reply = bytes(dev.read(LENGTH, 200))
            if reply:
                log_raw("received", reply[:16])
                value = parse(reply, command)
                if value is not None:
                    return value
        return None
