import argparse
import ctypes
import logging


def main():
    parser = argparse.ArgumentParser(prog="battery_tray")
    parser.add_argument("--center", choices=("label", "percent", "symbol"), default="label",
                        help="what to draw inside the ring")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    # Per-monitor DPI awareness, before any window exists: otherwise Windows reports 96 DPI
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

    from .fake import devices
    from .tray import App
    App(devices(), center=args.center).run()


if __name__ == "__main__":
    main()
