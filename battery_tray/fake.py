"""Made-up readings, so the visuals can be reviewed without touching hardware."""
import threading
from dataclasses import replace
from datetime import datetime, timedelta

from .model import BatteryReading as R, Device
from .providers import compx

CONFIGURABLE = frozenset({"fake:x3"})
_settings = compx.parse_settings(bytes.fromhex(         # as read from the owner's X3
    "104501540055005500550253" + "6363008f" * 8).ljust(169, b"\0")
    + bytes.fromhex("045100551e3700550154005500551e3700550a4bff560154"), compx.PULSAR_LAYOUT)


def configure(_key, changes, done):
    _settings[:] = [replace(s, value=changes.get(s.key, s.value)) for s in _settings]
    threading.Timer(0.4, done, [list(_settings)]).start()


def devices():
    now = datetime.now()
    return [
        Device("fake:x3", "Pulsar X3 CrazyLight", "X3", "mouse", R(88), now),
        Device("fake:xl", "Pulsar Xlite CrazyLight", "XL", "mouse", R(27), now),
        Device("fake:f1", "ATK F1 V3 Ultimate+", "F1", "mouse", R(61, charging=True), now),
        Device("fake:z1", "ATK Z1 Ultimate 2.0+", "Z1", "mouse", R(9), now),
        Device("fake:da", "Razer DeathAdder V3 Pro", "DA", "mouse", R(54, connected=False),
               now - timedelta(hours=2, minutes=10)),
        Device("fake:e1", "Vaxee E1 Wireless", "E1", "mouse", R(45), now),
        Device("fake:hx", "HyperX Cloud III S", "", "headset", R(100), now),
        Device("fake:l3", "Lemokey L3", "", "keyboard", R(None, connected=False)),
    ]
