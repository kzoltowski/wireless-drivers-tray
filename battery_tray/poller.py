"""Reads every device now and then, and a mouse when it wakes up, on a background thread."""
import logging
import queue
import re
import threading
import time
from dataclasses import replace
from datetime import datetime

from .model import Device
from .providers.base import NO_ANSWER, Unavailable

log = logging.getLogger(__name__)

CHECK_ALL, STOP = object(), object()
QUIET = 30                   # seconds without movement after which a mouse may have slept
FRESH = 60                   # a level this recent is not read again when a mouse moves
TRIES = 3                    # reads after a wake-up; a mouse may need a moment


class Poller:
    """Calls on_change(devices) whenever a device was read. One failing device or provider is
    logged and shown as offline; the others carry on."""

    def __init__(self, providers, on_change=None, interval=300, last=None):
        self.providers = providers
        self.on_change = on_change
        self.interval = interval
        self.last = last or {}          # key -> (reading, time) from the previous run
        self.devices = {}               # key -> Device, kept after it is unplugged
        self.found = {}                 # key -> (provider, Found) of what is plugged in
        self._requests = queue.Queue()
        self._moved = {}                # raw device path -> (last movement, tries left)
        self._unknown = set()           # usb ids that belong to none of our devices

    def start(self):
        threading.Thread(target=self._run, name="poller", daemon=True).start()

    def stop(self):
        self._requests.put(STOP)

    def check_now(self):
        self._requests.put(CHECK_ALL)

    def moved(self, path):
        """A mouse moved; `path` is its device path. Called from another thread."""
        self._requests.put(path)

    def configure(self, key, changes, done):
        """Change (or with no changes only read) a mouse's own settings, on this thread, so it
        never overlaps a battery check. Calls done(list of Setting, or an error text)."""
        self._requests.put(lambda: done(self._configure(key, changes)))

    def _configure(self, key, changes):
        if key not in self.found:
            return "The mouse is not plugged in."
        provider, item = self.found[key]
        try:
            settings = provider.settings(item, changes)
        except Unavailable as e:
            log.warning("%s: settings: %s", item.name, e)
            return str(e)
        except Exception:
            log.exception("%s: settings failed", item.name)
            return "Something went wrong. Details are in log.txt."
        log.info("%s: %s%s", item.name, f"asked for {changes}, now " if changes else "",
                 {s.key: s.value for s in settings})
        return settings

    def _run(self):
        due = 0
        while True:
            try:
                request = self._requests.get(timeout=max(0, due - time.monotonic()))
            except queue.Empty:
                request = CHECK_ALL
            if request is STOP:
                return
            if request is CHECK_ALL:
                self.poll()
                due = time.monotonic() + self.interval
            elif callable(request):
                request()
            else:
                self.movement(request)

    def movement(self, path):
        """Read the mouse that moved if it was asleep, or paused and its level is old."""
        now = time.monotonic()
        last, tries = self._moved.get(path, (None, 0))
        if last is None or now - last > QUIET:
            tries = TRIES
        self._moved[path] = (now, tries)
        ids = re.search(r"vid_[0-9a-f]{4}&pid_[0-9a-f]{4}", path)
        if not tries or not ids:
            return
        # Two identical dongles share these ids; then both are asked.
        keys = [key for key, (_, item) in self.found.items()
                if any(ids[0] in p.decode().lower() for p in item.paths)]
        if not keys and ids[0] not in self._unknown:
            self._unknown.add(ids[0])   # perhaps plugged in just now
            self.poll()
            return
        for key in keys:
            device = self.devices[key]
            if not (device.reading.connected and device.last_seen
                    and (datetime.now() - device.last_seen).total_seconds() < FRESH):
                self._read(key)
        done = all(self.devices[key].reading.connected for key in keys)
        self._moved[path] = (now, 0 if done else tries - 1)

    def poll(self):
        found = {}
        for provider in self.providers:
            name = type(provider).__name__
            try:
                items = provider.discover()
            except Exception:
                log.exception("%s: discovery failed", name)
                continue
            for item in items:
                found[item.key] = (provider, item)
                if item.key not in self.devices:
                    self.devices[item.key] = Device(
                        item.key, item.name, item.label, item.kind,
                        *self.last.get(item.key, (NO_ANSWER, None)))
        self.found = found
        self._changed()                 # show last known levels at once; reading takes longer
        for key in self.devices:
            if key in found:
                self._read(key)
            else:
                self._offline(key)
        self._changed()

    def _read(self, key):
        provider, item = self.found[key]
        log.debug("%s: %s", type(provider).__name__, item.name)
        try:
            reading = provider.read_battery(item)
        except OSError as e:            # unplugged meanwhile, or in use by other software
            log.warning("%s: %s", item.name, e)
            reading = NO_ANSWER
        except Exception:
            log.exception("%s: read failed", item.name)
            reading = NO_ANSWER
        log.debug("  -> %s", reading)
        if reading.connected:
            self.devices[key] = replace(self.devices[key], reading=reading,
                                        last_seen=datetime.now())
            self._changed()
        else:
            self._offline(key)

    def _offline(self, key):
        """Keep the last level."""
        device = self.devices[key]
        self.devices[key] = replace(device, reading=replace(
            device.reading, connected=False, charging=False))

    def _changed(self):
        if self.on_change:
            self.on_change(list(self.devices.values()))
