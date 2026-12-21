"""Copies dist/MyBatteryTray.exe to %APPDATA%\\MyBatteryTray, makes it start with Windows, and
starts it. Quit a running copy first."""
import os
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from battery_tray import settings  # noqa: E402

target = settings.FOLDER / "MyBatteryTray.exe"
settings.FOLDER.mkdir(parents=True, exist_ok=True)
try:
    shutil.copyfile(root / "dist" / "MyBatteryTray.exe", target)
except PermissionError:
    sys.exit("The installed app is still running: choose Quit in its menu, then run this again.")
settings.set_autostart(True, target)
os.startfile(target)
print("Installed, started, and set to start with Windows:", settings.autostart_enabled())
