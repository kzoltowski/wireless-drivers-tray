"""Print what a dongle sends by itself. Nothing is ever written to the device.

    .venv\\Scripts\\python.exe tools\\hid_listen.py [seconds]

Listens to the Lemokey Link's vendor collection (362d:d030, usage 008c:0001) for 60
seconds by default. Its keyboard collections are not opened, so typing is not recorded.
"""
import sys
import time

import hid

VID, PID, USAGE = 0x362D, 0xD030, (0x008C, 0x0001)


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    path = next((d["path"] for d in hid.enumerate(VID, PID)
                 if (d["usage_page"], d["usage"]) == USAGE), None)
    if path is None:
        sys.exit("Lemokey Link dongle not found.")
    dev = hid.device()
    dev.open_path(path)
    count, start = 0, time.monotonic()
    print(f"Listening for {seconds:g} s...", flush=True)
    try:
        while (now := time.monotonic() - start) < seconds:
            data = dev.read(64, 200)
            if data:
                count += 1
                print(f"{time.monotonic() - start:6.2f} s  {bytes(data).hex(' ')}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        dev.close()
    print(f"Done: {count} report(s).")


if __name__ == "__main__":
    main()
