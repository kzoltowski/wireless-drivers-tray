"""config.json (for the user to edit) and last.json (last known levels), plus autostart."""
import json
import logging
import os
import sys
import winreg
from datetime import datetime
from pathlib import Path

from .model import BatteryReading

log = logging.getLogger(__name__)

FOLDER = Path(os.environ["APPDATA"]) / "MyBatteryTray"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "MyBatteryTray"
DEFAULTS = {"poll_seconds": 300, "low": 30, "critical": 15, "center": "label",
            "names": {}, "hidden": [], "plain_letters": []}


def _load(name):
    try:
        data = json.loads((FOLDER / name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("%s ignored: %s", name, e)
        return {}


def _save(name, data):
    try:
        FOLDER.mkdir(parents=True, exist_ok=True)
        temp = FOLDER / (name + ".tmp")
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, FOLDER / name)     # never leaves a half-written file
    except OSError as e:
        log.warning("%s not saved: %s", name, e)


def load_config():
    """The defaults, with every valid value from config.json on top."""
    config, stored = json.loads(json.dumps(DEFAULTS)), _load("config.json")
    for key, default in DEFAULTS.items():
        if key in stored and type(stored[key]) is type(default):
            config[key] = stored[key]
        elif key in stored:
            log.warning("config.json: %s ignored, wrong type", key)
    config["poll_seconds"] = max(30, config["poll_seconds"])
    return config


def save_config(config):
    _save("config.json", config)


def load_last():
    """Device key -> (last known reading, when)."""
    last = {}
    for key, item in _load("last.json").items():
        try:
            last[key] = (BatteryReading(int(item["percent"]), connected=False),
                         datetime.fromisoformat(item["seen"]))
        except (KeyError, TypeError, ValueError):
            log.warning("last.json: %s ignored", key)
    return last


def save_last(devices):
    _save("last.json", {d.key: {"percent": d.reading.percent, "seen": d.last_seen.isoformat()}
                        for d in devices if d.last_seen and d.reading.percent is not None})


# ---- start with Windows; only for the packaged app, which has a path of its own
def can_autostart():
    return bool(getattr(sys, "frozen", False))


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on, program=None):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, f'"{program or sys.executable}"')
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
