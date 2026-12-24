"""Vaxee wireless mice (vendor 3057), through the dongle or the cable.

Ported from HaloBattery v1.18.0, providers/vaxee.py, MIT. See NOTICE.

A read is a 64-byte feature report on usage page ff05: 0e a5 <command> 01 01. About 100 ms
later the answer is in the same feature report, with the command echoed and the value in
byte 5. Command 0b is the level in 5 % steps, 10 the charging flag.

Settings: a write has 02 in byte 3 and its confirmation 03; byte 4 is the length and the data
starts at byte 5. Facts from OpenMouse, which tested them on this mouse and dongle (its AGPL code
was read, not copied).
"""
import logging
import time

import hid

from ..model import BatteryReading, Setting
from .base import NO_ANSWER, Found, Provider, Unavailable, log_raw, opened

log = logging.getLogger(__name__)

VID = 0x3057
USAGE_PAGE = 0xFF05
DONGLES = {0x1001, 0x1002, 0x2001, 0x2002}
REPORT_ID, HEADER, READ, WRITE, DONE = 0x0E, 0xA5, 0x01, 0x02, 0x03
CMD_LEVEL, CMD_CHARGING = 0x0B, 0x10
CMD_STAGE, CMD_DPI, CMD_RATE, CMD_TRACKING, CMD_LIFT_OFF, CMD_MODEL = 2, 4, 7, 8, 9, 0x0A
E1 = b"\x10\x10"             # the only model these settings are known for
RATES = {500: 1, 1000: 2, 2000: 3, 4000: 4}
STANDARD, COMPETITIVE = 0, 1
REPORT_LEN = 64
TRIES = 2                    # a sleeping mouse can ignore the first exchange


def request(command, data=b"\0", kind=READ):
    return bytes([REPORT_ID, HEADER, command, kind, len(data)] + list(data)).ljust(REPORT_LEN, b"\0")


def parse(reply, command):
    """The value of a reply to `command`, or None if it is not one."""
    if len(reply) < 6 or tuple(reply[:3]) != (REPORT_ID, HEADER, command):
        return None
    return reply[5]


class VaxeeProvider(Provider):
    configurable = frozenset({"vaxee"})

    def discover(self):
        infos = [d for d in hid.enumerate(VID) if d["usage_page"] == USAGE_PAGE]
        if not infos:
            return []
        infos.sort(key=lambda d: d["product_id"] in DONGLES)    # the cable first
        self._cables = {d["path"] for d in infos if d["product_id"] not in DONGLES}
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

    # ---- settings
    def settings(self, found, changes):
        for path in found.paths:
            try:
                with opened(path) as dev:
                    if self._get(dev, CMD_MODEL, bytes(2)):
                        return self._settings(dev, path in self._cables, changes)
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
        raise Unavailable("The mouse does not answer. Move it to wake it, then try again.")

    def _settings(self, dev, wired, changes):
        stage, now = self._read_settings(dev, wired)
        if not changes:
            return now
        old = {s.key: s.value for s in now}
        for s in now:
            if s.key in changes and changes[s.key] not in (s.choices or (False, True)):
                raise ValueError(f"{s.key} {changes[s.key]}")
        new = old | changes
        if new.keys() != old.keys():
            raise KeyError(changes)
        if new["tracking"] == STANDARD and new["rate"] > 1000:
            raise Unavailable("Standard tracking mode works up to 1000 Hz only, so nothing was "
                              "changed. Choose 1000 Hz or less, or Competitive.")
        log.info("before the change: %s", old)
        rate = [(CMD_RATE, [RATES[new["rate"]]])] if "rate" in changes else []
        frames = []
        if "dpi" in changes:        # selecting the stage again makes the sensor use its new DPI
            frames += [(CMD_DPI, bytes([stage]) + new["dpi"].to_bytes(2, "little")),
                       (CMD_STAGE, [stage])]
        if "lift_off" in changes:
            frames.append((CMD_LIFT_OFF, [new["lift_off"]]))
        if new["tracking"] == STANDARD:     # which must never meet a rate above 1000 Hz
            frames += rate
        if {"tracking", "motion_sync"} & changes.keys():
            frames.append((CMD_TRACKING, [(1 if new["tracking"] else 2) + 2 * new["motion_sync"]]))
        if new["tracking"] == COMPETITIVE:
            frames += rate
        for command, data in frames:
            if not self._exchange(dev, request(command, bytes(data), WRITE), DONE):
                raise Unavailable("The mouse did not confirm the change. "
                                  "Close this window and open it again to see its settings.")
        return self._read_settings(dev, wired)[1]

    def _read_settings(self, dev, wired):
        """(active DPI stage, list of Setting). Raises if anything is not as expected."""
        model = self._get(dev, CMD_MODEL, bytes(2))
        stage = self._get(dev, CMD_STAGE, bytes(1))
        dpi = stage and self._get(dev, CMD_DPI, stage + bytes(2))
        rate, tracking, lift_off = (self._get(dev, command, bytes(1)) for command in (
            CMD_RATE, CMD_TRACKING, CMD_LIFT_OFF))
        answers = model, stage, dpi, rate, tracking, lift_off
        if None in answers:
            raise Unavailable("The mouse stopped answering. Move it, then open this window again.")
        hz = {code: hz for hz, code in RATES.items()}.get(rate[0])
        if (model != E1 or not 1 <= stage[0] <= 4 or dpi[0] != stage[0] or not hz
                or not 1 <= tracking[0] <= 4 or lift_off[0] not in (1, 2)):
            log.warning("unknown settings: %s", [a.hex() for a in answers])
            raise Unavailable("The mouse's settings are not in the expected form, "
                              "so they cannot be changed. Details are in log.txt.")
        speed = int.from_bytes(dpi[1:], "little")
        modes = {STANDARD: "Standard", COMPETITIVE: "Competitive"}
        if wired:
            del modes[STANDARD]         # the mouse refuses it over the cable
        return stage[0], [
            Setting("dpi", "DPI", speed, tuple(sorted({*range(100, 26001, 50), speed})),
                    typed=True, hint="100 to 26000, in steps of 50"),
            Setting("rate", "Polling rate", hz, unit=" Hz",
                    choices=tuple(r for r in RATES if r <= max(1000 if wired else 4000, hz))),
            Setting("lift_off", "Lift-off distance", lift_off[0], (1, 2), ("Low", "High")),
            Setting("tracking", "Tracking mode", tracking[0] % 2, tuple(modes),
                    tuple(modes.values())),
            Setting("motion_sync", "Motion Sync", tracking[0] > 2)]

    def _get(self, dev, command, data):
        """The answer's data, as long as `data`; None if there is none."""
        reply = self._exchange(dev, request(command, data), READ)
        return reply[5:5 + len(data)] if reply and reply[4] == len(data) else None

    @staticmethod
    def _exchange(dev, report, kind):
        """The answer of this kind to this command, or None."""
        for attempt in range(3):        # the dongle can still hold the answer to another request
            if attempt:
                time.sleep(0.15)
            log_raw("sent", report[:10])
            if dev.send_feature_report(report) < 0:
                continue
            time.sleep(0.1)
            reply = bytes(dev.get_feature_report(REPORT_ID, REPORT_LEN))
            log_raw("received", reply[:12])
            if reply[:4] == bytes([REPORT_ID, HEADER, report[2], kind]):
                return reply
        return None
