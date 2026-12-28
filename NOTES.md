# Technical notes

The details behind the code: what each device understands, where that knowledge comes from, and what
was tried on real hardware. For a plain introduction, read the [README](README.md) first.

All numbers in byte sequences are hexadecimal. "Collection `ff02:0002`" means usage page and usage of
the HID collection to open; `tools/hid_dump.py` lists them.

## Sources

| Project | Licence | Used for |
|---|---|---|
| [HaloBattery](https://github.com/HeyOkay/HaloBattery) up to v1.18.0 | MIT | battery protocols and ring drawing, partly ported (see [NOTICE](NOTICE)) |
| HaloBattery v2 and later | GPL-3.0 | facts only |
| [Voltide](https://github.com/sdparklab/Voltide) | MIT | how to write to the ATK dongle `1278` |
| [OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol) | AGPL-3.0 | facts about mouse settings, no code |
| [razerctl](https://github.com/h0tc0d3/razerctl) | Apache-2.0 | facts about Razer's lift-off distance, no code |

## Devices

| Device | Dongle | Cable | Collection |
|---|---|---|---|
| Pulsar X3 CrazyLight Medium | `3710:5406` | `3710:3526` | `ff02:0002` |
| Pulsar Xlite CrazyLight Mini | `3710:5406` | `3710:3506` | `ff02:0002` |
| ATK F1 V3 Ultimate+ | `373b:1303` | `373b:12a7` | `ff02:0002` |
| ATK Z1 Ultimate 2.0+ | `373b:1278` | `373b:12b0` | `ff02:0002` |
| Razer DeathAdder V3 Pro | `1532:00b7` | `1532:00b6` | `0001:0002`, interface 0 |
| VAXEE E1 Wireless | `3057:2001` | `3057:1010` | page `ff05` |
| HyperX Cloud III S Wireless | `03f0:06be` | not read | `01c0:0001` |

## Battery

**Pulsar and ATK (CompX chips).** 17-byte report `08`, whose bytes always add up to `55`. Command `04`
answers with the level in byte 6, charging in byte 7 and millivolts in bytes 8-9.
- Both Pulsar mice use the same dongle id. Command `10` tells which mouse is behind it: customer in
  byte 6 (87 = Pulsar), model in byte 7 (103 = this X3, 116 = this Xlite; both decimal).
- The ATK dongle `1278` refuses a normal write. The same bytes go out as `HidD_SetOutputReport`.

**Razer.** 90-byte feature report, transaction id `1f`. Class `07`, command `80` = level (0-255), `84` =
charging. Status `02` = OK, `04` = asleep. Synapse shares the reply buffer, so check that class and
command match.

**VAXEE.** 64-byte feature report `0e a5 <command> 01 01`. Command `0b` = level in 5 % steps, `10` =
charging.

**HyperX.** 64-byte output report `0c 02 03 01 00 <command>`. Command `06` = level, `48` = charging.

**Lemokey L3 keyboard: does not work.** Its dongle (`362d:d030`) accepts Keychron's feature report `51`
command `06`, but only ever answers "no answer from the device". The keyboard's open QMK firmware sends
the level to a closed wireless module and never to the PC.

## Settings

Firmware and pairing commands are never sent. Before a change everything is read; if anything is not in
the expected form, nothing is written. After a change everything is read again and compared.

**Pulsar and ATK.** Settings live in the mouse's memory: command `08` reads it, `07` writes it. Each
one-byte value is followed by a check byte (`55` minus the value). Addresses are decimal and listed in
`providers/compx.py`.
- Pulsar writes go between two `03` commands; ATK's do not.
- Pulsar DPI: 4-byte records from address 12.
- ATK DPI (PAW3955 sensor): 6-byte records from address 6912. The records at 12 are leftovers with wrong
  values.
- Lift-off: Pulsar 3 = Low, 1 = Medium, 2 = High. ATK 1-11 = 0.7-1.7 mm.
- Rotation: address 189 = degrees with a sign, 191 = on/off.
- ATK sensor sampling rate: address 185, 0 Basic, 1 Shard, 2 Shard MAX. ATK Hub is said to offer 2 only
  on some models; the F1 accepted it.
- Long range mode: command `17` reads it, `16` sets it. It only works through the dongle and is shown only
  if the mouse answers `17`. The F1 and the X3 do.

**VAXEE E1** (firmware 0059): DPI, polling rate, lift-off, tracking mode with Motion Sync. A write has `02`
in byte 3 and is confirmed with `03`. Standard tracking mode must stay at or below 1000 Hz. A new DPI is
used only after its stage is selected again. Known but left out: click latency (`05`), trajectory (`13`).

**Razer DeathAdder V3 Pro:** DPI, polling rate, lift-off. The lift-off reply `00 00 01 00` means mode 1
(three levels), level 0 (Low); OpenMouse reads the third byte as the level, which is wrong for this model.
Left out: the mode with 26 steps for lift-off and landing. The mouse refuses rotation.

## Tested on real hardware

- Battery level: every device in the table.
- Settings: changed from the app on the X3, F1, E1 and DeathAdder; the X3's were compared with Pulsar's own
  software. The Xlite and Z1 share their code with the X3 and F1 and got only a brief check.

## Tray icons

- Windows puts new icons in the `^` menu. The registry switch for that (`IsPromoted`) did nothing on Windows 11
  26H2, so each icon has to be dragged out once. To keep its place, an icon carries a GUID made from the
  program's path and the device.
- `movement.py` learns from Windows' raw input which mouse moved, so `poller.py` can read it as soon as it wakes.
  This never touches the device. Regular checks run every 5 minutes.
- Icons are drawn at four times their size and scaled down to the exact pixel size of the taskbar.
- Letter colours were measured from product photos; the VAXEE blue is an estimate.
