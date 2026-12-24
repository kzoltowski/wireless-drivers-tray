"""Razer DeathAdder V3 Pro, through dongle or cable.

Ported from HaloBattery v1.18.0, providers/razer.py, MIT (protocol from OpenRazer). See NOTICE.

A 90-byte feature report, report id 0: status, transaction id 1f, ..., size, class, command,
arguments, and in byte 88 the XOR of bytes 2-87. Class 07 command 80 reads the level (0-255),
84 the charging flag. Synapse uses the same report, so replies to other commands are skipped.

Settings: class 04 command 05 is the DPI, class 00 command 05 the polling rate; with 80 added to
the command they are read. OpenMouse tested both on this model (facts only, no code copied).
Lift-off follows razerctl, written for this model (https://github.com/h0tc0d3/razerctl): class 0b
command 85 reads the mode (1 = one of three levels, 4 = separate lift-off and landing) and the
level as its third and fourth argument, 0b sets a level, and 03 leaves mode 4.
"""
import logging
import time

import hid

from ..model import BatteryReading, Setting
from .base import NO_ANSWER, Found, Provider, Unavailable, log_raw, opened

log = logging.getLogger(__name__)

VID = 0x1532
CABLES, DONGLES = {0x00B6, 0x00C2}, {0x00B7, 0x00C3}
TRANSACTION, CLASS_POWER, CMD_LEVEL, CMD_CHARGING = 0x1F, 0x07, 0x80, 0x84
CLASS_RATE, CLASS_DPI, CMD_VALUE, READ = 0x00, 0x04, 0x05, 0x80
STORED = 1                      # the DPI kept in the mouse, not the one until it is switched off
RATES = {125: 8, 500: 2, 1000: 1}
CLASS_SENSOR, CMD_SENSOR, CMD_MODE = 0x0B, 0x0B, 0x03
LEVELS, SEPARATE = 1, 4
CUSTOM = -1                     # set in Synapse; it can be left here, but not chosen
LIFT_OFFS = {0: "Low", 1: "Medium", 2: "High"}
BUSY, OK = 0x01, 0x02


def request(command, group=CLASS_POWER, arguments=bytes(2)):
    data = bytearray(90)
    data[1], data[5], data[6], data[7] = TRANSACTION, len(arguments), group, command
    data[8:8 + len(arguments)] = arguments
    for b in data[2:88]:
        data[88] ^= b
    return bytes(data)


class RazerProvider(Provider):
    configurable = frozenset({"razer-dav3pro"})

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

    def settings(self, found, changes):
        for path in found.paths:
            try:
                with opened(path) as dev:
                    now = self._settings(dev)
                    if now and changes:
                        now = self._change(dev, now, changes)
                    if now:
                        return now
            except OSError as e:        # the other connection may still answer
                log.debug("    %s", e)
        raise Unavailable("The mouse does not answer. Move it to wake it, then try again.")

    def _settings(self, dev):
        dpi = self._exchange(dev, request(CMD_VALUE | READ, CLASS_DPI, bytes([STORED]) + bytes(6)))
        rate = dpi and self._exchange(dev, request(CMD_VALUE | READ, CLASS_RATE, bytes(1)))
        if not rate:
            return None
        hz = {code: hz for hz, code in RATES.items()}.get(rate[0])
        x, y = int.from_bytes(dpi[1:3], "big"), int.from_bytes(dpi[3:5], "big")
        if x != y or not 100 <= x <= 30000 or not hz:
            log.warning("unknown settings: %s %s", dpi[:7].hex(), rate[:1].hex())
            raise Unavailable("The mouse's settings are not in the expected form, "
                              "so they cannot be changed. Details are in log.txt.")
        settings = [
            Setting("dpi", "DPI", x, tuple(sorted({*range(100, 30001, 50), x})), typed=True,
                    hint="100 to 30000, in steps of 50"),
            Setting("rate", "Polling rate", hz, tuple(RATES), unit=" Hz")]
        lift_off = self._exchange(dev, request(CMD_VALUE | READ, CLASS_SENSOR, bytes(5)))
        mode, level = lift_off[2:4] if lift_off else (None, None)
        names = dict(LIFT_OFFS)
        if mode == SEPARATE:
            level = CUSTOM
            names[CUSTOM] = f"Custom {lift_off[4] + 1}/{lift_off[5] + 1}"
        if mode in (LEVELS, SEPARATE) and level in names:
            settings.append(Setting("lift_off", "Lift-off distance", level,
                                    tuple(names), tuple(names.values())))
        return settings

    def _change(self, dev, now, changes):
        choices = {s.key: s.choices for s in now}
        for key, value in changes.items():
            if value not in choices[key]:
                raise ValueError(f"{key} {value}")
        log.info("before the change: %s", {s.key: s.value for s in now})
        frames = []
        if "dpi" in changes:
            frames.append(request(CMD_VALUE, CLASS_DPI, bytes([STORED]) + (
                changes["dpi"].to_bytes(2, "big") * 2) + bytes(2)))
        if "rate" in changes:
            frames.append(request(CMD_VALUE, CLASS_RATE, bytes([RATES[changes["rate"]]])))
        if changes.get("lift_off", CUSTOM) != CUSTOM:
            if CUSTOM in choices["lift_off"]:
                frames.append(request(CMD_MODE, CLASS_SENSOR, bytes([0, 4, 40])))
            frames.append(request(CMD_SENSOR, CLASS_SENSOR,
                                  bytes([0, 4, LEVELS, changes["lift_off"]])))
        for frame in frames:
            if not self._exchange(dev, frame):
                raise Unavailable("The mouse did not confirm the change. "
                                  "Close this window and open it again to see its settings.")
        time.sleep(0.2)                 # a new rate restarts the radio link
        settings = self._settings(dev)
        if not settings or len(settings) < len(now):
            raise Unavailable("The change was sent, but the mouse did not answer afterwards. "
                              "Close this window and open it again to see its settings.")
        return settings

    def _ask(self, dev, command):
        arguments = self._exchange(dev, request(command))
        return arguments and arguments[1]

    def _exchange(self, dev, data):
        """The arguments of the reply, or None without one or if the mouse refused."""
        for _ in range(3):              # another app's request can replace ours
            log_raw("sent", data[:16])
            if dev.send_feature_report(b"\0" + data) < 0:
                raise OSError(f"request refused: {dev.error()}")
            for _ in range(4):
                time.sleep(0.08)
                reply = bytes(dev.get_feature_report(0, 91))[1:]
                log_raw("received", reply[:16])
                if len(reply) < 90 or reply[0] == BUSY:
                    continue
                if reply[6:8] == data[6:8]:
                    return reply[8:88] if reply[0] == OK else None
        return None
