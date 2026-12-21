"""Reads every device now and then on a background thread."""
import logging
import threading
from dataclasses import replace
from datetime import datetime

from .model import Device
from .providers.base import NO_ANSWER

log = logging.getLogger(__name__)


class Poller:
    """Calls on_change(devices) whenever a device was read. One failing device or provider is logged
    and shown as offline; the others carry on."""

    def __init__(self, providers, on_change=None, interval=120, last=None):
        self.providers = providers
        self.on_change = on_change
        self.interval = interval
        self.last = last or {}          # key -> (reading, time) from the previous run
        self.devices = {}               # key -> Device, kept after it is unplugged
        self._stop = False
        self._wake = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name="poller", daemon=True).start()

    def stop(self):
        self._stop = True
        self._wake.set()

    def check_now(self):
        self._wake.set()

    def _run(self):
        while not self._stop:
            self._wake.clear()
            self.poll()
            self._wake.wait(self.interval)

    def _changed(self):
        if self.on_change:
            self.on_change(list(self.devices.values()))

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
                    self.devices[item.key] = Device(
                        item.key, item.name, item.label, item.kind,
                        *self.last.get(item.key, (NO_ANSWER, None)))
                if reading.connected:
                    answered.add(item.key)
                    self.devices[item.key] = replace(
                        self.devices[item.key], reading=reading, last_seen=datetime.now())
                    self._changed()     # show it now; sleeping devices take longer
        for key, device in self.devices.items():
            if key not in answered:     # keep the last level, greyed
                self.devices[key] = replace(device, reading=replace(
                    device.reading, connected=False, charging=False))
        self._changed()
