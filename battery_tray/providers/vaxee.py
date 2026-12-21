"""Vaxee wireless mice (vendor 3057), through the dongle or the cable.

Ported from HaloBattery v1.18.0, providers/vaxee.py, MIT. See NOTICE.

A read is a 64-byte feature report on usage page ff05: 0e a5 <command> 01 01. About 100 ms
later the answer is in the same feature report, with the command echoed and the value in
byte 5. Command 0b is the level in 5 % steps, 10 the charging flag.
"""
import logging
import time

import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened

log = logging.getLogger(__name__)

VID = 0x3057
USAGE_PAGE = 0xFF05
DONGLES = {0x1001, 0x1002, 0x2001, 0x2002}
REPORT_ID, HEADER, READ = 0x0E, 0xA5, 0x01
CMD_LEVEL, CMD_CHARGING = 0x0B, 0x10
REPORT_LEN = 64
TRIES = 2                    # a sleeping mouse can ignore the first exchange


def request(command):
    return bytes([REPORT_ID, HEADER, command, READ, 0x01]).ljust(REPORT_LEN, b"\0")


def parse(reply, command):
    """The value of a reply to `command`, or None if it is not one."""
    if len(reply) < 6 or tuple(reply[:3]) != (REPORT_ID, HEADER, command):
        return None
    return reply[5]


class VaxeeProvider(Provider):
    def discover(self):
        infos = [d for d in hid.enumerate(VID) if d["usage_page"] == USAGE_PAGE]
        if not infos:
            return []
        infos.sort(key=lambda d: d["product_id"] in DONGLES)    # the cable first
        return [Found("vaxee", "Vaxee E1 Wireless", "E1", "mouse",
                      tuple(d["path"] for d in infos))]

    def read_battery(self, found):
        best = NO_ANSWER
        for path in found.paths:
            try:
                reading = self._read(path)
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
                continue
            if reading.charging:
                return reading
            if not best.connected:
                best = reading
        return best

    def _read(self, path):
        with opened(path) as dev:
            for attempt in range(TRIES):
                if attempt:
                    time.sleep(0.3)
                level = self._ask(dev, CMD_LEVEL)
                if level is None or level > 20:
                    continue
                return BatteryReading(level * 5, charging=bool(self._ask(dev, CMD_CHARGING)))
        return NO_ANSWER

    def _ask(self, dev, command):
        data = request(command)
        log_raw("sent", data[:8])
        if dev.send_feature_report(data) < 0:
            log.debug("    refused: %s", dev.error())
            return None
        time.sleep(0.1)
        reply = dev.get_feature_report(REPORT_ID, REPORT_LEN)
        log_raw("received", reply[:16])
        return parse(reply, command)
