"""Razer DeathAdder V3 Pro, through dongle or cable.

Ported from HaloBattery v1.18.0, providers/razer.py, MIT (protocol from OpenRazer). See NOTICE.

A 90-byte feature report, report id 0: status, transaction id 1f, ..., size, class, command,
arguments, and in byte 88 the XOR of bytes 2-87. Class 07 command 80 reads the level (0-255),
84 the charging flag. Synapse uses the same report, so replies to other commands are skipped.
"""
import logging
import time

import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened

log = logging.getLogger(__name__)

VID = 0x1532
CABLES, DONGLES = {0x00B6, 0x00C2}, {0x00B7, 0x00C3}
TRANSACTION, CLASS_POWER, CMD_LEVEL, CMD_CHARGING = 0x1F, 0x07, 0x80, 0x84
BUSY, OK = 0x01, 0x02


def request(command):
    data = bytearray(90)
    data[1], data[5], data[6], data[7] = TRANSACTION, 0x02, CLASS_POWER, command
    for b in data[2:88]:
        data[88] ^= b
    return bytes(data)


class RazerProvider(Provider):
    def discover(self):
        infos = [d for d in hid.enumerate(VID)
                 if d["product_id"] in CABLES | DONGLES and d["interface_number"] == 0
                 and (d["usage_page"], d["usage"]) == (0x0001, 0x0002)]
        infos.sort(key=lambda d: d["product_id"] in DONGLES)    # the cable first
        if not infos:
            return []
        return [Found("razer-dav3pro", "Razer DeathAdder V3 Pro", "DA", "mouse",
                      tuple(d["path"] for d in infos))]

    def read_battery(self, found):
        for path in found.paths:
            try:
                with opened(path) as dev:
                    level = self._ask(dev, CMD_LEVEL)
                    if level is not None:
                        return BatteryReading(round(level / 255 * 100),
                                              charging=bool(self._ask(dev, CMD_CHARGING)))
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
        return NO_ANSWER

    def _ask(self, dev, command):
        data = request(command)
        for _ in range(3):              # another app's request can replace ours
            log_raw("sent", data[:10])
            if dev.send_feature_report(b"\0" + data) < 0:
                raise OSError(f"request refused: {dev.error()}")
            for _ in range(4):
                time.sleep(0.08)
                reply = bytes(dev.get_feature_report(0, 91))[1:]
                log_raw("received", reply[:12])
                if len(reply) < 90 or reply[0] == BUSY:
                    continue
                if reply[6:8] == data[6:8]:
                    return reply[9] if reply[0] == OK else None
        return None
