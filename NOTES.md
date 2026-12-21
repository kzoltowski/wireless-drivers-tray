# Notes: how HaloBattery reads my devices

## Reference and licence

`reference/` is a clone of https://github.com/HeyOkay/HaloBattery (git-ignored), checked
out at **v1.18.0**, the last Python release.

- **Up to v1.18.0: MIT.** Python. We may port code from here, with attribution in `NOTICE`
  and in the ported file.
- **v2.0.0 and later (`main`): GPL-3.0-only.** Rewritten in C#. Use it only to look up
  facts (ids, byte offsets); do not port its code. Example:
  `git -C reference show main:docs/protocols.md`

Paths below are relative to `reference/` at v1.18.0 unless marked `main:`.

## What is on this PC (from Windows PnP data, 2026-12-21; nothing was sent to a device)

"Cable id" is what Windows remembers from when the device was last plugged in by cable.

| Device | Receiver id | Cable id | Battery collection seen |
| --- | --- | --- | --- |
| Pulsar X3 CrazyLight Medium | `3710:5406` | `3710:3526` | `ff02:0002`, both |
| Pulsar Xlite CrazyLight Mini | `3710:5406` | `3710:3506` | `ff02:0002`, both |
| ATK F1 V3 Ultimate+ | `373b:1278` or `373b:1303` | `373b:12a7` | `ff02:0002`, all |
| ATK Z1 Ultimate 2.0+ | `373b:1278` or `373b:1303` | `373b:12b0` | `ff02:0002`, all |
| Razer DeathAdder V3 Pro | `1532:00b7` (not plugged in now) | `1532:00b6` | feature report 0 |
| Vaxee E1 Wireless | `3057:2001` (`3057:1002` seen earlier) | `3057:1010` | `ff05:0001`, `2001` and cable |
| HyperX Cloud III S Wireless | `03f0:06be` (`03f0:05be` seen earlier, role unknown) | ? | several, interface 3 |
| Lemokey L3 | `362d:d030` | `362d:0130` | receiver: only `008c:0001`; cable: `ff60:0061` |

Two `3710:5406` dongles are plugged in at the same time.

Confirmed by the owner: the models above are right. Everything is used through its 2.4 GHz
dongle, with the cable only for charging. Bluetooth is not used.

`tools/hid_dump.py` lists every collection with its report lengths. From the first run:
- Both Pulsar dongles, `1278` and `1303` have `ff02:0002` with 17-byte input and output reports,
  the size the CompX frame needs.
- HyperX: `01c0:0001` is the only collection with 64-byte input and output reports, the size of its
  request.
- Vaxee: `ff05:0001` takes 64-byte feature reports, as expected.
- Lemokey: `008c:0001` has 33-byte input/output and 1001-byte feature reports.

## Per device

### Pulsar (both mice)
- Code: `providers/pulsar.py`, `providers/compx.py`, `providers/pulsar_models.py`.
  Docs: `docs/protocols.md`, "Pulsar mice on the 8K Dongle Gen.2".
- Collection `ff02:0002`, 17-byte report `08`. Command `04` = power: level in byte 6, on-cable
  flag in byte 7, millivolts in bytes 8-9 (big-endian), byte 16 = `0x55` minus the sum of the rest.
- The dongle id is shared, so command `10` (read) asks for the model: customer id in byte 6
  (87 = Pulsar), model id in byte 7. X3 CrazyLight Medium = 72, 73, 103; Xlite CrazyLight
  Mini = 17, 18, 116, Medium = 34, 71, 118.
- **Gap 1:** v1.18.0 keeps one reading per product id, so two identical dongles become one
  icon. We must read every `5406` collection and tell the mice apart by model id.
- **Gap 2:** cable ids `3506` and `3526` are in neither version. They expose the same
  collection, so the same read is expected to work; untested.
- `main:docs/protocols.md` says the level byte moves in 5 % steps and follows the charging
  voltage while charging, on a related Pulsar mouse. Expect it to differ from Pulsar's software.

