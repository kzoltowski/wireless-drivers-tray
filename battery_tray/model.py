"""Types shared by providers and the tray."""
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class BatteryReading:
    percent: int | None      # last known value when not connected; None = never read
    charging: bool = False
    connected: bool = True   # False = asleep, off or unplugged


@dataclass(frozen=True)
class Setting:
    """One of a mouse's own settings, as read from the mouse. A bool value is an on/off switch."""
    key: str
    label: str
    value: int | bool
    choices: tuple[int, ...] = ()
    names: tuple[str, ...] = ()     # what to call the choices, if not by their number
    unit: str = ""
    typed: bool = False             # too many choices for a list: a number can be typed
    hint: str = ""

    def text(self, value) -> str:
        if isinstance(value, bool):
            return "on" if value else "off"
        if self.names and value in self.choices:
            return self.names[self.choices.index(value)]
        return f"{value}{self.unit}"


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
