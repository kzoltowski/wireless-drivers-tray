import argparse
import ctypes
import logging
import sys
from logging.handlers import RotatingFileHandler

from . import movement, settings
from .poller import Poller
from .providers import PROVIDERS


def main():
    parser = argparse.ArgumentParser(prog="battery_tray")
    parser.add_argument("--fake", action="store_true", help="show made-up devices")
    parser.add_argument("--diag", action="store_true",
                        help="read every device once, print the raw replies and exit")
    args = parser.parse_args()
    providers = [provider() for provider in PROVIDERS]
    if args.diag:
        logging.basicConfig(level=logging.DEBUG, format="%(message)s", stream=sys.stdout)
        poller = Poller(providers)
        poller.poll()
        if not poller.devices:
            print("No supported device found.")
        return

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, "MyBatteryTray")     # held until the process ends
    if ctypes.get_last_error() == 183:                      # ERROR_ALREADY_EXISTS
        return

    settings.FOLDER.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[RotatingFileHandler(settings.FOLDER / "log.txt", maxBytes=200_000,
                                                      backupCount=1, encoding="utf-8")])
    log = logging.getLogger(__name__)
    log.info("started")

    # Per-monitor DPI awareness, before any window exists: otherwise Windows reports 96 DPI
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    from .tray import App
    config = settings.load_config()
    app = App(config, settings.save_config)
    if args.fake:
        from . import fake
        app.configurable, app.configure = fake.CONFIGURABLE, fake.configure
        app.update(fake.devices())
        app.run()
        return

    def changed(devices):
        app.update(devices)
        settings.save_last(devices)

    poller = Poller(providers, changed, config["poll_seconds"], settings.load_last())
    app.check_now, app.configure = poller.check_now, poller.configure
    app.configurable = frozenset().union(*(p.configurable for p in providers))
    poller.start()
    movement.watch(poller.moved)
    try:
        app.run()
    except Exception:
        log.exception("stopped by an error")
        raise
    finally:
        poller.stop()


if __name__ == "__main__":
    main()