### ATK (both mice)
- Same frame as Pulsar: `providers/compx.py`, `providers/pulsar.py`.
- None of these four ids is in v1.18.0. In `main`: `1278`, `12a7` and `12b0` are listed.
- `1278` refuses a normal write; the same frame must go out as HID `SET_REPORT`
  (`HidD_SetOutputReport`). Source named by HaloBattery: sdparklab/Voltide,
  `ATKA9AiraddProvider.cs` (stated to be MIT; check before porting).
- `main` reports that this dongle disappears while its mouse is on the cable.
- **Gap:** `1303` ("dongle-M") is in neither version. It exposes the same set of collections as
  `1278`, so the same read is a sound first test, but it is unconfirmed.
- **Open:** which dongle belongs to which mouse. HaloBattery pairs `1278` with the F1 V3
  Ultimate+; the USB serials here suggest the opposite. Those serials are not proven unique
  (both Pulsar mice report the same one), so test it instead.

### Razer DeathAdder V3 Pro
- Code: `providers/razer.py`. Docs: `docs/protocols.md`, "Razer wireless mice (other OpenRazer models)".
- 90-byte feature report, report id 0, transaction id `1f`. Class `07`, command `80` = level
  (0-255), `84` = charging. Status `02` = OK, `04` = asleep or off.
- Both ids are in the table; HaloBattery rates this group "likely", not hardware-tested.
- Synapse shares the reply buffer: check that the class and command match, and retry.

### Vaxee E1 Wireless
- Code: `providers/vaxee.py`. Docs: `docs/protocols.md`, "VAXEE wireless mice (3057)".
- Page `ff05`, 64-byte feature report `0e a5 <cmd> 01 01`. Command `0b` = level (byte 5 x 5 %),
  `10` = charging. Confirmed upstream on an E1 Wireless through its receiver.
- The level only has 5 % steps.
- **Tested here, 2026-12-21**, dongle `2001`: `0e a5 0b 01 01 00 66 0d ...` = 0 %, not charging.
  Bytes 6-7 look like millivolts, little-endian (3430 mV, nearly empty); that is our inference.
  A higher level and the charging flag are not confirmed yet.
- While the mouse was off or asleep the dongle answered with an all-zero report.

### HyperX Cloud III S Wireless
- Code: `providers/hyperx_cloud3s.py`. Docs: `docs/protocols.md`, "HyperX Cloud III S Wireless".
- 64-byte output report `0c 02 03 01 00 <cmd>`. Command `06` = level, `48` = charging
  (0 no, 1 charging, 2 full); value in byte 6 of the reply. The reply can arrive on another
  collection of the same dongle, so read them all.
- `06be` is confirmed on hardware in `main`.

### Lemokey L3
- Not in v1.18.0. `main` lists "Lemokey Link receiver keyboards" (`362d:d030`) as
  **unverified**, using a request on `ff60:0061`.
- **Gap:** this receiver has no `ff60:0061` collection, only `008c:0001`, so that method
  cannot work here. `main` has a `008c` read for Keychron *mice*; nothing shows it applies to
  this keyboard. Do not send it blindly.
- Bluetooth is ruled out: the owner uses the dongle, and the cable while charging.
- The keyboard's open QMK firmware (github.com/Keychron/qmk_firmware, branch
  `wireless_playground`, commit 666862c, GPL, facts only), `keyboards/lemokey/common/`:
  - The battery key (`BAT_LVL`) only starts an LED animation, and only on battery in a wireless
    mode. No code there sends anything to the PC.
  - On connecting, the keyboard sends its level to its wireless module (`wireless.c`,
    `wireless_enter_connected`, module command `32`). Whether the module passes it to the
    dongle is not visible: the module's firmware is closed.
  - Over the cable, the raw HID commands have no battery query.
- The dongle's descriptor on `008c:0001` has feature reports `51` (20 bytes), `52` (64), `53`
  (1000), output `b2`, inputs `b1` and `54`.
