"""What every provider implements, and shared HID helpers."""
import logging
from contextlib import contextmanager
from dataclasses import dataclass

import hid

from ..model import BatteryReading

log = logging.getLogger(__name__)

NO_ANSWER = BatteryReading(None, connected=False)


@dataclass(frozen=True)
class Found:
    """A device that is plugged in, by dongle or cable."""
    key: str                 # stable across dongle and cable, so one device keeps one icon
    name: str
    label: str               # two characters for the icon; empty = symbol for `kind`
    kind: str                # mouse / headset / keyboard
    paths: tuple[bytes, ...]  # HID collections to ask, in order


class Provider:
    def discover(self) -> list[Found]:
        """List what is plugged in. Must not send anything to a device."""
        raise NotImplementedError

    def read_battery(self, found: Found) -> BatteryReading:
        """Ask the device. Return NO_ANSWER when it is asleep or off."""
        raise NotImplementedError


@contextmanager
def opened(path):
    """Open a HID collection for one exchange only; never kept between polls."""
    dev = hid.device()
    dev.open_path(path)
    try:
        yield dev
    finally:
        dev.close()


def log_raw(what, data):
    """Raw traffic, shown by --diag."""
    log.debug("    %-14s %s", what, bytes(data).hex(" ") if data else "(nothing)")
