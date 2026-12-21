"""Reads every device now and then on a background thread."""
import logging
import threading
from dataclasses import replace
from datetime import datetime

from .model import Device
from .providers.base import NO_ANSWER

log = logging.getLogger(__name__)


class Poller:
    """Calls on_change(devices) after each round. One failing device or provider is logged
    and shown as offline; the others carry on."""

    def __init__(self, providers, on_change, interval=180):
        self.providers = providers
        self.on_change = on_change
        self.interval = interval
        self.devices = {}               # key -> Device, kept after it is unplugged
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="poller", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.is_set():
            self.poll()
            self.on_change(list(self.devices.values()))
            self._stop.wait(self.interval)

    def poll(self):
        answered = set()
        for provider in self.providers:
            name = type(provider).__name__
            try:
                found = provider.discover()
            except Exception:
                log.exception("%s: discovery failed", name)
                continue
            for item in found:
                log.debug("%s: %s", name, item.name)
                try:
                    reading = provider.read_battery(item)
                except OSError as e:    # unplugged meanwhile, or in use by other software
                    log.warning("%s: %s", item.name, e)
                    reading = NO_ANSWER
                except Exception:
                    log.exception("%s: read failed", item.name)
                    reading = NO_ANSWER
                log.debug("  -> %s", reading)
                if item.key not in self.devices:
                    self.devices[item.key] = Device(item.key, item.name, item.label, item.kind,
                                                    NO_ANSWER)
                if reading.connected:
                    answered.add(item.key)
                    self.devices[item.key] = replace(
                        self.devices[item.key], reading=reading, last_seen=datetime.now())
        for key, device in self.devices.items():
            if key not in answered:     # keep the last level, greyed
                self.devices[key] = replace(device, reading=replace(
                    device.reading, connected=False, charging=False))
