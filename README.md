# Wireless Drivers Tray

A small Windows app that puts one icon per wireless device next to the clock. Each icon shows the
**battery level**, and for mice a click opens the **settings** you would normally need the maker's software
for: DPI, polling rate, lift-off distance and so on.

<p align="center"><img src="docs/tray.png" alt="Battery rings for a headset and five mice next to the Windows clock" width="758"></p>

I made it because I own mice from four brands, and each brand wants its own program.

> **This is a personal project, not a finished product.** It works with the exact devices in the list below,
> on my PC. If you own one of them you can probably use it as it is. For anything else, treat it as a
> starting point: this page explains how to make your own version. What it would take to make it ready for
> everyone is [at the end](#what-is-missing-before-everyone-can-use-it).

## Does it work with my device?

| Device | Battery | Settings you can change |
|---|---|---|
| Pulsar X3 CrazyLight, Xlite CrazyLight | yes | DPI, polling rate, lift-off distance, rotation, Motion Sync, angle snapping, ripple control, performance mode, long range mode* |
| ATK F1 V3 Ultimate+, Z1 Ultimate 2.0+ | yes | DPI, polling rate, lift-off distance, sensor sampling rate, rotation, movement synchronization, straight line correction, ripple correction, long range mode* |
| VAXEE E1 Wireless (4K dongle) | yes | DPI, polling rate, lift-off distance, tracking mode, Motion Sync |
| Razer DeathAdder V3 Pro | yes | DPI, polling rate, lift-off distance |
| HyperX Cloud III S Wireless | yes | none |

\* Shown only if your mouse says it supports it.

- **Your device is in the list:** follow Part 1.
- **It is not:** follow Part 1 to get everything running, then Part 2 to add your device.

## Part 1: Get it running

You need Windows 10 or 11. You don't need to know how to program for this part.

### 1. Install Python

Python is the language the app is written in. Open the Start menu, type `PowerShell`, open it, paste this
and press Enter:

```powershell
winget install Python.Python.3.12
```

Then **close PowerShell and open it again**, so it notices the new program.

### 2. Download this project

Click the green **Code** button at the top of this page, then **Download ZIP**. Unpack it somewhere with a
short path, such as `C:\tray`. Very long folder paths can break step 6.

Now go to that folder in PowerShell. It is the one that contains `run.pyw`:

```powershell
cd C:\tray\wireless-drivers-tray-main
```

### 3. Install what the app needs

These two lines make a private folder for the app's parts, so nothing else on your PC changes:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

### 4. See what it finds

Switch on your mouse or headset, move it so it is awake, and run:

```powershell
.\.venv\Scripts\python -m battery_tray --diag
```

This only reads; it changes nothing. Look for your device's name, and below it a line like
`-> BatteryReading(percent=87, ...)`. That is your battery level.

- `percent=None` means the device is asleep or switched off. Move it and try again.
- `No supported device found.` means your device is not known yet: go to Part 2.

### 5. Start it

```powershell
.\.venv\Scripts\python -m battery_tray
```

The icons appear next to the clock. Windows usually hides new ones: click the `^` arrow and drag them out
onto the taskbar. To stop the app, right-click an icon and choose **Quit**.

No device at hand? Add `--fake` to the line above to see it with made-up devices.

### 6. Make it a normal app

This builds a single `.exe` file, copies it to your user folder, starts it, and makes it start with Windows.
Quit the app first if it is still running.

```powershell
.\.venv\Scripts\pip install pyinstaller
.\.venv\Scripts\python -m PyInstaller --onefile --windowed --name MyBatteryTray --hidden-import pystray._win32 run.pyw
.\.venv\Scripts\python tools\install.py
```

You can now close PowerShell. (The app calls itself `MyBatteryTray`, its first name.)

**To remove it:** right-click an icon, untick **Start with Windows**, choose **Quit**, and delete the folder
`%APPDATA%\MyBatteryTray`.

### How to use it

- **The ring** shows the battery level. Amber means below 30 %, red below 15 %, and pulsing green charging.
- **The letters** say which mouse it is. They go dim while the mouse sleeps.
- **Point at an icon** to see the exact level.
- **Left-click** a mouse to open its settings. Nothing is changed until you press **Apply**.
- **Right-click** for everything else: update the battery level, rename, hide, quit.
- Colours, warning levels and hidden devices are in `%APPDATA%\MyBatteryTray\config.json`. Quit the app before
  you edit it.

## Part 2: Add your own device

This part needs some programming, or an AI coding assistant and some patience. I built this project with
[Claude Code](https://claude.com/claude-code), and that works well here, as long as **you** check the results on
your real device.

### The idea

Your mouse's own software talks to the mouse by sending it a short row of numbers, and the mouse answers with
another row. For example: "how full is your battery?" and "87". If you know the right numbers, your own
program can ask the same question. That row of numbers is called the **protocol**.

Every brand has its own, and they rarely publish it. So the real work is finding the protocol. The code
around it is short.

### 1. Find out what your device is called inside

```powershell
.\.venv\Scripts\python tools\hid_dump.py
```

This lists what is plugged in and sends nothing to it. Find your device by name. The number at the start of
its line, such as `3710:5406`, is its ID: the first half is the maker, the second half the product. A dongle
and a cable have different IDs, even for the same mouse.

### 2. Look for someone who has already worked out the protocol

Search these projects for your device's name or ID:

- [HaloBattery](https://github.com/HeyOkay/HaloBattery): battery levels for many brands
- [OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol): settings for many mice
- [OpenRazer](https://github.com/openrazer/openrazer): Razer devices
- [Solaar](https://github.com/pwr-Solaar/Solaar): Logitech devices

Check the licence before you copy any code. Learning how a device works from a project is one thing; copying
its code means following its licence.

If you find nothing, you can record what the maker's own software sends, with
[Wireshark](https://www.wireshark.org/) and USBPcap: start a recording, open the maker's software, and look for
the battery level it shows in the recorded numbers. This is the hard way, but it works.

### 3. Write a small file for it

Each brand is one file in [`battery_tray/providers`](battery_tray/providers).
[`hyperx.py`](battery_tray/providers/hyperx.py) is the shortest, so start by copying that one. It has two jobs:

```python
import hid

from ..model import BatteryReading
from .base import NO_ANSWER, Found, Provider, log_raw, opened


class MyMouseProvider(Provider):
    def discover(self):
        """Is the device plugged in?"""
        return [Found("my-mouse", "My Mouse", "MM", "mouse", (d["path"],))
                for d in hid.enumerate(0x1234, 0x5678)      # your device's ID
                if d["usage_page"] == 0xFF00][:1]           # the part of it that answers

    def read_battery(self, found):
        """Ask for the battery level."""
        with opened(found.paths[0]) as device:
            question = bytes([0x01, 0x02, 0x03])            # from the protocol
            log_raw("sent", question)
            device.write(question)
            answer = device.read(64, 500)                   # wait up to half a second
            log_raw("received", answer)
        if not answer:
            return NO_ANSWER                                # asleep or switched off
        return BatteryReading(answer[4])                    # where the level is in the answer
```

The numbers here are made up. **Replace all of them with the real ones for your device.**

Then add your class to the list in [`providers/__init__.py`](battery_tray/providers/__init__.py).

### 4. Try it

```powershell
.\.venv\Scripts\python -m battery_tray --diag
```

This prints what was sent and what came back. Compare the level with the maker's own software, once on battery
and once while charging. When they match, repeat step 6 of Part 1.

### 5. Settings, if you want them

Get the battery working first. Then look at `settings()` in
[`razer.py`](battery_tray/providers/razer.py), the simplest example. It always works the same way:
read everything, write only what changed, and read again to check that it worked.

### Please be careful

Reading a battery level is safe when you know the right question. Writing is not always.

- **Never send made-up numbers to a device to see what happens.** Some commands erase settings or start a firmware
  update, and a mouse can stop working for good.
- Never send firmware or pairing commands.
- Before you change a setting, write down its old value.
- If the answer looks different from what you expected, stop, and don't write anything.

## What is missing before everyone can use it

It could become an app for everyone, with some more work:

- **More devices.** Only the exact models above are known. Even another size or a newer version of the same mouse
  can have a different ID.
- **More testing.** One person tested it, with one of each device, on one PC. A firmware update could change how a
  mouse answers.
- **A real installer.** You have to build it yourself. A ready-made `.exe` would also need a paid signature, or
  Windows warns people about it.
- **Automatic tests** in the project, so a change for one mouse can't quietly break another.
- **Settings for the app itself.** Colours, letters and warning levels are in the code or in a text file.
- **Other languages and systems.** It is in English, and for Windows only.

If you use it, you do so at your own risk. This project has no connection with Pulsar, ATK, VAXEE, Razer or HyperX.

## More

- [`NOTES.md`](NOTES.md): the technical details of every protocol, and what was tested.
- [`NOTICE`](NOTICE): the projects this one learned from and partly reuses. Thank you to
  [HaloBattery](https://github.com/HeyOkay/HaloBattery), [Voltide](https://github.com/sdparklab/Voltide),
  [OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol) and
  [razerctl](https://github.com/h0tc0d3/razerctl).
- [`LICENSE`](LICENSE): MIT. You may use, change and share it; keep the licence texts with it.
