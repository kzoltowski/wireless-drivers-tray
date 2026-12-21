"""Lemokey L3 keyboard, through the Lemokey Link dongle (362d:d030).

The request is the one documented for Keychron's 1K Link dongle (3434:d030), which has the
same product id, usage page 008c and report 51. Facts from HaloBattery 2.x docs/protocols.md,
"Keychron additions"; no code was taken from there.

Feature report 51 06 asks for the paired device; the answer is in the same report: 51 06 01,
vendor id in bytes 4-5, product id in 6-7, level in 11, charging flag in 12.
The dongle first announces the outcome as input report 54: e4 01 = answer ready, e4 00 = the
paired device did not answer (seen in Keychron's web launcher). Reading the answer without an
e4 01 fails.
"""
import time

import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened

VID, DONGLE = 0x362D, 0xD030
USAGE = (0x008C, 0x0001)
REPORT_ID, CMD_STATUS = 0x51, 0x06
REPORT_EVENT, READY = 0x54, bytes([0xE4, 0x01])
VENDORS = {0x362D, 0x3434}   # Lemokey, and Keychron, its parent brand


def parse(reply):
    if len(reply) < 13 or tuple(reply[:3]) != (REPORT_ID, CMD_STATUS, 0x01):
        return None
    if int.from_bytes(reply[4:6], "little") not in VENDORS or not 1 <= reply[11] <= 100:
        return None
    return BatteryReading(reply[11], charging=reply[12] == 1)


class LemokeyProvider(Provider):
    def discover(self):
        return [Found("lemokey-l3", "Lemokey L3", "", "keyboard", (d["path"],))
                for d in hid.enumerate(VID, DONGLE)
                if (d["usage_page"], d["usage"]) == USAGE][:1]

    def read_battery(self, found):
        with opened(found.paths[0]) as dev:
            data = bytes([REPORT_ID, CMD_STATUS]).ljust(21, b"\0")
            log_raw("sent", data)
            if dev.send_feature_report(data) < 0:
                raise OSError(f"request refused: {dev.error()}")
            end = time.monotonic() + 1
            while time.monotonic() < end:
                event = bytes(dev.read(33, 200))
                if not event or event[0] != REPORT_EVENT or event[1] != READY[0]:
                    continue
                log_raw("received", event[:4])
                if event[1:3] != READY:
                    break
                reply = bytes(dev.get_feature_report(REPORT_ID, 1001))
                log_raw("received", reply[:24])
                return parse(reply) or NO_ANSWER
        return NO_ANSWER
