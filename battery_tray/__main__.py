import argparse
import ctypes
import logging

from .poller import Poller
from .providers import PROVIDERS


def main():
    parser = argparse.ArgumentParser(prog="battery_tray")
    parser.add_argument("--center", choices=("label", "percent", "symbol"), default="label",
                        help="what to draw inside the ring")
    parser.add_argument("--fake", action="store_true", help="show made-up devices")
    parser.add_argument("--diag", action="store_true",
                        help="read every device once, print the raw replies and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.diag else logging.INFO,
                        format="%(message)s" if args.diag else "%(asctime)s %(message)s")
    providers = [provider() for provider in PROVIDERS]
    if args.diag:
        poller = Poller(providers, None)
        poller.poll()
        if not poller.devices:
            print("No supported device found.")
        return

    # Per-monitor DPI awareness, before any window exists: otherwise Windows reports 96 DPI
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    from .tray import App
    if args.fake:
        from .fake import devices
        App(devices(), center=args.center).run()
        return
    app = App(center=args.center)
    poller = Poller(providers, app.update)
    app.check_now = poller.check_now
    poller.start()
    try:
        app.run()
    finally:
        poller.stop()


if __name__ == "__main__":
    main()