- `main` reads Keychron's `3434:d030` ("1K Link") with feature report `51` command `06` on the same
  page `008c`: bytes 4-7 = paired device's vendor and product id, 11 = level, 12 = charging. Same
  product id, page and report number as this dongle, so it is a documented candidate, but
  unconfirmed on a Lemokey or on any keyboard.
- A passive listener (removed since). Result: the dongle sent nothing in 10 minutes, while
  the owner pressed the battery key and switched the keyboard off and on. So the level must be
  asked for.

- **Sent 2026-12-21**, `51 06` with the owner's go-ahead for all devices: the dongle accepts it and
  sends input report `54 e4 00`. In Keychron's web launcher `e4 01` means "answer ready" and
  `e4 00` "no answer from the device". So far no level has come back.

## First readings, 2026-12-21
- HyperX: `0c 02 03 01 00 06 12 0e 7c` = 18 %; charging command answers 0.
- Pulsar Xlite: model answer 87/116, power `08 04 .. 02 64 00 10 1e` = 100 %, 4126 mV.
- Pulsar X3 30 %, dongle `1278` 95 %, dongle `1303` 80 % (`08 04 .. 02 50 00 10 3e`), all answered
  once awake. Vaxee went from 0 % to 10 % on its cable, charging flag 1.
- HyperX charging: command 48 answers 1 on a cable from another charger. The tray sees it at the
  next check. The level stays at 18 % at first while bytes 7-8 (voltage) rise.
- ATK: the owner confirmed that `1303` is the F1 V3 Ultimate+ and `1278` the Z1 Ultimate 2.0+.
- Razer: reader written, never tested; its dongle was not plugged in.
- Lemokey: left out. The dongle always answers "no answer from the device". The reader is in git
  history (commit 2b04b50).

## Taskbar or ^ menu
The usual switch, `IsPromoted` under `HKCU\Control Panel\NotifyIconSettings`, does not work on the
owner's Windows (26H2, build 26300): `MigrationStatus` there says "Migration started" and new icons
are not listed. So the user has to drag each icon out of the ^ menu once.
With only a stable `uID`, places were not kept over restarts (tested). Icons now carry a GUID made
from the program path and device key. Icons dragged out then stayed over a
reinstall and two restarts, one after a kill (tested 2026-12-21).
`Shell_NotifyIconGetRect` returns 0 for an icon on the taskbar and 1 for one in the ^ menu.

## Waking up
`movement.py` learns from Windows' raw input which mouse moved, and `poller.py` then reads it. It
never touches the device. Checked with the Z1: events carry the dongle's own path, no measurable CPU.
Polling every few seconds did not keep the mice awake (they still went silent), so polling does not drain them. The regular check runs every 5 minutes.

## Letter colours
Pulsar "Rock" and "Desert" and ATK "Pearl Blue" were measured from MaxGaming's product photos and
lightened a little for the dark taskbar. The Vaxee blue is an estimate: no photo was found.

## Building
PyInstaller needs an environment with a short path (this folder's own `.venv` is too deep):
`python -m PyInstaller --onefile --windowed --name MyBatteryTray --hidden-import pystray._win32
run.pyw`, then `python tools/install.py`. Settings, last levels and the log live in
`%APPDATA%\MyBatteryTray`. To show a hidden device again, remove it from `hidden` in config.json
and restart the app.

## Icon rendering and polling
- `halo/icons.py` `render()`: 64-unit canvas at 4x supersampling, dim full ring as the track,
  arc clockwise from 12 o'clock with rounded ends, then a BOX downscale to the exact size.
  Colours: amber (255,185,0), red (232,17,35), green (16,196,80), else white or black.
- `halo/icons.py` `charging_frames()`: 90 frames over a 3 s sine cycle. Far fewer will do for us.
- `halo/icons.py` `taskbar_is_light()`: registry value `SystemUsesLightTheme`.
- `halo/tray_dpi.py`: takes the pixel size from the taskbar's DPI and loads an icon of exactly
  that size. Needed for crisp icons at 100-200 %.
- `halo/polling.py`: isolates providers from each other. Default interval is 60 s (ours: 2-5 min).
- Most HaloBattery readers here open the handle for one read and close it; we do that for all.
