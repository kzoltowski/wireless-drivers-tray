# My Battery Tray

**A small project for personal use.** One ring per wireless device in the Windows taskbar, showing
its battery level. The mice's own settings can be changed from their icons too.

<p align="center"><img src="docs/tray.png" alt="Battery rings for a headset and five mice in the Windows taskbar" width="758"></p>

## What the icons mean

- **The ring** fills clockwise with the battery level. It turns **amber** below 30 %, **red** below
  15 %, and gently **breathes green** while charging.
- **The letters** say which mouse it is, in the colour of the mouse itself. They dim while the mouse
  sleeps; the ring keeps the last known level.
- **Hover** for the details: `Pulsar Xlite CrazyLight - 100% (charging)`, or when the device is asleep,
  when it was last seen.
- **Right-click** for: Settings (mice; a left click opens them too), Update battery %, Rename, letter colour on or off, Hide, Start with Windows, Quit.

## How it works

- Every 5 minutes, and as soon as a sleeping mouse moves, it asks each device for its level, then lets
  go. It never keeps a device open, so it does not get in the way of the vendors' own software.
- By itself it only **reads**. It changes a mouse's settings only when you press Apply in the Settings
  window, and never touches firmware.
- **Settings**, as far as each mouse has them:
  - Pulsar and ATK: DPI, polling rate, lift-off distance, rotation, Motion Sync, angle snapping, ripple
    control, performance mode (Pulsar), sensor sampling rate (ATK), long range mode.
  - VAXEE: DPI, polling rate, lift-off distance, tracking mode, Motion Sync.
  - Razer: DPI, polling rate, lift-off distance.
- A mouse waking up is noticed through Windows' raw input, which says which mouse moved without
  touching the mouse itself.

## Supported here

| Device | Connection |
|---|---|
| Pulsar X3 CrazyLight, Xlite CrazyLight | 8K dongle, or cable |
| ATK F1 V3 Ultimate+, Z1 Ultimate 2.0+ | 8K dongle, or cable |
| VAXEE E1 Wireless | dongle, or cable |
| HyperX Cloud III S Wireless | dongle |
| Razer DeathAdder V3 Pro | dongle, or cable |

Each protocol family is one small module in [`battery_tray/providers`](battery_tray/providers).
[`NOTES.md`](NOTES.md) has the byte-level details and what was tested on real hardware.

## Run, build, install

Windows 10/11 and Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m battery_tray            # run from source
.\.venv\Scripts\python -m battery_tray --diag     # read every device once, print the raw replies
```

To build the single `.exe` and install it (copies it to `%APPDATA%\MyBatteryTray`, starts it, and
starts it with Windows):

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\python -m PyInstaller --onefile --windowed --name MyBatteryTray --hidden-import pystray._win32 run.pyw
.\.venv\Scripts\python tools\install.py
```

Settings live in `%APPDATA%\MyBatteryTray\config.json`: check interval, warning levels, names,
hidden devices.

## Credits

Several protocols and the ring's look were learned from and partly ported from
[HaloBattery](https://github.com/HeyOkay/HaloBattery) (v1.18.0, MIT). Details and licence texts
are in [`NOTICE`](NOTICE). The facts about mouse settings were learned from
[OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol) (AGPL-3.0) and
[razerctl](https://github.com/h0tc0d3/razerctl) (Apache-2.0); no code was copied.
