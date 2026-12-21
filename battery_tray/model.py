"""Types shared by providers and the tray."""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class BatteryReading:
    percent: int | None      # last known value when not connected; None = never read
    charging: bool = False
    connected: bool = True   # False = asleep, off or unplugged


@dataclass(frozen=True)
class Device:
    key: str                 # stable id, one tray icon per key
    name: str
    label: str               # two characters inside the ring; empty = symbol for `kind`
    kind: str                # mouse / headset / keyboard
    reading: BatteryReading
    last_seen: datetime | None = None

    def tooltip(self, name) -> str:
        r = self.reading
        text = f"{name} - " + ("unknown" if r.percent is None else f"{r.percent}%")
        if r.connected:
            return text + (" (charging)" if r.charging else "")
        if self.last_seen:
            today = self.last_seen.date() == datetime.now().date()
            text += f", last seen {self.last_seen:{'%H:%M' if today else '%d %b %H:%M'}}"
        return text
